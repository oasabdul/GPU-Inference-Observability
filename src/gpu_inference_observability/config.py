"""YAML loading, environment interpolation, and validation."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .models import ObservabilityStack

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


@dataclass(frozen=True)
class ConfigIssue:
    path: str
    type: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "type": self.type, "message": self.message}


class ConfigError(Exception):
    """Raised when a configuration cannot be loaded or validated."""

    def __init__(self, source: str, issues: list[ConfigIssue]) -> None:
        self.source = source
        self.issues = issues
        detail = "; ".join(f"{issue.path}: {issue.message}" for issue in issues[:5])
        super().__init__(f"{source}: {detail}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": False,
            "config": self.source,
            "errors": [issue.as_dict() for issue in self.issues],
        }


def _format_location(location: tuple[Any, ...]) -> str:
    parts: list[str] = []
    for item in location:
        if isinstance(item, int):
            if parts:
                parts[-1] = f"{parts[-1]}[{item}]"
            else:
                parts.append(f"[{item}]")
        else:
            parts.append(str(item))
    return ".".join(parts) or "$"


def _pydantic_issues(error: ValidationError) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []
    for item in error.errors():
        issues.append(
            ConfigIssue(
                path=_format_location(tuple(item.get("loc", ()))),
                type=str(item.get("type", "validation_error")),
                message=str(item.get("msg", "invalid value")),
            )
        )
    return issues


def interpolate_environment(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Expand ``${VAR}`` and ``${VAR:-default}`` references.

    Missing variables without defaults are reported before YAML parsing so the
    error names the variable rather than producing a confusing type error.
    """

    environment = os.environ if environ is None else environ
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        default = match.group(2)
        value = environment.get(name)
        if value is None or value == "":
            if default is None:
                missing.append(name)
                return match.group(0)
            return default
        return value

    rendered = _ENV_PATTERN.sub(replace, text)
    if missing:
        names = ", ".join(sorted(set(missing)))
        raise ConfigError(
            "<environment>",
            [
                ConfigIssue(
                    path="$",
                    type="missing_environment_variable",
                    message=f"environment variable(s) not set: {names}",
                )
            ],
        )
    return rendered


def load_config_text(
    text: str,
    *,
    source: str = "<memory>",
    environ: Mapping[str, str] | None = None,
) -> ObservabilityStack:
    """Parse and validate a YAML document."""

    try:
        expanded = interpolate_environment(text, environ)
    except ConfigError as exc:
        raise ConfigError(source, exc.issues) from exc

    try:
        document = yaml.safe_load(expanded)
    except yaml.YAMLError as exc:
        raise ConfigError(
            source,
            [ConfigIssue(path="$", type="yaml", message=f"invalid YAML: {exc}")],
        ) from exc

    if document is None:
        raise ConfigError(
            source,
            [ConfigIssue(path="$", type="empty", message="configuration document is empty")],
        )
    if not isinstance(document, dict):
        raise ConfigError(
            source,
            [ConfigIssue(path="$", type="type", message="configuration root must be a mapping")],
        )

    try:
        return ObservabilityStack.model_validate(document)
    except ValidationError as exc:
        raise ConfigError(source, _pydantic_issues(exc)) from exc


def load_config(
    path: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
) -> ObservabilityStack:
    """Load a YAML configuration file and validate it."""

    config_path = Path(path)
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(
            str(config_path),
            [ConfigIssue(path="$", type="io", message=f"cannot read configuration: {exc}")],
        ) from exc
    return load_config_text(text, source=str(config_path), environ=environ)


def config_warnings(config: ObservabilityStack) -> list[str]:
    """Return non-fatal deployment caveats for a validated configuration."""

    warnings: list[str] = []
    if config.spec.otel.enabled and (
        config.spec.otel.logs_enabled or config.spec.otel.traces_enabled
    ):
        warnings.append(
            "OTel log/trace export requires the 'full' Compose profile; "
            "Loki and Tempo are not started by the core profile."
        )
    if not config.spec.inference:
        warnings.append(
            "No inference targets are configured; inference dashboards and alerts "
            "will remain empty."
        )
    if not config.spec.gateway:
        warnings.append(
            "No gateway targets are configured; gateway dashboards and alerts will remain empty."
        )
    return warnings
