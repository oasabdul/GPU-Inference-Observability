from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from conftest import parse_yaml
from gpu_inference_observability.compose import IMAGES, build_compose, expected_services
from gpu_inference_observability.dockercompose import (
    docker_compose_available,
    parse_compose_ps,
    validate_compose,
)
from gpu_inference_observability.models import ObservabilityStack


def test_compose_document_structure(stack: ObservabilityStack) -> None:
    compose = build_compose(stack)
    assert compose["name"] == "pai-obs-demo-private-ai"
    assert set(compose["services"]) == set(expected_services(stack))
    assert compose["services"]["prometheus"]["image"] == IMAGES["prometheus"]
    assert compose["services"]["grafana"]["image"] == IMAGES["grafana"]
    assert compose["services"]["dcgm-exporter"]["image"] == IMAGES["dcgm-exporter"]
    assert compose["services"]["node-exporter"]["image"] == IMAGES["node-exporter"]
    assert compose["services"]["otel-collector"]["image"] == IMAGES["otel-collector"]
    assert compose["services"]["loki"]["profiles"] == ["full"]
    assert compose["services"]["tempo"]["profiles"] == ["full"]
    assert compose["services"]["alertmanager"]["profiles"] == ["full"]
    assert compose["services"]["alertmanager"]["depends_on"] == ["alert-sink"]


def test_no_latest_tags_and_all_ports_bind_loopback(stack: ObservabilityStack) -> None:
    compose = build_compose(stack)
    for name, service in compose["services"].items():
        assert ":latest" not in service["image"], name
        for port in service.get("ports", []):
            assert port.startswith("${"), (name, port)
            assert ":-127.0.0.1}" in port, (name, port)
    for name, service in compose["services"].items():
        assert service.get("privileged") is not True, name
        assert service.get("network_mode") != "host", name


def test_gpu_reservation_and_no_default_password(stack: ObservabilityStack) -> None:
    compose = build_compose(stack)
    gpu = compose["services"]["dcgm-exporter"]["deploy"]["resources"]["reservations"]["devices"][0]
    assert gpu == {"driver": "nvidia", "count": "all", "capabilities": ["gpu"]}
    password = compose["services"]["grafana"]["environment"]["GF_SECURITY_ADMIN_PASSWORD"]
    assert password.startswith("${GRAFANA_ADMIN_PASSWORD:?")
    assert "admin" not in password


def test_alert_sink_is_nonroot_read_only(stack: ObservabilityStack) -> None:
    compose = build_compose(stack)
    sink = compose["services"]["alert-sink"]
    assert sink["user"] == "65534:65534"
    assert sink["read_only"] is True
    assert sink["image"] == IMAGES["alert-sink"]
    assert "ports" not in sink


def test_otel_disabled_compose(stack: ObservabilityStack) -> None:
    config = stack.model_copy(deep=True)
    config.spec.otel.enabled = False
    compose = build_compose(config)
    assert "otel-collector" not in compose["services"]
    assert "loki" not in compose["services"]
    assert "tempo" not in compose["services"]
    assert "alertmanager" in compose["services"]


def test_docker_compose_config_passes_when_available(rendered) -> None:
    check = validate_compose(rendered.output_dir / "compose.yaml")
    if check.status == "skipped":
        pytest.skip(check.message)
    assert check.status == "passed", check.message


def test_generated_example_compose_config_passes_when_available() -> None:
    path = Path(__file__).parents[2] / "examples/generated/compose.yaml"
    if not path.exists():
        pytest.skip("examples/generated has not been rendered in this checkout")
    check = validate_compose(path)
    if check.status == "skipped":
        pytest.skip(check.message)
    assert check.status == "passed", check.message


def test_compose_config_does_not_need_a_daemon(rendered) -> None:
    available, _ = docker_compose_available()
    if not available:
        pytest.skip("docker compose is unavailable")
    env = dict(os.environ, GRAFANA_ADMIN_PASSWORD="throwaway")
    result = subprocess.run(
        ["docker", "compose", "-f", str(rendered.output_dir / "compose.yaml"), "config", "--quiet"],
        capture_output=True,
        text=True,
        env=env,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_parse_compose_ps_accepts_array_and_lines() -> None:
    array = '[{"Service": "grafana", "State": "running"}]'
    lines = '{"Service": "grafana", "State": "running"}\n{"Service": "loki", "State": "exited"}'
    assert parse_compose_ps(array)[0]["Service"] == "grafana"
    assert len(parse_compose_ps(lines)) == 2
    assert parse_compose_ps("") == []
    assert parse_compose_ps("not json") == []


def test_rendered_compose_parses(rendered) -> None:
    compose = parse_yaml(rendered.output_dir / "compose.yaml")
    assert compose["services"]["prometheus"]["image"] == "prom/prometheus:v3.16.0"
    assert compose["services"]["grafana"]["image"] == "grafana/grafana:13.3.2"
    assert compose["services"]["dcgm-exporter"]["image"].endswith("4.6.1-4.8.4-distroless")
