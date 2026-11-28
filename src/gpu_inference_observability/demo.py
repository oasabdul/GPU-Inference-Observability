"""Deterministic demo: validate, render, and syntax-check a three-node stack."""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from rich.console import Console

from .alerts import build_rule_files
from .config import load_config_text
from .dockercompose import ComposeCheck, validate_compose
from .render import RenderResult, render


class DemoError(Exception):
    """Raised when the rendered demo stack is invalid."""


@dataclass(frozen=True)
class DemoResult:
    output_dir: Path
    rendered: RenderResult
    compose_check: ComposeCheck
    rule_count: int


def demo_config_dict() -> dict[str, Any]:
    """Return the in-memory configuration used by ``gpu-observability demo``."""

    return {
        "apiVersion": "pai/v1",
        "kind": "ObservabilityStack",
        "metadata": {"name": "demo-private-ai"},
        "spec": {
            "prometheus": {
                "retention": "15d",
                "scrape_interval": "15s",
                "evaluation_interval": "15s",
                "external_url": "http://localhost:9090",
            },
            "grafana": {
                "port": 3000,
                "admin_user": "admin",
                "dashboards": [
                    "gpu-hardware",
                    "server-health",
                    "inference-performance",
                    "model-metrics",
                    "gateway-performance",
                    "infrastructure-overview",
                ],
            },
            "nodes": [
                {
                    "node_id": "gpu-01",
                    "address": "10.0.0.11",
                    "labels": {"site": "dc1", "gpu_model": "rtx-pro-6000-blackwell"},
                },
                {
                    "node_id": "gpu-02",
                    "address": "10.0.0.12",
                    "labels": {"site": "dc1", "gpu_model": "h100-sxm"},
                },
                {
                    "node_id": "gpu-03",
                    "address": "10.0.0.13",
                    "labels": {"site": "dc2", "gpu_model": "h200"},
                },
            ],
            "inference": [
                {
                    "name": "vllm-main",
                    "engine": "vllm",
                    "address": "10.0.0.11:8000",
                    "metrics_path": "/metrics",
                },
                {
                    "name": "sglang-main",
                    "engine": "sglang",
                    "address": "10.0.0.12:30000",
                    "metrics_path": "/metrics",
                },
                {
                    "name": "triton-main",
                    "engine": "triton",
                    "address": "10.0.0.13:8002",
                    "metrics_path": "/metrics",
                },
            ],
            "gateway": [
                {
                    "name": "private-gateway",
                    "address": "10.0.0.10:8080",
                    "metrics_path": "/metrics",
                }
            ],
            "alerts": {
                "gpu_temperature_c": 85,
                "gpu_memory_free_ratio": 0.05,
                "gpu_memory_used_ratio": 0.90,
                "gpu_power_ratio": 1.1,
                "request_failure_ratio": 0.05,
                "p95_latency_seconds": 30,
                "disk_free_ratio": 0.10,
                "queue_depth": 32,
            },
            "otel": {
                "enabled": True,
                "otlp_http_port": 4318,
                "otlp_grpc_port": 4317,
                "logs_enabled": True,
                "traces_enabled": True,
            },
        },
    }


def run_demo(
    *,
    output_dir: str | Path | None = None,
    console: Console | None = None,
) -> DemoResult:
    """Render the demo stack and print a human-readable summary."""

    output = (
        Path(output_dir)
        if output_dir is not None
        else Path(tempfile.mkdtemp(prefix="gpu-observability-demo-"))
    )
    configuration = load_config_text(yaml.safe_dump(demo_config_dict()), source="<demo>")
    rendered = render(configuration, output)
    rule_count = sum(
        len(group["rules"])
        for document in build_rule_files(configuration).values()
        for group in document["groups"]
    )
    compose_check = validate_compose(output / "compose.yaml")
    if compose_check.status == "failed":
        raise DemoError(compose_check.message)

    display = console or Console(file=sys.stdout)
    display.print("[bold]GPU inference observability demo[/bold]")
    display.print("")
    display.print(f"Configuration: {configuration.metadata.name} (apiVersion pai/v1)")
    display.print(
        f"Targets: {len(configuration.spec.nodes)} nodes, "
        f"{len(configuration.spec.inference)} inference, "
        f"{len(configuration.spec.gateway)} gateway"
    )
    display.print(f"Dashboards: {len(rendered.dashboards)} ({', '.join(rendered.dashboards)})")
    display.print(f"Alert rules: {rule_count}")
    display.print(f"Rendered files: {len(rendered.files)}")
    display.print(f"Output: {output}", soft_wrap=True)
    display.print("")
    display.print("Service URLs (host ports bind to loopback by default):")
    display.print("  Prometheus:  http://localhost:9090")
    display.print(f"  Grafana:     http://localhost:{configuration.spec.grafana.port}")
    display.print("  Alertmanager: http://localhost:9093 (full profile)")
    display.print(f"  OTLP HTTP:   http://localhost:{configuration.spec.otel.otlp_http_port}")
    display.print(f"  OTLP gRPC:   localhost:{configuration.spec.otel.otlp_grpc_port}")
    display.print("  Loki:        http://localhost:3100 (full profile)")
    display.print("  Tempo:       http://localhost:3200 (full profile)")
    display.print("")
    if compose_check.status == "passed":
        display.print("Compose validation: passed (docker compose config --quiet)")
    else:
        display.print(f"Compose validation: skipped ({compose_check.message})")
    display.print("")
    display.print("No secret was generated or written to the output directory.")
    display.print("Grafana requires GRAFANA_ADMIN_PASSWORD at Compose runtime.")
    display.print("Next steps:")
    display.print(f"  cd {output}", soft_wrap=True)
    display.print('  export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)"')
    display.print("  docker compose up -d")
    display.print("  docker compose --profile full up -d   # adds Loki, Tempo, Alertmanager")
    display.print("")
    display.print("The demo does not require a GPU or a running Docker daemon.")

    return DemoResult(
        output_dir=output,
        rendered=rendered,
        compose_check=compose_check,
        rule_count=rule_count,
    )
