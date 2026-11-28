from __future__ import annotations

import hashlib
import re

import pytest

from conftest import parse_json, parse_yaml
from gpu_inference_observability.compose import IMAGES
from gpu_inference_observability.models import ObservabilityStack
from gpu_inference_observability.render import render


def test_expected_files_are_rendered(rendered) -> None:
    paths = {item.path for item in rendered.files}
    required = {
        "compose.yaml",
        "README.md",
        ".env.example",
        "render-manifest.json",
        "prometheus/prometheus.yml",
        "prometheus/rules/gpu.yml",
        "prometheus/rules/host.yml",
        "prometheus/rules/inference.yml",
        "prometheus/rules/gateway.yml",
        "prometheus/rules/platform.yml",
        "prometheus/targets/dcgm-exporter.json",
        "prometheus/targets/node-exporter.json",
        "grafana/provisioning/datasources/datasources.yml",
        "grafana/provisioning/dashboards/dashboards.yml",
        "grafana/dashboards/gpu-hardware.json",
        "grafana/dashboards/server-health.json",
        "grafana/dashboards/inference-performance.json",
        "grafana/dashboards/model-metrics.json",
        "grafana/dashboards/gateway-performance.json",
        "grafana/dashboards/infrastructure-overview.json",
        "otel/config.yaml",
        "loki/loki.yaml",
        "tempo/tempo.yaml",
        "alertmanager/alertmanager.yml",
        "alert-sink/server.py",
        "dcgm-exporter/counters.csv",
    }
    assert required <= paths
    assert len(rendered.files) == 30
    assert not (rendered.output_dir / ".env").exists()


def test_all_yaml_and_json_parse(rendered) -> None:
    for item in rendered.files:
        path = rendered.output_dir / item.path
        if item.path.endswith((".yaml", ".yml")):
            assert isinstance(parse_yaml(path), dict)
        elif item.path.endswith(".json"):
            assert isinstance(parse_json(path), (dict, list))


def test_no_secret_is_written(rendered) -> None:
    for item in rendered.files:
        text = (rendered.output_dir / item.path).read_text(encoding="utf-8")
        assert "GRAFANA_ADMIN_PASSWORD=admin" not in text
        assert "GF_SECURITY_ADMIN_PASSWORD: admin" not in text
        assert "admin_password:" not in text
        for match in re.finditer(r"GRAFANA_ADMIN_PASSWORD=([^\s\"']*)", text):
            assert match.group(1) == ""
    env_example = (rendered.output_dir / ".env.example").read_text(encoding="utf-8")
    assert "GRAFANA_ADMIN_PASSWORD=\n" in env_example
    compose = (rendered.output_dir / "compose.yaml").read_text(encoding="utf-8")
    assert "${GRAFANA_ADMIN_PASSWORD:?" in compose


def test_images_are_pinned(rendered) -> None:
    compose = parse_yaml(rendered.output_dir / "compose.yaml")
    for service in compose["services"].values():
        image = service["image"]
        assert ":latest" not in image
        assert image in IMAGES.values()
        assert ":" in image.rsplit("/", 1)[-1]


def test_compose_profiles_and_services(rendered) -> None:
    compose = parse_yaml(rendered.output_dir / "compose.yaml")
    assert compose["name"] == "pai-obs-demo-private-ai"
    assert compose["services"]["loki"]["profiles"] == ["full"]
    assert compose["services"]["tempo"]["profiles"] == ["full"]
    assert compose["services"]["alertmanager"]["profiles"] == ["full"]
    assert "profiles" not in compose["services"]["prometheus"]
    assert "profiles" not in compose["services"]["grafana"]
    assert "privileged" not in compose["services"]["dcgm-exporter"]
    devices = compose["services"]["dcgm-exporter"]["deploy"]["resources"]["reservations"]["devices"]
    assert devices[0]["driver"] == "nvidia"
    assert devices[0]["capabilities"] == ["gpu"]
    assert compose["services"]["prometheus"]["ports"] == [
        "${PROMETHEUS_BIND_ADDRESS:-127.0.0.1}:9090:9090"
    ]
    assert compose["services"]["grafana"]["ports"] == [
        "${GRAFANA_BIND_ADDRESS:-127.0.0.1}:3000:3000"
    ]


def test_prometheus_config(rendered) -> None:
    prometheus = parse_yaml(rendered.output_dir / "prometheus/prometheus.yml")
    assert prometheus["global"]["scrape_interval"] == "15s"
    assert prometheus["global"]["evaluation_interval"] == "15s"
    assert prometheus["rule_files"] == ["/etc/prometheus/rules/*.yml"]
    job_names = [job["job_name"] for job in prometheus["scrape_configs"]]
    assert "prometheus" in job_names
    assert "dcgm-exporter" in job_names
    assert "node-exporter" in job_names
    assert "inference-vllm-main" in job_names
    assert "inference-sglang-main" in job_names
    assert "inference-triton-main" in job_names
    assert "gateway-private-gateway" in job_names
    assert "otel-collector" in job_names
    assert "otel-metrics" in job_names
    assert "remote_write" not in prometheus
    assert prometheus["alerting"]["alertmanagers"][0]["static_configs"][0]["targets"] == [
        "alertmanager:9093"
    ]
    triton = next(
        job for job in prometheus["scrape_configs"] if job["job_name"] == "inference-triton-main"
    )
    assert triton["metric_relabel_configs"][0]["source_labels"] == ["model"]


def test_rule_files_have_expected_groups(rendered) -> None:
    for name in ("gpu", "host", "inference", "gateway", "platform"):
        document = parse_yaml(rendered.output_dir / f"prometheus/rules/{name}.yml")
        assert document["groups"][0]["name"] == name
        assert document["groups"][0]["rules"]


def test_grafana_provisioning_and_dashboards(rendered) -> None:
    datasources = parse_yaml(
        rendered.output_dir / "grafana/provisioning/datasources/datasources.yml"
    )
    assert datasources["apiVersion"] == 1
    assert [item["name"] for item in datasources["datasources"]] == [
        "Prometheus",
        "Loki",
        "Tempo",
    ]
    provider = parse_yaml(rendered.output_dir / "grafana/provisioning/dashboards/dashboards.yml")
    assert provider["providers"][0]["options"]["path"] == "/var/lib/grafana/dashboards"
    dashboards = sorted((rendered.output_dir / "grafana/dashboards").glob("*.json"))
    assert len(dashboards) == 6
    assert {path.stem for path in dashboards} == set(rendered.dashboards)


def test_otel_loki_tempo_alertmanager_configs(rendered) -> None:
    otel = parse_yaml(rendered.output_dir / "otel/config.yaml")
    assert otel["receivers"]["otlp"]["protocols"]["grpc"]["endpoint"] == "0.0.0.0:4317"
    assert otel["receivers"]["otlp"]["protocols"]["http"]["endpoint"] == "0.0.0.0:4318"
    assert set(otel["service"]["pipelines"]) == {"metrics", "logs", "traces"}
    assert otel["exporters"]["prometheus"]["endpoint"] == "0.0.0.0:8889"
    assert otel["exporters"]["prometheus"]["resource_constant_labels"]["included"] == ["*"]
    assert "resource_to_telemetry_conversion" not in otel["exporters"]["prometheus"]
    assert otel["exporters"]["otlphttp/loki"]["endpoint"] == "http://loki:3100/otlp"
    assert otel["exporters"]["otlp/tempo"]["endpoint"] == "tempo:4317"

    loki = parse_yaml(rendered.output_dir / "loki/loki.yaml")
    assert loki["auth_enabled"] is False
    assert loki["schema_config"]["configs"][0]["schema"] == "v13"
    assert loki["limits_config"]["allow_structured_metadata"] is True

    tempo = parse_yaml(rendered.output_dir / "tempo/tempo.yaml")
    assert tempo["storage"]["trace"]["backend"] == "local"
    assert tempo["overrides"]["defaults"]["compaction"]["block_retention"] == "24h"
    assert "compactor" not in tempo
    assert (
        tempo["distributor"]["receivers"]["otlp"]["protocols"]["grpc"]["endpoint"] == "0.0.0.0:4317"
    )

    alertmanager = parse_yaml(rendered.output_dir / "alertmanager/alertmanager.yml")
    receiver = alertmanager["receivers"][0]
    assert alertmanager["route"]["receiver"] == "alert-sink"
    assert receiver["webhook_configs"][0]["url"] == "http://alert-sink:9099/alerts"
    assert (
        "http://alert-sink" in (rendered.output_dir / "alertmanager/alertmanager.yml").read_text()
    )


def test_render_is_deterministic(stack: ObservabilityStack, tmp_path) -> None:
    first = render(stack, tmp_path / "one")
    second = render(stack, tmp_path / "two")
    first_files = {item.path: (first.output_dir / item.path).read_bytes() for item in first.files}
    second_files = {
        item.path: (second.output_dir / item.path).read_bytes() for item in second.files
    }
    assert first_files == second_files
    assert first.files == second.files


def test_manifest_records_digests(rendered) -> None:
    manifest = parse_json(rendered.output_dir / "render-manifest.json")
    assert manifest["apiVersion"] == "pai/v1"
    assert manifest["kind"] == "RenderedObservabilityStack"
    assert manifest["metadata"]["name"] == "demo-private-ai"
    assert manifest["spec"]["version"] == "0.1.0"
    assert len(manifest["spec"]["dashboards"]) == 6
    assert manifest["spec"]["targets"]["dcgm_targets"] == 3
    assert manifest["spec"]["files"]
    for item in manifest["spec"]["files"]:
        data = (rendered.output_dir / item["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha256"]
        assert len(data) == item["size"]


def test_remote_write_is_optional(stack: ObservabilityStack, tmp_path) -> None:
    config = stack.model_copy(deep=True)
    config.spec.prometheus.remote_write_url = "https://prometheus.example.com/api/v1/write"
    result = render(config, tmp_path / "remote")
    prometheus = parse_yaml(result.output_dir / "prometheus/prometheus.yml")
    assert prometheus["remote_write"] == [{"url": "https://prometheus.example.com/api/v1/write"}]


def test_otel_disabled_removes_service_and_pipeline(stack: ObservabilityStack, tmp_path) -> None:
    config = stack.model_copy(deep=True)
    config.spec.otel.enabled = False
    result = render(config, tmp_path / "no-otel")
    compose = parse_yaml(result.output_dir / "compose.yaml")
    assert "otel-collector" not in compose["services"]
    assert "loki" not in compose["services"]
    prometheus = parse_yaml(result.output_dir / "prometheus/prometheus.yml")
    assert "otel-collector" not in [job["job_name"] for job in prometheus["scrape_configs"]]
    assert not (result.output_dir / "otel/config.yaml").exists()
    datasources = parse_yaml(result.output_dir / "grafana/provisioning/datasources/datasources.yml")
    assert [item["name"] for item in datasources["datasources"]] == ["Prometheus"]


def test_dashboard_subset_and_grafana_port(stack: ObservabilityStack, tmp_path) -> None:
    config = stack.model_copy(deep=True)
    config.spec.grafana.dashboards = ["gpu-hardware"]
    config.spec.grafana.port = 3001
    result = render(config, tmp_path / "subset")
    dashboards = list((result.output_dir / "grafana/dashboards").glob("*.json"))
    assert [path.stem for path in dashboards] == ["gpu-hardware"]
    compose = parse_yaml(result.output_dir / "compose.yaml")
    assert compose["services"]["grafana"]["ports"] == [
        "${GRAFANA_BIND_ADDRESS:-127.0.0.1}:3001:3000"
    ]
    assert (
        compose["services"]["grafana"]["environment"]["GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH"]
        == "/var/lib/grafana/dashboards/gpu-hardware.json"
    )


def test_render_rejects_file_as_output(stack: ObservabilityStack, tmp_path) -> None:
    path = tmp_path / "file"
    path.write_text("not a directory")
    with pytest.raises(Exception, match="not a directory"):
        render(stack, path)


def test_rerender_removes_stale_owned_files(stack: ObservabilityStack, tmp_path) -> None:
    output = tmp_path / "same-dir"
    render(stack, output)
    assert (output / "grafana/dashboards/server-health.json").is_file()
    assert (output / "otel/config.yaml").is_file()

    config = stack.model_copy(deep=True)
    config.spec.grafana.dashboards = ["gpu-hardware"]
    config.spec.otel.enabled = False
    result = render(config, output)

    assert not (output / "grafana/dashboards/server-health.json").exists()
    assert not (output / "otel/config.yaml").exists()
    assert not (output / "loki/loki.yaml").exists()
    assert not (output / "tempo/tempo.yaml").exists()
    assert (output / "grafana/dashboards/gpu-hardware.json").is_file()
    assert {path.stem for path in (output / "grafana/dashboards").glob("*.json")} == {
        "gpu-hardware"
    }
    assert result.dashboards == ["gpu-hardware"]
