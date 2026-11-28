"""Prometheus alert rule generation with configuration-templated thresholds."""

from __future__ import annotations

from typing import Any

from .models import ObservabilityStack
from .utils import format_number

RUNBOOK_BASE = "https://github.com/oasabdul/GPU-Inference-Observability/blob/main/docs/alerts.md"


def _runbook(anchor: str) -> str:
    return f"{RUNBOOK_BASE}#{anchor}"


def _rule(
    name: str,
    expr: str,
    *,
    for_: str,
    severity: str,
    component: str,
    summary: str,
    description: str,
    anchor: str,
) -> dict[str, Any]:
    return {
        "alert": name,
        "expr": expr,
        "for": for_,
        "labels": {
            "severity": severity,
            "component": component,
        },
        "annotations": {
            "summary": summary,
            "description": description,
            "runbook_url": _runbook(anchor),
        },
    }


def build_rule_files(config: ObservabilityStack) -> dict[str, dict[str, Any]]:
    """Return rule-file relative path -> YAML document."""

    thresholds = config.spec.alerts
    temperature = format_number(thresholds.gpu_temperature_c)
    memory_free = format_number(thresholds.gpu_memory_free_ratio)
    memory_used = format_number(thresholds.gpu_memory_used_ratio)
    power_ratio = format_number(thresholds.gpu_power_ratio)
    failure_ratio = format_number(thresholds.request_failure_ratio)
    p95 = format_number(thresholds.p95_latency_seconds)
    disk_free = format_number(thresholds.disk_free_ratio)
    queue_depth = format_number(thresholds.queue_depth)

    gpu_rules = [
        _rule(
            "GpuExporterDown",
            'up{job="dcgm-exporter"} == 0',
            for_="5m",
            severity="critical",
            component="gpu",
            summary="DCGM exporter is down on {{ $labels.instance }}",
            description=(
                "Prometheus cannot scrape the DCGM exporter. GPU dashboards, GPU "
                "capacity, and GPU alerts are blind until the exporter recovers."
            ),
            anchor="gpu-exporter-down",
        ),
        _rule(
            "GpuTemperatureHigh",
            f"max by (node_id, gpu, instance) (DCGM_FI_DEV_GPU_TEMP) > {temperature}",
            for_="5m",
            severity="warning",
            component="gpu",
            summary="GPU temperature is above the configured threshold on {{ $labels.node_id }}",
            description=(
                "GPU {{ $labels.gpu }} on {{ $labels.instance }} has been above "
                f"{temperature} C for 5 minutes (current value {{{{ $value }}}} C). "
                "Check cooling, fan curves, and workload placement."
            ),
            anchor="gpu-temperature-high",
        ),
        _rule(
            "GpuMemoryExhausted",
            (
                "(\n"
                "  max by (node_id, gpu, instance) (DCGM_FI_DEV_FB_FREE)\n"
                "  /\n"
                "  clamp_min("
                "max by (node_id, gpu, instance) "
                "(DCGM_FI_DEV_FB_FREE + DCGM_FI_DEV_FB_USED), 1)\n"
                f") < {memory_free}"
            ),
            for_="10m",
            severity="warning",
            component="gpu",
            summary="GPU framebuffer free memory is below the configured ratio",
            description=(
                "GPU {{ $labels.gpu }} on {{ $labels.node_id }} has less than "
                f"{memory_free} of framebuffer memory free for 10 minutes. "
                "Requests may be preempted or rejected."
            ),
            anchor="gpu-memory-exhausted",
        ),
        _rule(
            "GpuMemoryPressureHigh",
            (
                "(\n"
                "  max by (node_id, gpu, instance) (DCGM_FI_DEV_FB_USED)\n"
                "  /\n"
                "  clamp_min("
                "max by (node_id, gpu, instance) "
                "(DCGM_FI_DEV_FB_USED + DCGM_FI_DEV_FB_FREE), 1)\n"
                f") > {memory_used}"
            ),
            for_="10m",
            severity="warning",
            component="gpu",
            summary="GPU framebuffer memory pressure is above the configured ratio",
            description=(
                "GPU {{ $labels.gpu }} on {{ $labels.node_id }} has used more than "
                f"{memory_used} of framebuffer memory for 10 minutes. Free capacity "
                "is low enough that new requests may be rejected or existing work "
                "may be preempted. Reduce concurrency or KV cache usage, or move "
                "workloads to another GPU."
            ),
            anchor="gpu-memory-pressure-high",
        ),
        _rule(
            "GpuXidErrors",
            "max by (node_id, gpu, instance) (DCGM_FI_DEV_XID_ERRORS) > 0",
            for_="1m",
            severity="warning",
            component="gpu",
            summary="GPU XID error code observed on {{ $labels.node_id }}",
            description=(
                "DCGM reports XID code {{ $value }} for GPU {{ $labels.gpu }} on "
                "{{ $labels.instance }}. Some XIDs are benign; correlate with "
                "kernel and DCGM logs before draining the node."
            ),
            anchor="gpu-xid-errors",
        ),
        _rule(
            "GpuPowerAbnormal",
            (
                "(\n"
                "  max by (node_id, gpu, instance) (DCGM_FI_DEV_POWER_USAGE)\n"
                "  /\n"
                "  clamp_min("
                "max by (node_id, gpu, instance) (DCGM_FI_DEV_POWER_MGMT_LIMIT), 1)\n"
                f") > {power_ratio}"
            ),
            for_="10m",
            severity="warning",
            component="gpu",
            summary="GPU power draw exceeds the configured ratio of its limit",
            description=(
                "GPU {{ $labels.gpu }} on {{ $labels.node_id }} has drawn more than "
                f"{power_ratio} times its configured power management limit for 10 "
                "minutes. Check the power limit, cooling, and PSU headroom. This "
                "rule requires DCGM_FI_DEV_POWER_MGMT_LIMIT to be exported."
            ),
            anchor="gpu-power-abnormal",
        ),
    ]

    host_rules = [
        _rule(
            "NodeExporterDown",
            'up{job="node-exporter"} == 0',
            for_="5m",
            severity="critical",
            component="host",
            summary="Node exporter is down on {{ $labels.instance }}",
            description=(
                "Host CPU, memory, disk, and network metrics are missing. "
                "The host may be unavailable or the node exporter may be blocked."
            ),
            anchor="node-exporter-down",
        ),
        _rule(
            "DiskSpaceLow",
            (
                "(\n"
                '  node_filesystem_avail_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs",'
                'mountpoint!~"/boot.*"}\n'
                "  /\n"
                '  node_filesystem_size_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs",'
                'mountpoint!~"/boot.*"}\n'
                f") < {disk_free}\n"
                "and\n"
                'node_filesystem_size_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs",'
                'mountpoint!~"/boot.*"} > 0'
            ),
            for_="15m",
            severity="warning",
            component="host",
            summary="Filesystem free space is below the configured ratio",
            description=(
                "Filesystem {{ $labels.mountpoint }} on {{ $labels.instance }} has "
                f"less than {disk_free} of its capacity free for 15 minutes. "
                "Model caches and logs may fail to write."
            ),
            anchor="disk-space-low",
        ),
    ]

    inference_rules = [
        _rule(
            "InferenceRuntimeDown",
            'up{job=~"inference-.+"} == 0',
            for_="3m",
            severity="critical",
            component="inference",
            summary="Inference runtime is unavailable on {{ $labels.instance }}",
            description=(
                "Prometheus cannot scrape an inference runtime. Clients will fail "
                "unless another replica serves them."
            ),
            anchor="inference-runtime-down",
        ),
        _rule(
            "InferenceP95LatencyHigh",
            (
                "(\n"
                "  histogram_quantile(0.95, sum by (le, instance) "
                "(rate(vllm:e2e_request_latency_seconds_bucket[5m])))"
                f" > {p95}\n"
                ")\n"
                "or\n"
                "(\n"
                "  histogram_quantile(0.95, sum by (le, instance) "
                "(rate(sglang:e2e_request_latency_seconds_bucket[5m])))"
                f" > {p95}\n"
                ")"
            ),
            for_="10m",
            severity="warning",
            component="inference",
            summary="Inference p95 end-to-end latency is above the configured threshold",
            description=(
                "p95 end-to-end request latency has exceeded "
                f"{p95} seconds for 10 minutes on {{ $labels.instance }}. "
                "Triton does not expose an end-to-end latency histogram in the "
                "metrics used by this package, so this rule covers vLLM and SGLang."
            ),
            anchor="inference-p95-latency-high",
        ),
        _rule(
            "InferenceQueueDepthHigh",
            (
                "max by (instance) (vllm:num_requests_waiting) > " + queue_depth + "\n"
                "or\n"
                "max by (instance) (sglang:num_queue_reqs) > " + queue_depth
            ),
            for_="10m",
            severity="warning",
            component="inference",
            summary="Inference queue depth is above the configured threshold",
            description=(
                "The waiting queue on {{ $labels.instance }} has exceeded "
                f"{queue_depth} requests for 10 minutes. Add capacity or investigate "
                "a slow model or GPU bottleneck."
            ),
            anchor="inference-queue-depth-high",
        ),
        _rule(
            "TritonRequestFailureRatioHigh",
            (
                "(\n"
                "  sum by (instance) (rate(nv_inference_request_failure[5m]))\n"
                "  /\n"
                "  clamp_min(\n"
                "    sum by (instance) (rate(nv_inference_request_success[5m]))\n"
                "    +\n"
                "    sum by (instance) (rate(nv_inference_request_failure[5m])),\n"
                "    1e-9\n"
                "  )\n"
                f") > {failure_ratio}"
            ),
            for_="5m",
            severity="warning",
            component="inference",
            summary="Triton request failure ratio is above the configured threshold",
            description=(
                "More than " + failure_ratio + " of Triton requests have failed for "
                "5 minutes on {{ $labels.instance }}. Inspect model backend logs and "
                "the failure reason labels."
            ),
            anchor="triton-request-failure-ratio-high",
        ),
    ]

    gateway_rules = [
        _rule(
            "GatewayExporterDown",
            'up{job=~"gateway-.+"} == 0',
            for_="3m",
            severity="critical",
            component="gateway",
            summary="Private inference gateway metrics are unavailable",
            description=(
                "Prometheus cannot scrape the gateway. Routing, authentication, and "
                "upstream failures are invisible until metrics return."
            ),
            anchor="gateway-exporter-down",
        ),
        _rule(
            "GatewayRequestFailureRatioHigh",
            (
                "(\n"
                "  sum by (instance) (rate(pai_gateway_upstream_errors_total[5m]))\n"
                "  /\n"
                "  clamp_min(sum by (instance) "
                "(rate(pai_gateway_requests_total[5m])), 1e-9)\n"
                f") > {failure_ratio}"
            ),
            for_="5m",
            severity="warning",
            component="gateway",
            summary="Gateway upstream error ratio is above the configured threshold",
            description=(
                "More than " + failure_ratio + " of gateway requests have resulted "
                "in upstream errors for 5 minutes on {{ $labels.instance }}. Check "
                "runtime health and gateway retry settings."
            ),
            anchor="gateway-request-failure-ratio-high",
        ),
        _rule(
            "GatewayP95LatencyHigh",
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                "(rate(pai_gateway_request_duration_seconds_bucket[5m])))"
                f" > {p95}"
            ),
            for_="10m",
            severity="warning",
            component="gateway",
            summary="Gateway p95 latency is above the configured threshold",
            description=(
                "Gateway p95 request latency has exceeded "
                f"{p95} seconds for 10 minutes. This panel assumes the gateway "
                "exposes a Prometheus histogram with a _bucket series."
            ),
            anchor="gateway-p95-latency-high",
        ),
        _rule(
            "GatewayUpstreamDown",
            "pai_gateway_upstream_up == 0",
            for_="5m",
            severity="critical",
            component="gateway",
            summary="Gateway upstream reports unhealthy",
            description=(
                "The gateway marks an upstream as down (pai_gateway_upstream_up=0) "
                "on {{ $labels.instance }}. Traffic to that upstream will fail or be "
                "retried."
            ),
            anchor="gateway-upstream-down",
        ),
    ]

    platform_rules = [
        _rule(
            "PrometheusConfigReloadFailed",
            "prometheus_config_last_reload_successful == 0",
            for_="10m",
            severity="warning",
            component="platform",
            summary="Prometheus rejected its last configuration reload",
            description=(
                "The running configuration may be stale. Run "
                "`promtool check config /etc/prometheus/prometheus.yml` and inspect "
                "Prometheus logs."
            ),
            anchor="prometheus-config-reload-failed",
        ),
        _rule(
            "PrometheusRuleEvaluationFailures",
            "increase(prometheus_rule_evaluation_failures_total[10m]) > 0",
            for_="5m",
            severity="warning",
            component="platform",
            summary="Prometheus rule evaluation is failing",
            description=(
                "One or more rule groups failed to evaluate in the last 10 minutes. "
                "Check the rule file syntax and Prometheus logs."
            ),
            anchor="prometheus-rule-evaluation-failures",
        ),
    ]

    if config.spec.otel.enabled:
        platform_rules.append(
            _rule(
                "OtelCollectorDown",
                'up{job="otel-collector"} == 0',
                for_="5m",
                severity="warning",
                component="platform",
                summary="OpenTelemetry Collector is unavailable",
                description=(
                    "OTLP metrics ingestion is unavailable. Prometheus scrapes of "
                    "runtime and DCGM endpoints are unaffected."
                ),
                anchor="otel-collector-down",
            )
        )

    return {
        "prometheus/rules/gpu.yml": {"groups": [{"name": "gpu", "rules": gpu_rules}]},
        "prometheus/rules/host.yml": {"groups": [{"name": "host", "rules": host_rules}]},
        "prometheus/rules/inference.yml": {
            "groups": [{"name": "inference", "rules": inference_rules}]
        },
        "prometheus/rules/gateway.yml": {"groups": [{"name": "gateway", "rules": gateway_rules}]},
        "prometheus/rules/platform.yml": {
            "groups": [{"name": "platform", "rules": platform_rules}]
        },
    }
