"""Detection and safe invocation of Docker Compose for validation and status."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ComposeCheck:
    status: str
    message: str
    command: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    @property
    def skipped(self) -> bool:
        return self.status == "skipped"

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "message": self.message}


@dataclass(frozen=True)
class ComposePs:
    status: str
    message: str
    services: list[dict[str, Any]] = field(default_factory=list)


def _environment(environ: Mapping[str, str] | None = None) -> tuple[dict[str, str], str]:
    env = dict(os.environ if environ is None else environ)
    password = env.get("GRAFANA_ADMIN_PASSWORD", "")
    if not password:
        password = secrets.token_urlsafe(24)
        env["GRAFANA_ADMIN_PASSWORD"] = password
    return env, password


def _redact(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "<redacted>")
    return text


def docker_compose_available() -> tuple[bool, str]:
    """Return availability without contacting the Docker daemon."""

    if shutil.which("docker") is None:
        return False, "docker CLI not found"
    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"docker compose could not be invoked: {exc}"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        return (
            False,
            f"docker compose plugin unavailable: {detail[-1] if detail else 'unknown error'}",
        )
    return True, (result.stdout or "").strip()


def validate_compose(
    compose_path: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    timeout: int = 45,
) -> ComposeCheck:
    """Run ``docker compose config --quiet`` if Docker Compose is available.

    The command does not start containers and does not require a running Docker
    daemon. A random throwaway password is supplied when the caller has not set
    one, because the generated Compose file intentionally requires it.
    """

    available, message = docker_compose_available()
    if not available:
        return ComposeCheck("skipped", f"{message}; compose validation skipped")
    path = Path(compose_path)
    if not path.is_file():
        return ComposeCheck("failed", f"compose file not found: {path}")
    env, secret = _environment(environ)
    command = ["docker", "compose", "-f", str(path), "config", "--quiet"]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ComposeCheck("failed", "docker compose config timed out", command)
    except OSError as exc:
        return ComposeCheck("failed", f"could not run docker compose: {exc}", command)
    if result.returncode != 0:
        detail = _redact((result.stderr or result.stdout).strip(), secret)
        lines = detail.splitlines()
        return ComposeCheck(
            "failed",
            "docker compose config failed: " + (" | ".join(lines[-5:]) if lines else "unknown"),
            command,
        )
    return ComposeCheck("passed", "docker compose config passed", command)


def parse_compose_ps(text: str) -> list[dict[str, Any]]:
    """Accept both JSON-array and JSON-lines output from ``compose ps``."""

    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def compose_ps(
    compose_path: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    timeout: int = 30,
) -> ComposePs:
    """Return Compose service state, or an unavailable status."""

    available, message = docker_compose_available()
    if not available:
        return ComposePs("unavailable", f"{message}; service state is unknown")
    path = Path(compose_path)
    if not path.is_file():
        return ComposePs("unavailable", f"compose file not found: {path}")
    env, secret = _environment(environ)
    command = [
        "docker",
        "compose",
        "-f",
        str(path),
        "--profile",
        "full",
        "ps",
        "--format",
        "json",
        "--all",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ComposePs("unavailable", _redact(f"docker compose ps failed: {exc}", secret))
    if result.returncode != 0:
        detail = _redact((result.stderr or result.stdout).strip(), secret)
        lines = detail.splitlines()
        return ComposePs(
            "unavailable",
            "docker compose ps failed: " + (" | ".join(lines[-3:]) if lines else "unknown"),
        )
    return ComposePs("ok", "docker compose ps succeeded", parse_compose_ps(result.stdout))
