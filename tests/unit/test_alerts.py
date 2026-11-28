from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import parse_yaml
from gpu_inference_observability.alerts import RUNBOOK_BASE, build_rule_files
from gpu_inference_observability.models import ObservabilityStack
from gpu_inference_observability.promql import validate_expression
from gpu_inference_observability.utils import parse_duration_seconds

ROOT = Path(__file__).parents[2]

REQUIRED_ALERTS = {
    "GpuExporterDown",
    "GpuTemperatureHigh",
    "GpuMemoryExhausted",
    "GpuMemoryPressureHigh",
    "GpuXidErrors",
    "GpuPowerAbnormal",
    "NodeExporterDown",
    "DiskSpaceLow",
    "InferenceRuntimeDown",
    "InferenceP95LatencyHigh",
    "InferenceQueueDepthHigh",
    "TritonRequestFailureRatioHigh",
    "GatewayExporterDown",
    "GatewayRequestFailureRatioHigh",
    "GatewayP95LatencyHigh",
    "GatewayUpstreamDown",
    "PrometheusConfigReloadFailed",
    "PrometheusRuleEvaluationFailures",
    "OtelCollectorDown",
}


def all_rules(stack: ObservabilityStack) -> list[dict]:
    return [
        rule
        for document in build_rule_files(stack).values()
        for group in document["groups"]
        for rule in group["rules"]
    ]


def test_all_required_alerts_exist(stack: ObservabilityStack) -> None:
    names = {rule["alert"] for rule in all_rules(stack)}
    assert names == REQUIRED_ALERTS


def test_every_rule_has_required_fields_and_runbook(stack: ObservabilityStack) -> None:
    for rule in all_rules(stack):
        assert rule["expr"].strip()
        assert rule["for"].strip()
        validate_expression(rule["expr"])
        assert rule["labels"]["severity"] in {"critical", "warning", "info"}
        assert rule["labels"]["component"] in {"gpu", "host", "inference", "gateway", "platform"}
        assert rule["annotations"]["summary"].strip()
        assert rule["annotations"]["description"].strip()
        assert rule["annotations"]["runbook_url"].startswith(RUNBOOK_BASE + "#")
        assert parse_duration_seconds(rule["for"]) > 0


def test_rule_names_are_unique(stack: ObservabilityStack) -> None:
    names = [rule["alert"] for rule in all_rules(stack)]
    assert len(names) == len(set(names))


def test_rendered_rule_files_parse(rendered) -> None:
    files = sorted((rendered.output_dir / "prometheus/rules").glob("*.yml"))
    assert len(files) == 5
    count = 0
    for path in files:
        document = parse_yaml(path)
        assert document["groups"]
        for group in document["groups"]:
            count += len(group["rules"])
    assert count == 19


def test_thresholds_are_templated(stack: ObservabilityStack) -> None:
    config = stack.model_copy(deep=True)
    config.spec.alerts.gpu_temperature_c = 75
    config.spec.alerts.gpu_memory_free_ratio = 0.12
    config.spec.alerts.gpu_memory_used_ratio = 0.92
    config.spec.alerts.gpu_power_ratio = 1.35
    config.spec.alerts.request_failure_ratio = 0.02
    config.spec.alerts.p95_latency_seconds = 12
    config.spec.alerts.disk_free_ratio = 0.2
    config.spec.alerts.queue_depth = 64
    rules = {rule["alert"]: rule for rule in all_rules(config)}
    assert "> 75" in rules["GpuTemperatureHigh"]["expr"]
    assert "0.12" in rules["GpuMemoryExhausted"]["expr"]
    assert "> 0.92" in rules["GpuMemoryPressureHigh"]["expr"]
    assert "1.35" in rules["GpuPowerAbnormal"]["expr"]
    assert "0.02" in rules["GatewayRequestFailureRatioHigh"]["expr"]
    assert "> 12" in rules["InferenceP95LatencyHigh"]["expr"]
    assert "0.2" in rules["DiskSpaceLow"]["expr"]
    assert "64" in rules["InferenceQueueDepthHigh"]["expr"]


def test_gpu_memory_pressure_alert_uses_used_over_total(stack: ObservabilityStack) -> None:
    rules = {rule["alert"]: rule for rule in all_rules(stack)}
    rule = rules["GpuMemoryPressureHigh"]
    assert rule["for"] == "10m"
    assert rule["labels"] == {"severity": "warning", "component": "gpu"}
    assert "DCGM_FI_DEV_FB_USED" in rule["expr"]
    assert "DCGM_FI_DEV_FB_FREE" in rule["expr"]
    assert "> 0.9" in rule["expr"]
    assert rule["annotations"]["runbook_url"].endswith("#gpu-memory-pressure-high")
    assert "framebuffer" in rule["annotations"]["description"]


def test_otel_rule_is_removed_when_disabled(stack: ObservabilityStack) -> None:
    config = stack.model_copy(deep=True)
    config.spec.otel.enabled = False
    names = {rule["alert"] for rule in all_rules(config)}
    assert "OtelCollectorDown" not in names
    assert len(names) == 18


def test_no_prompt_or_secret_in_annotations(stack: ObservabilityStack) -> None:
    text = str(all_rules(stack))
    for forbidden in ("prompt", "completion", "api_key", "password", "authorization"):
        assert forbidden not in text.lower()


def test_promtool_validates_rules_when_available(rendered) -> None:
    promtool = shutil.which("promtool")
    if promtool is None:
        pytest.skip("promtool is not installed; full PromQL rule validation was not performed")
    paths = [str(path) for path in sorted((rendered.output_dir / "prometheus/rules").glob("*.yml"))]
    result = subprocess.run(
        [promtool, "check", "rules", *paths],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_every_file_has_a_group_and_nonempty_group_name(stack: ObservabilityStack) -> None:
    for path, document in build_rule_files(stack).items():
        assert path.startswith("prometheus/rules/")
        assert document["groups"][0]["name"]
        assert document["groups"][0]["rules"]


def test_runbook_anchors_exist_in_docs(stack: ObservabilityStack) -> None:
    docs = (ROOT / "docs/alerts.md").read_text(encoding="utf-8")
    anchors = {rule["annotations"]["runbook_url"].rsplit("#", 1)[1] for rule in all_rules(stack)}
    for anchor in anchors:
        assert f'<a id="{anchor}"></a>' in docs, f"missing runbook anchor: {anchor}"
