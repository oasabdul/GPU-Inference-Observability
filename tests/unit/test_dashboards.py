from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from gpu_inference_observability.dashboards import dashboard_expressions
from gpu_inference_observability.promql import validate_expressions

REQUIRED_METRICS = {
    "DCGM_FI_DEV_GPU_UTIL",
    "DCGM_FI_DEV_FB_FREE",
    "DCGM_FI_DEV_FB_USED",
    "DCGM_FI_DEV_GPU_TEMP",
    "DCGM_FI_DEV_MEMORY_TEMP",
    "DCGM_FI_DEV_POWER_USAGE",
    "DCGM_FI_DEV_POWER_MGMT_LIMIT",
    "DCGM_FI_DEV_SM_CLOCK",
    "DCGM_FI_DEV_MEM_CLOCK",
    "DCGM_FI_DEV_FAN_SPEED",
    "DCGM_FI_DEV_XID_ERRORS",
    "DCGM_FI_DEV_PCIE_REPLAY_COUNTER",
    "DCGM_FI_DEV_NVLINK_BANDWIDTH_TOTAL",
    "node_cpu_seconds_total",
    "node_memory_MemAvailable_bytes",
    "node_memory_MemTotal_bytes",
    "node_filesystem_avail_bytes",
    "node_filesystem_size_bytes",
    "node_disk_read_bytes_total",
    "node_disk_written_bytes_total",
    "node_network_receive_bytes_total",
    "node_network_transmit_bytes_total",
    "node_network_receive_errs_total",
    "node_network_transmit_errs_total",
    "node_boot_time_seconds",
    "vllm:num_requests_running",
    "vllm:num_requests_waiting",
    "vllm:gpu_cache_usage_perc",
    "vllm:kv_cache_usage_perc",
    "vllm:prompt_tokens_total",
    "vllm:generation_tokens_total",
    "vllm:request_success_total",
    "vllm:e2e_request_latency_seconds_bucket",
    "vllm:time_to_first_token_seconds_bucket",
    "vllm:inter_token_latency_seconds_bucket",
    "sglang:num_running_reqs",
    "sglang:num_queue_reqs",
    "sglang:token_usage",
    "sglang:prompt_tokens_total",
    "sglang:generation_tokens_total",
    "sglang:e2e_request_latency_seconds_bucket",
    "sglang:time_to_first_token_seconds_bucket",
    "sglang:inter_token_latency_seconds_bucket",
    "nv_inference_request_success",
    "nv_inference_request_failure",
    "nv_inference_queue_duration_us",
    "nv_inference_compute_infer_duration_us",
    "nv_inference_count",
    "nv_inference_exec_count",
    "pai_gateway_requests_total",
    "pai_gateway_request_duration_seconds_bucket",
    "pai_gateway_request_duration_seconds_sum",
    "pai_gateway_request_duration_seconds_count",
    "pai_gateway_active_requests",
    "pai_gateway_streaming_requests",
    "pai_gateway_upstream_errors_total",
    "pai_gateway_upstream_up",
    "ALERTS",
}


@pytest.fixture(scope="module")
def schema() -> dict:
    path = Path(__file__).parents[2] / "schemas/dashboard.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def dashboards(rendered) -> dict[str, dict]:
    directory = rendered.output_dir / "grafana/dashboards"
    return {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
    }


def test_six_dashboards_are_present(dashboards) -> None:
    assert set(dashboards) == {
        "gpu-hardware",
        "server-health",
        "inference-performance",
        "model-metrics",
        "gateway-performance",
        "infrastructure-overview",
    }
    for uid, dashboard in dashboards.items():
        assert dashboard["uid"] == uid
        assert isinstance(dashboard["title"], str) and dashboard["title"]


def test_dashboards_match_json_schema(schema, dashboards) -> None:
    validator = Draft202012Validator(schema)
    for uid, dashboard in dashboards.items():
        errors = sorted(validator.iter_errors(dashboard), key=lambda error: list(error.path))
        assert not errors, f"{uid}: {[error.message for error in errors]}"


def test_required_template_variables(dashboards) -> None:
    for uid, dashboard in dashboards.items():
        variables = {item["name"] for item in dashboard["templating"]["list"]}
        assert {"node", "gpu", "model", "instance"} <= variables, uid
        for item in dashboard["templating"]["list"]:
            if item["type"] == "query":
                assert item["includeAll"] is True
                assert item["allValue"] == ".*"


def test_panels_have_targets_and_grid_positions(dashboards) -> None:
    for uid, dashboard in dashboards.items():
        ids = [panel["id"] for panel in dashboard["panels"]]
        assert len(ids) == len(set(ids)), uid
        for panel in dashboard["panels"]:
            assert panel["targets"], f"{uid}/{panel['title']}"
            grid = panel["gridPos"]
            assert 0 <= grid["x"] <= 23
            assert grid["x"] + grid["w"] <= 24, f"{uid}/{panel['title']}"
            assert grid["y"] >= 0
            assert grid["h"] >= 1
            for target in panel["targets"]:
                assert target["expr"].strip()
                assert target["datasource"] == {"type": "prometheus", "uid": "prometheus"}


def test_all_promql_expressions_pass_structural_checks(dashboards) -> None:
    validate_expressions(dashboard_expressions(dashboards))


def test_required_real_metrics_are_referenced(dashboards) -> None:
    text = "\n".join(dashboard_expressions(dashboards))
    missing = sorted(metric for metric in REQUIRED_METRICS if metric not in text)
    assert not missing, f"dashboards do not reference: {missing}"


def test_dashboard_titles(dashboards) -> None:
    titles = {dashboard["title"] for dashboard in dashboards.values()}
    assert titles == {
        "GPU hardware",
        "Server health",
        "Inference performance",
        "Model-level metrics",
        "Gateway performance",
        "Infrastructure overview",
    }


def test_no_prompt_or_request_identifiers_in_panels(dashboards) -> None:
    text = json.dumps(dashboards)
    for forbidden in ("prompt_text", "completion_text", "request_id", "api_key", "authorization"):
        assert forbidden not in text


def test_gpu_dashboard_covers_hardware_panels(dashboards) -> None:
    titles = {panel["title"] for panel in dashboards["gpu-hardware"]["panels"]}
    assert {
        "GPU utilization",
        "GPU memory used",
        "GPU memory pressure",
        "GPU temperature",
        "Power draw and configured limit",
        "SM and memory clocks",
        "Fan speed",
        "XID error code",
        "PCIe replay rate",
        "NVLink aggregate bandwidth",
    } <= titles


def test_gpu_memory_pressure_panel_uses_framebuffer_ratio(dashboards) -> None:
    panels = {panel["title"]: panel for panel in dashboards["gpu-hardware"]["panels"]}
    panel = panels["GPU memory pressure"]
    defaults = panel["fieldConfig"]["defaults"]
    assert defaults["unit"] == "percent"
    assert panel["type"] == "stat"
    assert panel["targets"][0]["datasource"] == {"type": "prometheus", "uid": "prometheus"}
    expr = panel["targets"][0]["expr"]
    assert "100 *" in expr
    assert "DCGM_FI_DEV_FB_USED" in expr
    assert "DCGM_FI_DEV_FB_FREE" in expr
    assert "/ clamp_min(" in expr
    steps = defaults["thresholds"]["steps"]
    assert steps[-1]["color"] == "red"
    assert steps[-1]["value"] == 90


def test_clock_panel_uses_megahertz_unit(dashboards) -> None:
    panels = {panel["title"]: panel for panel in dashboards["gpu-hardware"]["panels"]}
    panel = panels["SM and memory clocks"]
    assert panel["fieldConfig"]["defaults"]["unit"] == "mhz"
    assert "MHz" in panel["description"]
    expressions = [target["expr"] for target in panel["targets"]]
    assert any("DCGM_FI_DEV_SM_CLOCK" in expr for expr in expressions)
    assert any("DCGM_FI_DEV_MEM_CLOCK" in expr for expr in expressions)


def test_server_dashboard_covers_health_panels(dashboards) -> None:
    titles = {panel["title"] for panel in dashboards["server-health"]["panels"]}
    assert {
        "CPU utilization",
        "Memory used",
        "Filesystem free",
        "Disk read throughput",
        "Network receive",
        "Network errors",
        "Uptime",
    } <= titles


def test_inference_dashboard_covers_latency_panels(dashboards) -> None:
    titles = {panel["title"] for panel in dashboards["inference-performance"]["panels"]}
    assert {
        "Running requests",
        "Queued requests",
        "End-to-end p95 latency",
        "Time to first token p95",
        "Inter-token latency p95",
        "KV cache usage",
        "Triton average queue and compute time",
    } <= titles


def test_model_dashboard_has_triton_variable(dashboards) -> None:
    names = {item["name"] for item in dashboards["model-metrics"]["templating"]["list"]}
    assert "triton_model" in names
    exprs = "\n".join(dashboard_expressions({"model-metrics": dashboards["model-metrics"]}))
    assert 'model=~"$triton_model"' in exprs


def test_infrastructure_dashboard_has_alert_and_target_tables(dashboards) -> None:
    titles = {panel["title"] for panel in dashboards["infrastructure-overview"]["panels"]}
    assert {"Target status", "Active alerts", "Firing alerts", "GPUs monitored"} <= titles


def test_gateway_dashboard_covers_upstream_health(dashboards) -> None:
    titles = {panel["title"] for panel in dashboards["gateway-performance"]["panels"]}
    assert {
        "Request rate",
        "Upstream failure ratio",
        "Request latency p95",
        "Active requests",
        "Streaming requests",
        "Upstream health",
    } <= titles
