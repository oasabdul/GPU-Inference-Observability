"""The ``gpu-observability`` command line interface."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .compose import build_compose, expected_services
from .config import ConfigError, config_warnings, load_config
from .demo import DemoError, run_demo
from .dockercompose import (
    ComposePs,
    compose_ps,
    docker_compose_available,
)
from .models import ObservabilityStack, validate_http_url
from .render import RenderError, default_output_dir
from .render import render as render_stack
from .targets import build_targets
from .utils import format_host_port

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Validate, render, and run the private AI GPU inference observability stack.",
)


def _console() -> Console:
    return Console(file=sys.stdout)


def _fail(message: str, *, json_mode: bool = False, payload: dict[str, Any] | None = None) -> None:
    if json_mode:
        typer.echo(json.dumps(payload or {"error": message}, indent=2))
    else:
        typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(1)


def _load(path: Path, *, json_mode: bool = False) -> ObservabilityStack:
    try:
        return load_config(path)
    except ConfigError as exc:
        if json_mode:
            typer.echo(json.dumps(exc.as_dict(), indent=2))
        else:
            typer.echo(f"Error: invalid configuration: {exc.source}", err=True)
            for issue in exc.issues:
                typer.echo(f"  {issue.path}: {issue.message}", err=True)
        raise typer.Exit(1) from exc


def _prepare(
    configuration: ObservabilityStack,
    output: Path | None,
    *,
    json_mode: bool = False,
) -> Path:
    destination = output or default_output_dir(configuration)
    try:
        render_stack(configuration, destination)
    except (RenderError, OSError) as exc:
        _fail(f"render failed: {exc}", json_mode=json_mode)
    return destination


def _compose_command(destination: Path, profile: str, action: str) -> list[str]:
    command = ["docker", "compose", "-f", str(destination / "compose.yaml")]
    if profile == "full":
        command.extend(["--profile", "full"])
    command.extend([action])
    if action == "up":
        command.append("-d")
    return command


def _with_ephemeral_password(env: dict[str, str] | None = None) -> dict[str, str]:
    result = dict(os.environ if env is None else env)
    if not result.get("GRAFANA_ADMIN_PASSWORD"):
        result["GRAFANA_ADMIN_PASSWORD"] = secrets.token_urlsafe(24)
    return result


def _run_compose(command: list[str], *, env: dict[str, str] | None = None) -> int:
    try:
        return subprocess.run(command, env=env, check=False).returncode
    except OSError as exc:
        typer.echo(f"Error: could not run docker compose: {exc}", err=True)
        return 1


@app.command()
def validate(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON only."),
) -> None:
    """Validate configuration and report non-fatal deployment caveats."""

    configuration = _load(config, json_mode=as_json)
    warnings = config_warnings(configuration)
    payload = {
        "valid": True,
        "config": str(config),
        "apiVersion": configuration.apiVersion,
        "kind": configuration.kind,
        "name": configuration.metadata.name,
        "nodes": len(configuration.spec.nodes),
        "inference": len(configuration.spec.inference),
        "gateway": len(configuration.spec.gateway),
        "dashboards": list(configuration.spec.grafana.dashboards),
        "warnings": warnings,
    }
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    display = _console()
    display.print(
        f"[green]Valid[/green] {configuration.kind} {configuration.metadata.name!r}: "
        f"{len(configuration.spec.nodes)} nodes, "
        f"{len(configuration.spec.inference)} inference targets, "
        f"{len(configuration.spec.gateway)} gateway targets."
    )
    for warning in warnings:
        display.print(f"[yellow]Warning:[/yellow] {warning}")


@app.command()
def render(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    output: Path = typer.Option(..., "--output", "-o", help="Directory for rendered files."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON only."),
) -> None:
    """Render Compose, Prometheus, Grafana, OTel, Loki, Tempo, and alert files."""

    configuration = _load(config, json_mode=as_json)
    try:
        result = render_stack(configuration, output)
    except (RenderError, OSError) as exc:
        _fail(f"render failed: {exc}", json_mode=as_json)
    if as_json:
        typer.echo(json.dumps(result.as_dict(), indent=2))
        return
    display = _console()
    display.print(f"[green]Rendered[/green] {len(result.files)} files to {result.output_dir}")
    display.print(
        f"Dashboards: {len(result.dashboards)}; "
        f"targets: {result.target_counts}; services: {len(result.services)}"
    )
    for warning in result.warnings:
        display.print(f"[yellow]Warning:[/yellow] {warning}")


@app.command()
def targets(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON only."),
) -> None:
    """Show Prometheus file_sd targets generated for this configuration."""

    configuration = _load(config, json_mode=as_json)
    plan = build_targets(configuration)
    payload = {
        "nodes": [
            {
                "node_id": node.node_id,
                "address": node.address,
                "dcgm_port": node.dcgm_port,
                "node_exporter_port": node.node_exporter_port,
                "labels": node.labels,
            }
            for node in configuration.spec.nodes
        ],
        "counts": plan.counts(),
        "dcgm": plan.dcgm,
        "node_exporter": plan.node,
        "inference": plan.inference,
        "gateway": plan.gateway,
    }
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    display = _console()
    table = Table(title="Multi-node targets")
    table.add_column("Node")
    table.add_column("DCGM target")
    table.add_column("node-exporter target")
    for node in configuration.spec.nodes:
        table.add_row(
            node.node_id,
            format_host_port(node.address, node.dcgm_port),
            format_host_port(node.address, node.node_exporter_port),
        )
    display.print(table)
    display.print(
        f"Inference targets: {len(configuration.spec.inference)}; "
        f"gateway targets: {len(configuration.spec.gateway)}"
    )
    display.print("File_sd files:")
    for path in sorted(plan.files()):
        display.print(f"  {path}")


@app.command()
def up(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print commands without changing state."),
    profile: str = typer.Option("core", "--profile", help="core or full."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Rendered directory."),
) -> None:
    """Render the stack and start it with Docker Compose."""

    if profile not in {"core", "full"}:
        _fail("--profile must be 'core' or 'full'")
    configuration = _load(config)
    destination = _prepare(configuration, output)
    command = _compose_command(destination, profile, "up")
    if dry_run:
        typer.echo("Dry run; no services will be started.")
        typer.echo(" ".join(command))
        available, message = docker_compose_available()
        if not available:
            typer.echo(f"Note: {message}")
        if not os.environ.get("GRAFANA_ADMIN_PASSWORD"):
            typer.echo("Note: GRAFANA_ADMIN_PASSWORD must be set before a real up.")
        return
    available, message = docker_compose_available()
    if not available:
        _fail(message)
    if not os.environ.get("GRAFANA_ADMIN_PASSWORD"):
        _fail(
            "GRAFANA_ADMIN_PASSWORD is not set; export a strong unique value before starting "
            'Grafana (for example: export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)")'
        )
    if not yes and not typer.confirm(
        f"Start the {profile} stack from {destination}?", default=False
    ):
        typer.echo("Aborted; no services were started.")
        raise typer.Exit(1)
    typer.echo("Running: " + " ".join(command))
    code = _run_compose(command)
    if code != 0:
        raise typer.Exit(code)
    typer.echo("Stack started.")
    typer.echo("Prometheus: http://localhost:9090")
    typer.echo(f"Grafana: http://localhost:{configuration.spec.grafana.port}")


@app.command()
def down(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print commands without changing state."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Rendered directory."),
) -> None:
    """Stop the Compose stack without deleting named volumes."""

    configuration = _load(config)
    destination = _prepare(configuration, output)
    command = _compose_command(destination, "full", "down")
    if dry_run:
        typer.echo("Dry run; no services will be stopped.")
        typer.echo(" ".join(command))
        return
    available, message = docker_compose_available()
    if not available:
        _fail(message)
    if not yes and not typer.confirm(
        f"Stop the stack in {destination}? Named volumes will be kept.", default=False
    ):
        typer.echo("Aborted; no services were stopped.")
        raise typer.Exit(1)
    code = _run_compose(command, env=_with_ephemeral_password())
    if code != 0:
        raise typer.Exit(code)
    typer.echo("Stack stopped; named volumes were kept.")


def _service_rows(configuration: ObservabilityStack, ps_result: ComposePs) -> list[dict[str, Any]]:
    rows_by_service: dict[str, dict[str, Any]] = {}
    for row in ps_result.services:
        name = row.get("Service") or row.get("Name")
        if isinstance(name, str):
            rows_by_service[name] = row
    rows: list[dict[str, Any]] = []
    for name in expected_services(configuration):
        row = rows_by_service.get(name, {})
        rows.append(
            {
                "name": name,
                "state": row.get("State", "not_created"),
                "health": row.get("Health", ""),
                "image": row.get("Image", ""),
            }
        )
    return rows


@app.command()
def status(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON only."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Rendered directory."),
) -> None:
    """Report Compose service state without changing it."""

    configuration = _load(config, json_mode=as_json)
    destination = _prepare(configuration, output, json_mode=as_json)
    ps_result = compose_ps(destination / "compose.yaml")
    rows = _service_rows(configuration, ps_result)
    compose = build_compose(configuration)
    core_names = [
        name for name, service in compose["services"].items() if not service.get("profiles")
    ]
    states = {row["name"]: row["state"] for row in rows}
    if ps_result.status != "ok":
        state = "unknown"
    else:
        core_states = [states.get(name, "not_created") for name in core_names]
        if core_states and all(value == "running" for value in core_states):
            state = "running"
        elif any(value == "running" for value in core_states):
            state = "partial"
        else:
            state = "stopped"
    payload = {
        "stack": configuration.metadata.name,
        "compose_file": str(destination / "compose.yaml"),
        "state": state,
        "docker": ps_result.status,
        "message": ps_result.message,
        "services": rows,
    }
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    display = _console()
    display.print(f"Stack: {payload['stack']}")
    display.print(f"Compose: {payload['compose_file']}")
    display.print(f"State: {state} ({ps_result.message})")
    table = Table(title="Services")
    table.add_column("Service")
    table.add_column("State")
    table.add_column("Health")
    for row in rows:
        table.add_row(row["name"], row["state"], row["health"] or "-")
    display.print(table)


@app.command()
def query(
    config: Path = typer.Option(..., "--config", "-c", help="ObservabilityStack YAML file."),
    promql: str = typer.Option(..., "--query", "-q", help="PromQL query."),
    url: str | None = typer.Option(None, "--url", help="Prometheus base URL (overrides env)."),
    timeout: float = typer.Option(10.0, "--timeout", min=0.1, max=300.0),
    as_json: bool = typer.Option(False, "--json", help="Emit the Prometheus API JSON only."),
) -> None:
    """Query a running Prometheus using its HTTP API."""

    configuration = _load(config, json_mode=as_json)
    if not promql.strip():
        _fail("--query must not be empty", json_mode=as_json)
    base = url or os.environ.get("PROMETHEUS_URL") or configuration.spec.prometheus.external_url
    try:
        base = validate_http_url(base, field="Prometheus URL").rstrip("/")
    except ValueError as exc:
        _fail(str(exc), json_mode=as_json)
    endpoint = f"{base}/api/v1/query"
    try:
        response = httpx.get(endpoint, params={"query": promql}, timeout=timeout)
    except httpx.HTTPError as exc:
        _fail(f"Prometheus request failed: {exc}", json_mode=as_json)
    if response.status_code != 200:
        _fail(
            f"Prometheus returned HTTP {response.status_code}: {response.text[:300]}",
            json_mode=as_json,
        )
    try:
        payload = response.json()
    except ValueError:
        _fail("Prometheus returned a non-JSON response", json_mode=as_json)
    if payload.get("status") != "success":
        if as_json:
            typer.echo(json.dumps(payload, indent=2))
            raise typer.Exit(1)
        _fail(f"Prometheus API error: {payload.get('error', 'unknown error')}")
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    result = payload.get("data", {}).get("result", [])
    display = _console()
    if not result:
        display.print("No series matched the query.")
        return
    table = Table(title="Prometheus result")
    table.add_column("Labels")
    table.add_column("Value")
    for item in result:
        metric = ", ".join(
            f"{key}={value}" for key, value in sorted(item.get("metric", {}).items())
        )
        value = item.get("value", [None, ""])[1]
        table.add_row(metric or "{}", str(value))
    display.print(table)


@app.command()
def demo() -> None:
    """Validate, render, and syntax-check a three-node demo stack without a GPU."""

    try:
        run_demo()
    except DemoError as exc:
        _fail(str(exc))


@app.command()
def version() -> None:
    """Print the package version."""

    typer.echo(f"gpu-observability {__version__}")


def main() -> None:
    app()
