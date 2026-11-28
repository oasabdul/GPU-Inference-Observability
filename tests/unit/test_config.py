from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from conftest import dump
from gpu_inference_observability.config import ConfigError, load_config_text
from gpu_inference_observability.models import DASHBOARD_IDS, ObservabilityStack


def load(data: dict) -> ObservabilityStack:
    return load_config_text(dump(data), source="<test>")


def expect_invalid(data: dict) -> ConfigError:
    with pytest.raises(ConfigError) as caught:
        load(data)
    return caught.value


def test_valid_minimal_config_uses_defaults() -> None:
    data = {
        "apiVersion": "pai/v1",
        "kind": "ObservabilityStack",
        "metadata": {"name": "minimal"},
        "spec": {"nodes": [{"node_id": "gpu-01", "address": "10.0.0.11"}]},
    }
    config = load(data)
    assert config.metadata.name == "minimal"
    assert config.spec.prometheus.retention == "15d"
    assert config.spec.prometheus.scrape_interval == "15s"
    assert config.spec.grafana.port == 3000
    assert config.spec.grafana.admin_user == "admin"
    assert config.spec.grafana.dashboards == list(DASHBOARD_IDS)
    assert config.spec.nodes[0].dcgm_port == 9400
    assert config.spec.nodes[0].node_exporter_port == 9100
    assert config.spec.alerts.gpu_temperature_c == 85
    assert config.spec.otel.enabled is True


def test_demo_config_is_valid(stack: ObservabilityStack) -> None:
    assert stack.apiVersion == "pai/v1"
    assert stack.kind == "ObservabilityStack"
    assert len(stack.spec.nodes) == 3
    assert len(stack.spec.inference) == 3
    assert len(stack.spec.gateway) == 1
    assert stack.spec.nodes[0].labels["site"] == "dc1"


def test_unknown_root_key_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["unexpected"] = True
    error = expect_invalid(data)
    assert any("unexpected" in issue.path for issue in error.issues)
    assert any(issue.type == "extra_forbidden" for issue in error.issues)


def test_unknown_spec_key_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["unexpected"] = {}
    error = expect_invalid(data)
    assert any("unexpected" in issue.path for issue in error.issues)


def test_unknown_node_key_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"][0]["rack"] = "r1"
    error = expect_invalid(data)
    assert any("rack" in issue.path for issue in error.issues)


def test_grafana_password_field_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["grafana"]["admin_password"] = "not-allowed"
    error = expect_invalid(data)
    assert any("admin_password" in issue.path for issue in error.issues)
    serialized = str(error.as_dict())
    assert "not-allowed" not in serialized


def test_missing_required_sections(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    del data["spec"]
    error = expect_invalid(data)
    assert any(issue.path == "spec" for issue in error.issues)

    data = copy.deepcopy(config_dict)
    del data["metadata"]
    error = expect_invalid(data)
    assert any(issue.path == "metadata" for issue in error.issues)


def test_empty_nodes_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"] = []
    error = expect_invalid(data)
    assert any("nodes" in issue.path for issue in error.issues)


def test_duplicate_node_ids_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"][1]["node_id"] = data["spec"]["nodes"][0]["node_id"]
    error = expect_invalid(data)
    assert any("duplicate node_id" in issue.message for issue in error.issues)


def test_duplicate_node_addresses_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"][1]["address"] = data["spec"]["nodes"][0]["address"]
    error = expect_invalid(data)
    assert any("duplicate node addresses" in issue.message for issue in error.issues)


@pytest.mark.parametrize("port", [0, 70000, 9090])
def test_invalid_grafana_ports_rejected(config_dict: dict, port: int) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["grafana"]["port"] = port
    error = expect_invalid(data)
    assert error.issues


def test_invalid_node_address_rejected(config_dict: dict) -> None:
    for address in ("http://10.0.0.11", "10.0.0.11:9400", "host/path", "bad host"):
        data = copy.deepcopy(config_dict)
        data["spec"]["nodes"][0]["address"] = address
        error = expect_invalid(data)
        assert error.issues


def test_invalid_inference_address_rejected(config_dict: dict) -> None:
    for address in ("10.0.0.11", "http://10.0.0.11:8000", "10.0.0.11:99999"):
        data = copy.deepcopy(config_dict)
        data["spec"]["inference"][0]["address"] = address
        error = expect_invalid(data)
        assert error.issues


def test_unsupported_engine_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["inference"][0]["engine"] = "tgi"
    error = expect_invalid(data)
    assert any("engine" in issue.path for issue in error.issues)


def test_duplicate_inference_names_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["inference"][1]["name"] = data["spec"]["inference"][0]["name"]
    error = expect_invalid(data)
    assert any("duplicate inference target names" in issue.message for issue in error.issues)


def test_duplicate_inference_endpoint_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["inference"][1]["address"] = data["spec"]["inference"][0]["address"]
    data["spec"]["inference"][1]["metrics_path"] = data["spec"]["inference"][0]["metrics_path"]
    error = expect_invalid(data)
    assert any("duplicate inference address" in issue.message for issue in error.issues)


def test_invalid_metrics_path_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["inference"][0]["metrics_path"] = "metrics?x=1"
    error = expect_invalid(data)
    assert any("metrics_path" in issue.path for issue in error.issues)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("gpu_temperature_c", 120),
        ("gpu_temperature_c", 40),
        ("gpu_memory_free_ratio", 0.0),
        ("gpu_memory_free_ratio", 0.9),
        ("gpu_memory_used_ratio", 0.2),
        ("gpu_memory_used_ratio", 1.0),
        ("gpu_power_ratio", 0.5),
        ("gpu_power_ratio", 3.0),
        ("request_failure_ratio", 0.0),
        ("request_failure_ratio", 0.9),
        ("p95_latency_seconds", 0.0),
        ("p95_latency_seconds", 1000),
        ("disk_free_ratio", 0.0),
        ("disk_free_ratio", 0.9),
        ("queue_depth", 0),
    ],
)
def test_unsafe_alert_thresholds_rejected(config_dict: dict, field: str, value: float) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["alerts"][field] = value
    error = expect_invalid(data)
    assert any(field in issue.path for issue in error.issues)


def test_custom_alert_thresholds_are_rendered_values(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["alerts"].update(
        {
            "gpu_temperature_c": 75,
            "gpu_memory_free_ratio": 0.2,
            "gpu_memory_used_ratio": 0.92,
            "gpu_power_ratio": 1.3,
            "request_failure_ratio": 0.02,
            "p95_latency_seconds": 12,
            "disk_free_ratio": 0.2,
            "queue_depth": 64,
        }
    )
    config = load(data)
    assert config.spec.alerts.gpu_temperature_c == 75
    assert config.spec.alerts.gpu_memory_used_ratio == 0.92
    assert config.spec.alerts.queue_depth == 64


def test_unknown_dashboard_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["grafana"]["dashboards"] = ["gpu-hardware", "not-a-dashboard"]
    error = expect_invalid(data)
    assert any("dashboards" in issue.path for issue in error.issues)


def test_empty_dashboard_list_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["grafana"]["dashboards"] = []
    error = expect_invalid(data)
    assert any("dashboards" in issue.path for issue in error.issues)


def test_duplicate_dashboard_list_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["grafana"]["dashboards"] = ["gpu-hardware", "gpu-hardware"]
    error = expect_invalid(data)
    assert any("duplicate dashboard IDs" in issue.message for issue in error.issues)


def test_environment_interpolation_and_defaults() -> None:
    text = """\
apiVersion: pai/v1
kind: ObservabilityStack
metadata:
  name: ${STACK_NAME}
spec:
  grafana:
    port: ${GRAFANA_PORT:-3001}
  nodes:
    - node_id: gpu-01
      address: ${NODE_ADDRESS}
      dcgm_port: ${DCGM_PORT:-9400}
"""
    config = load_config_text(
        text,
        environ={
            "STACK_NAME": "env-stack",
            "NODE_ADDRESS": "10.1.2.3",
        },
    )
    assert config.metadata.name == "env-stack"
    assert config.spec.grafana.port == 3001
    assert config.spec.nodes[0].address == "10.1.2.3"
    assert config.spec.nodes[0].dcgm_port == 9400


def test_missing_environment_variable_is_explicit() -> None:
    text = """\
apiVersion: pai/v1
kind: ObservabilityStack
metadata:
  name: ${MISSING_NAME}
spec:
  nodes: []
"""
    with pytest.raises(ConfigError) as caught:
        load_config_text(text, environ={})
    assert any(issue.type == "missing_environment_variable" for issue in caught.value.issues)
    assert "MISSING_NAME" in caught.value.issues[0].message


def test_invalid_yaml_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        load_config_text("apiVersion: [unclosed", source="<test>")
    assert caught.value.issues[0].type == "yaml"


def test_non_mapping_root_rejected() -> None:
    with pytest.raises(ConfigError) as caught:
        load_config_text("- just\n- a\n- list\n", source="<test>")
    assert caught.value.issues[0].type == "type"


@pytest.mark.parametrize("name", ["Uppercase", "-leading", "trailing-", "space name", "a"])
def test_metadata_name_validation(config_dict: dict, name: str) -> None:
    data = copy.deepcopy(config_dict)
    data["metadata"]["name"] = name
    if name == "a":
        assert load(data).metadata.name == "a"
        return
    error = expect_invalid(data)
    assert any("metadata" in issue.path for issue in error.issues)


def test_kind_and_apiversion_are_literal(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["kind"] = "Other"
    error = expect_invalid(data)
    assert any("kind" in issue.path for issue in error.issues)
    data = copy.deepcopy(config_dict)
    data["apiVersion"] = "pai/v2"
    error = expect_invalid(data)
    assert any("apiVersion" in issue.path for issue in error.issues)


def test_remote_write_url_rejects_credentials(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["prometheus"]["remote_write_url"] = "https://user:secret@example.com/write"
    error = expect_invalid(data)
    assert any("remote_write_url" in issue.path for issue in error.issues)
    assert "user:secret@" not in str(error.as_dict())


def test_otel_port_conflicts_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["otel"]["otlp_http_port"] = 3100
    error = expect_invalid(data)
    assert any("otlp_http_port" in issue.message for issue in error.issues)

    data = copy.deepcopy(config_dict)
    data["spec"]["otel"]["otlp_http_port"] = data["spec"]["otel"]["otlp_grpc_port"]
    error = expect_invalid(data)
    assert any("distinct" in issue.message for issue in error.issues)


def test_reserved_node_label_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"][0]["labels"]["node_id"] = "other"
    error = expect_invalid(data)
    assert any("reserved" in issue.message for issue in error.issues)


def test_node_port_collision_rejected(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["nodes"][0]["dcgm_port"] = 9400
    data["spec"]["nodes"][0]["node_exporter_port"] = 9400
    error = expect_invalid(data)
    assert any("must differ" in issue.message for issue in error.issues)


def test_invalid_remote_write_scheme(config_dict: dict) -> None:
    data = copy.deepcopy(config_dict)
    data["spec"]["prometheus"]["remote_write_url"] = "ftp://example.com/write"
    error = expect_invalid(data)
    assert any("remote_write_url" in issue.path for issue in error.issues)


def test_yaml_document_must_not_be_empty() -> None:
    with pytest.raises(ConfigError) as caught:
        load_config_text("", source="<test>")
    assert caught.value.issues[0].type == "empty"


def test_config_file_loading(tmp_path: Path, config_dict: dict) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config_dict), encoding="utf-8")
    from gpu_inference_observability.config import load_config

    config = load_config(path)
    assert config.metadata.name == config_dict["metadata"]["name"]
