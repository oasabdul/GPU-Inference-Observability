"""Six provisionable Grafana dashboards built from real upstream metrics."""

from __future__ import annotations

import string
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from .models import DASHBOARD_IDS, ObservabilityStack

PROMETHEUS_DATASOURCE = {"type": "prometheus", "uid": "prometheus"}

Target = tuple[str, str]


def _target(expr: str, legend: str, ref: str, *, table: bool = False) -> dict[str, Any]:
    target: dict[str, Any] = {
        "refId": ref,
        "expr": expr,
        "legendFormat": legend,
        "datasource": PROMETHEUS_DATASOURCE,
        "editorMode": "code",
        "range": not table,
        "instant": table,
    }
    if table:
        target["format"] = "table"
    return target


def _query_variable(name: str, label: str, query: str) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "type": "query",
        "datasource": PROMETHEUS_DATASOURCE,
        "definition": query,
        "query": {"query": query, "refId": "StandardVariableQuery"},
        "refresh": 2,
        "sort": 1,
        "multi": True,
        "includeAll": True,
        "allValue": ".*",
        "current": {"selected": True, "text": "All", "value": "$__all"},
        "hide": 0,
    }


def _variables(
    instance_query: str,
    extra: Sequence[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    variables = [
        {
            "name": "datasource",
            "label": "Data source",
            "type": "datasource",
            "query": "prometheus",
            "current": {"selected": True, "text": "Prometheus", "value": "prometheus"},
            "hide": 0,
            "refresh": 1,
        },
        _query_variable(
            "node",
            "Node",
            'label_values(up{job=~"dcgm-exporter|node-exporter"}, node_id)',
        ),
        _query_variable(
            "gpu",
            "GPU",
            'label_values(DCGM_FI_DEV_GPU_UTIL{node_id=~"$node"}, gpu)',
        ),
        _query_variable(
            "model",
            "Model",
            "label_values(vllm:num_requests_running, model_name)",
        ),
        _query_variable("instance", "Instance", instance_query),
        {
            "name": "interval",
            "label": "Interval",
            "type": "interval",
            "query": "15s,30s,1m,5m,15m",
            "auto": True,
            "current": {"selected": True, "text": "auto", "value": "$__auto"},
            "hide": 2,
        },
    ]
    variables.extend(extra)
    return variables


def _thresholds(*steps: tuple[str, float | None]) -> dict[str, Any] | None:
    if not steps:
        return None
    return {
        "mode": "absolute",
        "steps": [{"color": color, "value": value} for color, value in steps],
    }


class DashboardBuilder:
    def __init__(
        self,
        uid: str,
        title: str,
        description: str,
        tags: list[str],
        *,
        instance_query: str,
        extra_variables: Sequence[dict[str, Any]] = (),
    ) -> None:
        self.uid = uid
        self.title = title
        self.description = description
        self.tags = tags
        self.panels: list[dict[str, Any]] = []
        self.variables = _variables(instance_query, extra_variables)
        self._panel_id = 0
        self._x = 0
        self._y = 0
        self._row_height = 0

    def _allocate(self, width: int, height: int) -> dict[str, int]:
        if self._x + width > 24:
            self._x = 0
            self._y += self._row_height
            self._row_height = 0
        position = {"x": self._x, "y": self._y, "w": width, "h": height}
        self._x += width
        self._row_height = max(self._row_height, height)
        if self._x >= 24:
            self._x = 0
            self._y += self._row_height
            self._row_height = 0
        return position

    def _panel_base(
        self,
        panel_type: str,
        title: str,
        description: str | None,
        width: int,
        height: int,
    ) -> dict[str, Any]:
        self._panel_id += 1
        panel: dict[str, Any] = {
            "id": self._panel_id,
            "type": panel_type,
            "title": title,
            "datasource": PROMETHEUS_DATASOURCE,
            "gridPos": self._allocate(width, height),
            "targets": [],
            "fieldConfig": {"defaults": {}, "overrides": []},
        }
        if description:
            panel["description"] = description
        return panel

    def add_timeseries(
        self,
        title: str,
        targets: Iterable[Target],
        *,
        unit: str | None = None,
        description: str | None = None,
        thresholds: dict[str, Any] | None = None,
        width: int = 12,
        height: int = 8,
    ) -> None:
        panel = self._panel_base("timeseries", title, description, width, height)
        panel["targets"] = [
            _target(expr, legend, string.ascii_uppercase[index])
            for index, (expr, legend) in enumerate(targets)
        ]
        defaults: dict[str, Any] = {
            "custom": {
                "drawStyle": "line",
                "lineInterpolation": "linear",
                "lineWidth": 2,
                "fillOpacity": 10,
                "gradientMode": "none",
                "spanNulls": False,
                "showPoints": "never",
                "axisPlacement": "auto",
                "scaleDistribution": {"type": "linear"},
            }
        }
        if unit:
            defaults["unit"] = unit
        if unit == "percent":
            defaults["min"] = 0
            defaults["max"] = 100
        if unit == "percentunit":
            defaults["min"] = 0
            defaults["max"] = 1
        if thresholds:
            defaults["thresholds"] = thresholds
        panel["fieldConfig"]["defaults"] = defaults
        panel["options"] = {
            "legend": {
                "displayMode": "table",
                "placement": "bottom",
                "calcs": ["mean", "max", "lastNotNull"],
                "showLegend": True,
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        }
        self.panels.append(panel)

    def add_stat(
        self,
        title: str,
        expr: str,
        *,
        unit: str | None = None,
        description: str | None = None,
        thresholds: dict[str, Any] | None = None,
        legend: str = "",
        text_mode: str = "value",
        width: int = 6,
        height: int = 5,
    ) -> None:
        panel = self._panel_base("stat", title, description, width, height)
        panel["targets"] = [_target(expr, legend, "A")]
        defaults: dict[str, Any] = {
            "color": {"mode": "thresholds"},
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False,
            },
        }
        if unit:
            defaults["unit"] = unit
        if thresholds:
            defaults["thresholds"] = thresholds
        panel["fieldConfig"]["defaults"] = defaults
        panel["options"] = {
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False,
            },
            "orientation": "auto",
            "textMode": text_mode,
            "colorMode": "value",
            "graphMode": "area",
            "justifyMode": "auto",
            "wideLayout": True,
        }
        self.panels.append(panel)

    def add_table(
        self,
        title: str,
        targets: Iterable[Target],
        *,
        description: str | None = None,
        width: int = 24,
        height: int = 8,
    ) -> None:
        panel = self._panel_base("table", title, description, width, height)
        panel["targets"] = [
            _target(expr, legend, string.ascii_uppercase[index], table=True)
            for index, (expr, legend) in enumerate(targets)
        ]
        panel["fieldConfig"]["defaults"] = {
            "custom": {
                "align": "auto",
                "inspect": False,
                "filterable": True,
            }
        }
        panel["options"] = {
            "showHeader": True,
            "cellHeight": "sm",
            "footer": {"show": False, "reducer": ["sum"], "fields": ""},
            "sortBy": [{"displayName": "Value", "desc": True}],
        }
        self.panels.append(panel)

    def build(self) -> dict[str, Any]:
        return {
            "annotations": {
                "list": [
                    {
                        "builtIn": 1,
                        "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                        "enable": True,
                        "hide": True,
                        "iconColor": "rgba(0, 211, 255, 1)",
                        "name": "Annotations & Alerts",
                        "type": "dashboard",
                    }
                ]
            },
            "description": self.description,
            "editable": False,
            "fiscalYearStartMonth": 0,
            "graphTooltip": 1,
            "id": None,
            "links": [],
            "panels": self.panels,
            "refresh": "30s",
            "schemaVersion": 39,
            "tags": self.tags,
            "templating": {"list": self.variables},
            "time": {"from": "now-6h", "to": "now"},
            "timepicker": {},
            "timezone": "browser",
            "title": self.title,
            "uid": self.uid,
            "version": 1,
            "weekStart": "",
        }


def _gpu_hardware(config: ObservabilityStack) -> dict[str, Any]:
    temp = config.spec.alerts.gpu_temperature_c
    memory_used = config.spec.alerts.gpu_memory_used_ratio
    builder = DashboardBuilder(
        "gpu-hardware",
        "GPU hardware",
        "NVIDIA GPU telemetry from DCGM Exporter 4.8.x with node_id labels added by Prometheus file_sd.",
        ["gpu", "nvidia", "dcgm"],
        instance_query="label_values(DCGM_FI_DEV_GPU_UTIL, instance)",
    )
    filters = 'node_id=~"$node",gpu=~"$gpu",instance=~"$instance"'
    memory_pressure = (
        "100 * max by (node_id, gpu) (DCGM_FI_DEV_FB_USED{" + filters + "})"
        " / clamp_min(max by (node_id, gpu) (DCGM_FI_DEV_FB_USED{"
        + filters
        + "} + DCGM_FI_DEV_FB_FREE{"
        + filters
        + "}), 1)"
    )

    builder.add_timeseries(
        "GPU utilization",
        [
            (
                f"avg by (node_id, gpu) (DCGM_FI_DEV_GPU_UTIL{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="percent",
        description="DCGM_FI_DEV_GPU_UTIL, sampled by DCGM Exporter.",
    )
    builder.add_timeseries(
        "Memory copy utilization",
        [
            (
                f"avg by (node_id, gpu) (DCGM_FI_DEV_MEM_COPY_UTIL{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="percent",
        description="DCGM_FI_DEV_MEM_COPY_UTIL (memory controller utilization).",
    )
    builder.add_timeseries(
        "GPU memory used",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_FB_USED{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="mbytes",
        description="DCGM_FI_DEV_FB_USED. MiB as exported; total is used + free.",
    )
    builder.add_timeseries(
        "GPU memory free",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_FB_FREE{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="mbytes",
        description="DCGM_FI_DEV_FB_FREE. The selected collector does not rely on DCGM_FI_DEV_FB_TOTAL.",
    )
    builder.add_timeseries(
        "GPU memory used ratio",
        [(memory_pressure, "{{node_id}} / GPU {{gpu}}")],
        unit="percent",
        description="Computed from DCGM_FI_DEV_FB_USED and DCGM_FI_DEV_FB_FREE.",
    )
    builder.add_stat(
        "GPU memory pressure",
        memory_pressure,
        unit="percent",
        legend="{{node_id}} / GPU {{gpu}}",
        text_mode="value_and_name",
        thresholds=_thresholds(
            ("green", None),
            ("yellow", memory_used * 100 - 10),
            ("red", memory_used * 100),
        ),
        width=12,
        height=5,
        description=(
            "Current framebuffer used ratio per GPU. Yellow and red thresholds "
            "track spec.alerts.gpu_memory_used_ratio."
        ),
    )
    builder.add_timeseries(
        "GPU temperature",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_GPU_TEMP{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="celsius",
        description="DCGM_FI_DEV_GPU_TEMP. Thresholds follow spec.alerts.gpu_temperature_c.",
        thresholds=_thresholds(("green", None), ("yellow", temp - 10), ("red", temp)),
    )
    builder.add_timeseries(
        "Memory temperature",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_MEMORY_TEMP{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="celsius",
        description="DCGM_FI_DEV_MEMORY_TEMP. May be unavailable on some products.",
    )
    builder.add_timeseries(
        "Power draw and configured limit",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_POWER_USAGE{{{filters}}})",
                "{{node_id}} / GPU {{gpu}} draw",
            ),
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_POWER_MGMT_LIMIT{{{filters}}})",
                "{{node_id}} / GPU {{gpu}} limit",
            ),
        ],
        unit="watt",
        description=(
            "DCGM_FI_DEV_POWER_USAGE and DCGM_FI_DEV_POWER_MGMT_LIMIT. The limit series "
            "is absent when the driver or collector does not expose it."
        ),
    )
    builder.add_timeseries(
        "SM and memory clocks",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_SM_CLOCK{{{filters}}})",
                "{{node_id}} SM {{gpu}}",
            ),
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_MEM_CLOCK{{{filters}}})",
                "{{node_id}} MEM {{gpu}}",
            ),
        ],
        unit="mhz",
        description=(
            "DCGM_FI_DEV_SM_CLOCK and DCGM_FI_DEV_MEM_CLOCK are exported in MHz; "
            "the panel uses Grafana's MHz unit without conversion."
        ),
    )
    builder.add_timeseries(
        "Fan speed",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_FAN_SPEED{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="percent",
        description="DCGM_FI_DEV_FAN_SPEED where the GPU has a controllable fan.",
    )
    builder.add_stat(
        "XID error code",
        f"max by (node_id, gpu) (DCGM_FI_DEV_XID_ERRORS{{{filters}}})",
        legend="{{node_id}} / GPU {{gpu}}",
        text_mode="value_and_name",
        thresholds=_thresholds(("green", None), ("red", 1)),
        description="DCGM_FI_DEV_XID_ERRORS reports the last XID code, not a counter.",
        width=12,
        height=5,
    )
    builder.add_stat(
        "GPUs monitored",
        f"count(count by (node_id, gpu) (DCGM_FI_DEV_GPU_UTIL{{{filters}}}))",
        width=12,
        height=5,
        description="Number of distinct node/GPU pairs in the selected filters.",
    )
    builder.add_timeseries(
        "PCIe replay rate",
        [
            (
                f"sum by (node_id, gpu) (rate(DCGM_FI_DEV_PCIE_REPLAY_COUNTER{{{filters}}}[5m]))",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="ops",
        description="Rate of DCGM_FI_DEV_PCIE_REPLAY_COUNTER (replays per second).",
    )
    builder.add_timeseries(
        "NVLink aggregate bandwidth",
        [
            (
                f"max by (node_id, gpu) (DCGM_FI_DEV_NVLINK_BANDWIDTH_TOTAL{{{filters}}})",
                "{{node_id}} / GPU {{gpu}}",
            )
        ],
        unit="MBs",
        description="DCGM_FI_DEV_NVLINK_BANDWIDTH_TOTAL in MB/s; absent on GPUs without NVLink.",
    )
    return builder.build()


def _server_health(config: ObservabilityStack) -> dict[str, Any]:
    builder = DashboardBuilder(
        "server-health",
        "Server health",
        "Host CPU, memory, filesystem, disk, network and uptime metrics from node-exporter.",
        ["host", "node-exporter", "linux"],
        instance_query='label_values(up{job="node-exporter"}, instance)',
    )
    filters = 'instance=~"$instance",node_id=~"$node"'
    fs_filter = (
        'instance=~"$instance",node_id=~"$node",'
        'fstype!~"tmpfs|overlay|squashfs|ramfs",mountpoint!~"/boot.*"'
    )

    builder.add_timeseries(
        "CPU utilization",
        [
            (
                "100 - (avg by (instance, node_id) "
                f'(rate(node_cpu_seconds_total{{mode="idle",{filters}}}[5m])) * 100)',
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="percent",
        description="Derived from node_cpu_seconds_total with mode=idle.",
    )
    builder.add_timeseries(
        "Load average (1m)",
        [(f"max by (instance, node_id) (node_load1{{{filters}}})", "{{node_id}} / {{instance}}")],
        description="node_load1.",
    )
    builder.add_timeseries(
        "Memory used",
        [
            (
                "100 * (1 - (node_memory_MemAvailable_bytes{"
                + filters
                + "} / node_memory_MemTotal_bytes{"
                + filters
                + "}))",
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="percent",
        description="Derived from node_memory_MemAvailable_bytes and node_memory_MemTotal_bytes.",
    )
    builder.add_timeseries(
        "Memory available",
        [
            (
                f"max by (instance, node_id) (node_memory_MemAvailable_bytes{{{filters}}})",
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="bytes",
        description="node_memory_MemAvailable_bytes.",
    )
    builder.add_timeseries(
        "Filesystem free",
        [
            (
                "100 * node_filesystem_avail_bytes{"
                + fs_filter
                + "} / node_filesystem_size_bytes{"
                + fs_filter
                + "}",
                "{{instance}} {{mountpoint}}",
            )
        ],
        unit="percent",
        description="Derived from node_filesystem_avail_bytes and node_filesystem_size_bytes.",
    )
    builder.add_timeseries(
        "Filesystem available bytes",
        [
            (
                f"max by (instance, mountpoint) (node_filesystem_avail_bytes{{{fs_filter}}})",
                "{{instance}} {{mountpoint}}",
            )
        ],
        unit="bytes",
        description="node_filesystem_avail_bytes.",
    )
    builder.add_timeseries(
        "Disk read throughput",
        [
            (
                f"sum by (instance, node_id) (rate(node_disk_read_bytes_total{{{filters}}}[5m]))",
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="Bps",
        description="Rate of node_disk_read_bytes_total.",
    )
    builder.add_timeseries(
        "Disk write throughput",
        [
            (
                f"sum by (instance, node_id) (rate(node_disk_written_bytes_total{{{filters}}}[5m]))",
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="Bps",
        description="Rate of node_disk_written_bytes_total.",
    )
    builder.add_timeseries(
        "Network receive",
        [
            (
                "sum by (instance, node_id) (rate(node_network_receive_bytes_total{"
                + filters
                + ',device!~"lo|veth.*|docker.*|br-.*"}[5m]))',
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="Bps",
        description="Rate of node_network_receive_bytes_total, loopback and container links excluded.",
    )
    builder.add_timeseries(
        "Network transmit",
        [
            (
                "sum by (instance, node_id) (rate(node_network_transmit_bytes_total{"
                + filters
                + ',device!~"lo|veth.*|docker.*|br-.*"}[5m]))',
                "{{node_id}} / {{instance}}",
            )
        ],
        unit="Bps",
        description="Rate of node_network_transmit_bytes_total, loopback and container links excluded.",
    )
    builder.add_timeseries(
        "Network errors",
        [
            (
                f"sum by (instance, node_id) (rate(node_network_receive_errs_total{{{filters}}}[5m]))",
                "{{node_id}} receive",
            ),
            (
                f"sum by (instance, node_id) (rate(node_network_transmit_errs_total{{{filters}}}[5m]))",
                "{{node_id}} transmit",
            ),
        ],
        unit="ops",
        description="Rates of node_network_receive_errs_total and node_network_transmit_errs_total.",
    )
    builder.add_stat(
        "Uptime",
        f"time() - max by (instance, node_id) (node_boot_time_seconds{{{filters}}})",
        unit="s",
        legend="{{instance}}",
        text_mode="value_and_name",
        width=8,
        height=5,
        description="time() - node_boot_time_seconds.",
    )
    builder.add_stat(
        "Filesystems read-only",
        f"max by (instance, mountpoint) (node_filesystem_readonly{{{fs_filter}}})",
        legend="{{instance}} {{mountpoint}}",
        text_mode="value_and_name",
        thresholds=_thresholds(("green", None), ("red", 1)),
        width=8,
        height=5,
        description="node_filesystem_readonly (1 means read-only).",
    )
    builder.add_stat(
        "CPU cores",
        f'count by (instance) (node_cpu_seconds_total{{mode="idle",{filters}}})',
        legend="{{instance}}",
        text_mode="value_and_name",
        width=8,
        height=5,
        description="Count of per-CPU idle series.",
    )
    return builder.build()


def _inference_performance(config: ObservabilityStack) -> dict[str, Any]:
    builder = DashboardBuilder(
        "inference-performance",
        "Inference performance",
        "vLLM, SGLang, and Triton request, token, queue, and latency metrics.",
        ["inference", "vllm", "sglang", "triton"],
        instance_query='label_values(up{job=~"inference-.+"}, instance)',
    )
    inst = 'instance=~"$instance"'
    vllm_cache = (
        f"avg by (instance) (vllm:gpu_cache_usage_perc{{{inst}}}) * 100\n"
        "or\n"
        f"avg by (instance) (vllm:kv_cache_usage_perc{{{inst}}}) * 100"
    )
    builder.add_timeseries(
        "Running requests",
        [
            (f"sum by (instance) (vllm:num_requests_running{{{inst}}})", "vLLM {{instance}}"),
            (f"sum by (instance) (sglang:num_running_reqs{{{inst}}})", "SGLang {{instance}}"),
        ],
        description="vLLM num_requests_running and SGLang num_running_reqs.",
    )
    builder.add_timeseries(
        "Queued requests",
        [
            (f"sum by (instance) (vllm:num_requests_waiting{{{inst}}})", "vLLM {{instance}}"),
            (f"sum by (instance) (sglang:num_queue_reqs{{{inst}}})", "SGLang {{instance}}"),
        ],
        description="vLLM num_requests_waiting and SGLang num_queue_reqs.",
    )
    builder.add_timeseries(
        "Prompt token rate",
        [
            (
                f"sum by (instance) (rate(vllm:prompt_tokens_total{{{inst}}}[5m]))",
                "vLLM {{instance}}",
            ),
            (
                f"sum by (instance) (rate(sglang:prompt_tokens_total{{{inst}}}[5m]))",
                "SGLang {{instance}}",
            ),
        ],
        unit="short",
        description="Counters vllm:prompt_tokens_total and sglang:prompt_tokens_total.",
    )
    builder.add_timeseries(
        "Generation token rate",
        [
            (
                f"sum by (instance) (rate(vllm:generation_tokens_total{{{inst}}}[5m]))",
                "vLLM {{instance}}",
            ),
            (
                f"sum by (instance) (rate(sglang:generation_tokens_total{{{inst}}}[5m]))",
                "SGLang {{instance}}",
            ),
        ],
        unit="short",
        description="Counters vllm:generation_tokens_total and sglang:generation_tokens_total.",
    )
    builder.add_timeseries(
        "vLLM successful request rate by finish reason",
        [
            (
                f"sum by (finished_reason) (rate(vllm:request_success_total{{{inst}}}[5m]))",
                "{{finished_reason}}",
            )
        ],
        unit="reqps",
        description="vLLM request_success_total has a finished_reason label.",
    )
    builder.add_timeseries(
        "Triton successful request rate",
        [(f"sum by (instance) (rate(nv_inference_request_success{{{inst}}}[5m]))", "{{instance}}")],
        unit="reqps",
        description="nv_inference_request_success.",
    )
    builder.add_timeseries(
        "Triton failed request rate",
        [(f"sum by (instance) (rate(nv_inference_request_failure{{{inst}}}[5m]))", "{{instance}}")],
        unit="reqps",
        description="nv_inference_request_failure.",
    )
    builder.add_timeseries(
        "Triton average batch size",
        [
            (
                "sum by (instance) (rate(nv_inference_count{"
                + inst
                + "}[5m])) / clamp_min(sum by (instance) "
                "(rate(nv_inference_exec_count{" + inst + "}[5m])), 1e-9)",
                "{{instance}}",
            )
        ],
        description="nv_inference_count divided by nv_inference_exec_count.",
    )
    builder.add_timeseries(
        "End-to-end p95 latency",
        [
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(vllm:e2e_request_latency_seconds_bucket{{{inst}}}[5m])))",
                "vLLM {{instance}}",
            ),
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(sglang:e2e_request_latency_seconds_bucket{{{inst}}}[5m])))",
                "SGLang {{instance}}",
            ),
        ],
        unit="s",
        description="vLLM and SGLang end-to-end request latency histograms.",
    )
    builder.add_timeseries(
        "End-to-end p50 latency",
        [
            (
                "histogram_quantile(0.50, sum by (le, instance) "
                f"(rate(vllm:e2e_request_latency_seconds_bucket{{{inst}}}[5m])))",
                "vLLM {{instance}}",
            ),
            (
                "histogram_quantile(0.50, sum by (le, instance) "
                f"(rate(sglang:e2e_request_latency_seconds_bucket{{{inst}}}[5m])))",
                "SGLang {{instance}}",
            ),
        ],
        unit="s",
        description="50th percentile from the same histograms.",
    )
    builder.add_timeseries(
        "Time to first token p95",
        [
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(vllm:time_to_first_token_seconds_bucket{{{inst}}}[5m])))",
                "vLLM {{instance}}",
            ),
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(sglang:time_to_first_token_seconds_bucket{{{inst}}}[5m])))",
                "SGLang {{instance}}",
            ),
        ],
        unit="s",
        description="vLLM and SGLang time-to-first-token histograms.",
    )
    builder.add_timeseries(
        "Time to first token p50",
        [
            (
                "histogram_quantile(0.50, sum by (le, instance) "
                f"(rate(vllm:time_to_first_token_seconds_bucket{{{inst}}}[5m])))",
                "vLLM {{instance}}",
            ),
            (
                "histogram_quantile(0.50, sum by (le, instance) "
                f"(rate(sglang:time_to_first_token_seconds_bucket{{{inst}}}[5m])))",
                "SGLang {{instance}}",
            ),
        ],
        unit="s",
        description="50th percentile time to first token.",
    )
    builder.add_timeseries(
        "Inter-token latency p95",
        [
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(vllm:inter_token_latency_seconds_bucket{{{inst}}}[5m])))",
                "vLLM {{instance}}",
            ),
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(sglang:inter_token_latency_seconds_bucket{{{inst}}}[5m])))",
                "SGLang {{instance}}",
            ),
        ],
        unit="s",
        description=(
            "vLLM 0.34+ and SGLang expose inter-token latency histograms; older "
            "versions may not, leaving the series empty."
        ),
    )
    builder.add_timeseries(
        "KV cache usage",
        [
            (vllm_cache, "vLLM {{instance}}"),
            (
                f"avg by (instance) (sglang:token_usage{{{inst}}}) * 100",
                "SGLang {{instance}}",
            ),
        ],
        unit="percent",
        description=(
            "vLLM exports gpu_cache_usage_perc in older versions and kv_cache_usage_perc "
            "in newer versions; both are fractions. SGLang token_usage is a fraction."
        ),
    )
    builder.add_timeseries(
        "Triton average queue and compute time",
        [
            (
                "sum by (instance) (rate(nv_inference_queue_duration_us{"
                + inst
                + "}[5m])) / clamp_min(sum by (instance) "
                "(rate(nv_inference_request_success{" + inst + "}[5m])), 1e-9) / 1e6",
                "queue {{instance}}",
            ),
            (
                "sum by (instance) (rate(nv_inference_compute_infer_duration_us{"
                + inst
                + "}[5m])) / clamp_min(sum by (instance) "
                "(rate(nv_inference_request_success{" + inst + "}[5m])), 1e-9) / 1e6",
                "compute {{instance}}",
            ),
        ],
        unit="s",
        description=(
            "Triton cumulative duration counters divided by successful requests. "
            "Triton does not expose a latency histogram, so p95 is not available."
        ),
    )
    return builder.build()


def _model_metrics(config: ObservabilityStack) -> dict[str, Any]:
    builder = DashboardBuilder(
        "model-metrics",
        "Model-level metrics",
        "Per-model token, request, cache, and latency views across engines.",
        ["models", "inference", "capacity"],
        instance_query='label_values(up{job=~"inference-.+"}, instance)',
        extra_variables=[
            _query_variable(
                "triton_model", "Triton model", "label_values(nv_inference_count, model)"
            )
        ],
    )
    model = 'model_name=~"$model"'
    inst = 'instance=~"$instance"'
    triton = 'model=~"$triton_model"'
    vllm_cache = (
        f"avg by (model_name) (vllm:gpu_cache_usage_perc{{{model},{inst}}}) * 100\n"
        "or\n"
        f"avg by (model_name) (vllm:kv_cache_usage_perc{{{model},{inst}}}) * 100"
    )
    builder.add_timeseries(
        "Generation tokens/s by model",
        [
            (
                f"sum by (model_name) (rate(vllm:generation_tokens_total{{{model},{inst}}}[5m]))",
                "vLLM {{model_name}}",
            ),
            (
                f"sum by (model_name) (rate(sglang:generation_tokens_total{{{model},{inst}}}[5m]))",
                "SGLang {{model_name}}",
            ),
        ],
        unit="short",
        description="Per-model generation token counters.",
    )
    builder.add_timeseries(
        "Prompt tokens/s by model",
        [
            (
                f"sum by (model_name) (rate(vllm:prompt_tokens_total{{{model},{inst}}}[5m]))",
                "vLLM {{model_name}}",
            ),
            (
                f"sum by (model_name) (rate(sglang:prompt_tokens_total{{{model},{inst}}}[5m]))",
                "SGLang {{model_name}}",
            ),
        ],
        unit="short",
        description="Per-model prompt token counters.",
    )
    builder.add_timeseries(
        "Running requests by model",
        [
            (
                f"sum by (model_name) (vllm:num_requests_running{{{model},{inst}}})",
                "vLLM {{model_name}}",
            ),
            (
                f"sum by (model_name) (sglang:num_running_reqs{{{model},{inst}}})",
                "SGLang {{model_name}}",
            ),
        ],
        description="Active request gauges grouped by model_name.",
    )
    builder.add_timeseries(
        "KV cache usage by model",
        [
            (vllm_cache, "vLLM {{model_name}}"),
            (
                f"avg by (model_name) (sglang:token_usage{{{model},{inst}}}) * 100",
                "SGLang {{model_name}}",
            ),
        ],
        unit="percent",
        description="Fractional cache gauges converted to percent.",
    )
    builder.add_timeseries(
        "vLLM p95 end-to-end latency by model",
        [
            (
                "histogram_quantile(0.95, sum by (le, model_name) "
                f"(rate(vllm:e2e_request_latency_seconds_bucket{{{model},{inst}}}[5m])))",
                "{{model_name}}",
            )
        ],
        unit="s",
        description="vLLM e2e latency histogram grouped by model_name.",
    )
    builder.add_timeseries(
        "vLLM p95 time to first token by model",
        [
            (
                "histogram_quantile(0.95, sum by (le, model_name) "
                f"(rate(vllm:time_to_first_token_seconds_bucket{{{model},{inst}}}[5m])))",
                "{{model_name}}",
            )
        ],
        unit="s",
        description="vLLM TTFT histogram grouped by model_name.",
    )
    builder.add_timeseries(
        "SGLang p95 end-to-end latency by model",
        [
            (
                "histogram_quantile(0.95, sum by (le, model_name) "
                f"(rate(sglang:e2e_request_latency_seconds_bucket{{{model},{inst}}}[5m])))",
                "{{model_name}}",
            )
        ],
        unit="s",
        description="SGLang e2e latency histogram grouped by model_name.",
    )
    builder.add_timeseries(
        "SGLang p95 time to first token by model",
        [
            (
                "histogram_quantile(0.95, sum by (le, model_name) "
                f"(rate(sglang:time_to_first_token_seconds_bucket{{{model},{inst}}}[5m])))",
                "{{model_name}}",
            )
        ],
        unit="s",
        description="SGLang TTFT histogram grouped by model_name.",
    )
    builder.add_timeseries(
        "vLLM request rate by model",
        [
            (
                f"sum by (model_name) (rate(vllm:request_success_total{{{model},{inst}}}[5m]))",
                "{{model_name}}",
            )
        ],
        unit="reqps",
        description="Successful vLLM requests grouped by model_name.",
    )
    builder.add_timeseries(
        "Triton inference count by model",
        [
            (
                f"sum by (model_name) (rate(nv_inference_count{{{triton},{inst}}}[5m]))",
                "{{model_name}}",
            )
        ],
        unit="short",
        description="Triton nv_inference_count; the model label is copied to model_name by relabeling.",
    )
    builder.add_timeseries(
        "Triton success and failure by model",
        [
            (
                f"sum by (model_name) (rate(nv_inference_request_success{{{triton},{inst}}}[5m]))",
                "success {{model_name}}",
            ),
            (
                f"sum by (model_name) (rate(nv_inference_request_failure{{{triton},{inst}}}[5m]))",
                "failure {{model_name}}",
            ),
        ],
        unit="reqps",
        description="Triton request outcome counters by model.",
    )
    builder.add_timeseries(
        "Triton average compute time by model",
        [
            (
                "sum by (model_name) (rate(nv_inference_compute_infer_duration_us{"
                + triton
                + ","
                + inst
                + "}[5m])) / clamp_min(sum by (model_name) "
                "(rate(nv_inference_request_success{"
                + triton
                + ","
                + inst
                + "}[5m])), 1e-9) / 1e6",
                "{{model_name}}",
            )
        ],
        unit="s",
        description="Cumulative Triton compute time divided by successful requests.",
    )
    return builder.build()


def _gateway_performance(config: ObservabilityStack) -> dict[str, Any]:
    builder = DashboardBuilder(
        "gateway-performance",
        "Gateway performance",
        "Private inference gateway request, latency, streaming, and upstream health metrics.",
        ["gateway", "inference", "routing"],
        instance_query='label_values(up{job=~"gateway-.+"}, instance)',
    )
    inst = 'instance=~"$instance"'
    builder.add_timeseries(
        "Request rate",
        [(f"sum by (instance) (rate(pai_gateway_requests_total{{{inst}}}[5m]))", "{{instance}}")],
        unit="reqps",
        description="pai_gateway_requests_total.",
    )
    builder.add_timeseries(
        "Upstream error rate",
        [
            (
                f"sum by (instance) (rate(pai_gateway_upstream_errors_total{{{inst}}}[5m]))",
                "{{instance}}",
            )
        ],
        unit="reqps",
        description="pai_gateway_upstream_errors_total.",
    )
    builder.add_timeseries(
        "Upstream failure ratio",
        [
            (
                "sum by (instance) (rate(pai_gateway_upstream_errors_total{"
                + inst
                + "}[5m])) / clamp_min(sum by (instance) "
                "(rate(pai_gateway_requests_total{" + inst + "}[5m])), 1e-9)",
                "{{instance}}",
            )
        ],
        unit="percentunit",
        description="Upstream errors divided by total gateway requests.",
    )
    builder.add_timeseries(
        "Request latency p95",
        [
            (
                "histogram_quantile(0.95, sum by (le, instance) "
                f"(rate(pai_gateway_request_duration_seconds_bucket{{{inst}}}[5m])))",
                "{{instance}}",
            )
        ],
        unit="s",
        description=(
            "Assumes pai_gateway_request_duration_seconds is a Prometheus histogram. "
            "If the gateway exposes a summary only, this panel and its alert stay empty."
        ),
    )
    builder.add_timeseries(
        "Request latency average",
        [
            (
                "sum by (instance) (rate(pai_gateway_request_duration_seconds_sum{"
                + inst
                + "}[5m])) / clamp_min(sum by (instance) "
                "(rate(pai_gateway_request_duration_seconds_count{" + inst + "}[5m])), 1e-9)",
                "{{instance}}",
            )
        ],
        unit="s",
        description="Derived from the _sum and _count series; works for histograms and summaries.",
    )
    builder.add_timeseries(
        "Active requests",
        [(f"sum by (instance) (pai_gateway_active_requests{{{inst}}})", "{{instance}}")],
        description="pai_gateway_active_requests.",
    )
    builder.add_timeseries(
        "Streaming requests",
        [(f"sum by (instance) (pai_gateway_streaming_requests{{{inst}}})", "{{instance}}")],
        description="pai_gateway_streaming_requests.",
    )
    builder.add_stat(
        "Unhealthy upstreams",
        f"count(pai_gateway_upstream_up{{{inst}}} == 0)",
        thresholds=_thresholds(("green", None), ("red", 1)),
        width=12,
        height=5,
        description="Number of upstreams reporting pai_gateway_upstream_up=0.",
    )
    builder.add_stat(
        "Upstreams reporting",
        f"count(pai_gateway_upstream_up{{{inst}}})",
        width=12,
        height=5,
        description="Number of pai_gateway_upstream_up series.",
    )
    builder.add_table(
        "Upstream health",
        [(f"pai_gateway_upstream_up{{{inst}}}", "{{instance}} {{upstream}}")],
        description="pai_gateway_upstream_up; 1 is healthy and 0 is unhealthy.",
        width=24,
        height=7,
    )
    return builder.build()


def _infrastructure_overview(config: ObservabilityStack) -> dict[str, Any]:
    builder = DashboardBuilder(
        "infrastructure-overview",
        "Infrastructure overview",
        "Stack-wide target health, GPU capacity, host pressure, and firing alerts.",
        ["overview", "capacity", "targets"],
        instance_query="label_values(up, instance)",
    )
    inst = 'instance=~"$instance"'
    node = 'node_id=~"$node"'
    builder.add_stat(
        "Targets up", "sum(up)", width=4, height=4, description="Count of up=1 targets."
    )
    builder.add_stat(
        "Targets down",
        "count(up == 0)",
        width=4,
        height=4,
        thresholds=_thresholds(("green", None), ("red", 1)),
        description="Count of up=0 targets.",
    )
    builder.add_stat(
        "GPUs monitored",
        "count(count by (node_id, gpu) (DCGM_FI_DEV_GPU_UTIL))",
        width=4,
        height=4,
        description="Distinct node/GPU pairs with DCGM utilization series.",
    )
    builder.add_stat(
        "Average GPU utilization",
        "avg(DCGM_FI_DEV_GPU_UTIL)",
        unit="percent",
        width=4,
        height=4,
        description="Average DCGM_FI_DEV_GPU_UTIL across selected GPUs.",
    )
    builder.add_stat(
        "Firing alerts",
        'sum(ALERTS{alertstate="firing"})',
        width=4,
        height=4,
        thresholds=_thresholds(("green", None), ("red", 1)),
        description="Prometheus synthetic ALERTS series with alertstate=firing.",
    )
    builder.add_stat(
        "Pending alerts",
        'sum(ALERTS{alertstate="pending"})',
        width=4,
        height=4,
        thresholds=_thresholds(("green", None), ("yellow", 1)),
        description="Prometheus synthetic ALERTS series with alertstate=pending.",
    )
    builder.add_timeseries(
        "GPU utilization by node",
        [
            (
                f"avg by (node_id) (DCGM_FI_DEV_GPU_UTIL{{{node},{inst}}})",
                "{{node_id}}",
            )
        ],
        unit="percent",
        description="Average GPU utilization for each configured node.",
    )
    builder.add_timeseries(
        "GPU framebuffer free ratio by node",
        [
            (
                "100 * avg by (node_id) (DCGM_FI_DEV_FB_FREE{"
                + node
                + "} / clamp_min(DCGM_FI_DEV_FB_FREE{"
                + node
                + "} + DCGM_FI_DEV_FB_USED{"
                + node
                + "}, 1))",
                "{{node_id}}",
            )
        ],
        unit="percent",
        description="Free framebuffer memory divided by free + used, from DCGM.",
    )
    builder.add_timeseries(
        "Minimum filesystem free ratio by instance",
        [
            (
                "100 * min by (instance) (node_filesystem_avail_bytes{"
                + inst
                + ',fstype!~"tmpfs|overlay|squashfs|ramfs"} / '
                "node_filesystem_size_bytes{" + inst + ',fstype!~"tmpfs|overlay|squashfs|ramfs"})',
                "{{instance}}",
            )
        ],
        unit="percent",
        description="Lowest free ratio across real filesystems on each exporter target.",
    )
    builder.add_stat(
        "Maximum GPU temperature",
        "max(DCGM_FI_DEV_GPU_TEMP)",
        unit="celsius",
        thresholds=_thresholds(
            ("green", None),
            ("yellow", config.spec.alerts.gpu_temperature_c - 10),
            ("red", config.spec.alerts.gpu_temperature_c),
        ),
        width=4,
        height=4,
        description="Maximum DCGM_FI_DEV_GPU_TEMP across all selected GPUs.",
    )
    builder.add_stat(
        "Aggregate framebuffer free",
        (
            "100 * sum(DCGM_FI_DEV_FB_FREE) / "
            "clamp_min(sum(DCGM_FI_DEV_FB_FREE + DCGM_FI_DEV_FB_USED), 1)"
        ),
        unit="percent",
        width=4,
        height=4,
        description="Stack-wide framebuffer free ratio from DCGM free and used fields.",
    )
    builder.add_stat(
        "Node exporter targets up",
        'count(up{job="node-exporter"} == 1)',
        width=4,
        height=4,
        description="Hosts currently scrapeable by Prometheus.",
    )
    builder.add_stat(
        "Gateway upstreams down",
        "count(pai_gateway_upstream_up == 0)",
        width=4,
        height=4,
        thresholds=_thresholds(("green", None), ("red", 1)),
        description="Upstreams marked unhealthy by the gateway.",
    )
    builder.add_stat(
        "Inference targets up",
        'count(up{job=~"inference-.+"} == 1)',
        width=4,
        height=4,
        description="Inference runtime scrape targets that are up.",
    )
    builder.add_table(
        "Target status",
        [("up", "{{job}} {{instance}}")],
        description="Every Prometheus scrape target with its up value; file_sd labels are visible as columns.",
        width=24,
        height=9,
    )
    builder.add_table(
        "Active alerts",
        [('ALERTS{alertstate=~"firing|pending"}', "{{alertname}} {{severity}}")],
        description="Pending and firing alerts from the Prometheus ALERTS series.",
        width=24,
        height=8,
    )
    return builder.build()


_BUILDERS: dict[str, Callable[[ObservabilityStack], dict[str, Any]]] = {
    "gpu-hardware": _gpu_hardware,
    "server-health": _server_health,
    "inference-performance": _inference_performance,
    "model-metrics": _model_metrics,
    "gateway-performance": _gateway_performance,
    "infrastructure-overview": _infrastructure_overview,
}


def build_dashboards(config: ObservabilityStack) -> dict[str, dict[str, Any]]:
    """Build every dashboard selected by the configuration, keyed by UID."""

    selected = config.spec.grafana.dashboards
    unknown = [uid for uid in selected if uid not in DASHBOARD_IDS]
    if unknown:
        raise ValueError(f"unknown dashboard IDs: {unknown}")
    return {uid: _BUILDERS[uid](config) for uid in selected}


def dashboard_expressions(dashboards: dict[str, dict[str, Any]]) -> list[str]:
    """Collect every PromQL expression from a set of dashboards."""

    expressions: list[str] = []
    for dashboard in dashboards.values():
        for panel in dashboard.get("panels", []):
            for target in panel.get("targets", []):
                expr = target.get("expr")
                if isinstance(expr, str):
                    expressions.append(expr)
    return expressions
