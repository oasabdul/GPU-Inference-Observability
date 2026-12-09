# Metrics reference

This page lists every metric family the package queries, its upstream source,
the expected unit, and version caveats. The rule is simple: retain upstream
metric names; never invent a measurement; tolerate absent series rather than
turning "no data" into a fabricated zero.

## Compatibility summary

| Source | Version used for this package | How it was checked |
|---|---|---|
| DCGM Exporter | `4.6.1-4.8.4-distroless` (DCGM 4.6.1) | Default counters CSV and release notes for 4.8.4; source field names |
| vLLM | 0.34.0 | Metric definitions in upstream `vllm/v1/metrics/loggers.py`; older names cross-checked |
| SGLang | 0.5.23 | Metric definitions in upstream `sglang/srt/observability/metrics_collector.py` |
| Triton Inference Server | 2.75.0 | Upstream metrics documentation |
| node-exporter | 1.13.1 | Documented exporter collectors |
| Gateway | Integration contract | `pai_gateway_*` names from the private gateway brief; not runtime-tested here |
| Prometheus | 3.16.0 | Generated config parses as YAML; rules use the conservative structural check, `promtool` when installed |

The repository does **not** run vLLM, SGLang, Triton, the gateway, DCGM, or
node-exporter in its default tests. These are source- and contract-verified
metric names, not claims of a live end-to-end GPU test.

## GPU metrics (DCGM Exporter)

| Metric | Unit | Meaning | Used by |
|---|---|---|---|
| `DCGM_FI_DEV_GPU_UTIL` | percent (0-100) | GPU utilization | GPU hardware, overview, `Gpu...` capacity panels |
| `DCGM_FI_DEV_MEM_COPY_UTIL` | percent | Memory-controller utilization | GPU hardware |
| `DCGM_FI_DEV_FB_USED` | MiB | Framebuffer used | GPU hardware, memory exhaustion rule |
| `DCGM_FI_DEV_FB_FREE` | MiB | Framebuffer free | GPU hardware, memory exhaustion rule |
| `DCGM_FI_DEV_FB_TOTAL` | MiB | Framebuffer total, **not used** | Documented as optional; totals are computed as free + used |
| `DCGM_FI_DEV_GPU_TEMP` | Celsius | GPU temperature | GPU hardware, overview, temperature rule |
| `DCGM_FI_DEV_MEMORY_TEMP` | Celsius | Memory temperature | GPU hardware |
| `DCGM_FI_DEV_POWER_USAGE` | watts | Power draw | GPU hardware, power rule |
| `DCGM_FI_DEV_POWER_MGMT_LIMIT` | watts | Configured power limit | GPU hardware, power rule |
| `DCGM_FI_DEV_SM_CLOCK` | MHz | SM clock | GPU hardware |
| `DCGM_FI_DEV_MEM_CLOCK` | MHz | Memory clock | GPU hardware |
| `DCGM_FI_DEV_FAN_SPEED` | percent | Fan speed | GPU hardware (absent on passive GPUs) |
| `DCGM_FI_DEV_XID_ERRORS` | code | Last XID code, not a counter | GPU hardware, XID rule |
| `DCGM_FI_DEV_PCIE_REPLAY_COUNTER` | counter | PCIe replays | GPU hardware (rate) |
| `DCGM_FI_DEV_NVLINK_BANDWIDTH_TOTAL` | MB/s | Aggregate NVLink throughput | GPU hardware |

The generated `dcgm-exporter/counters.csv` explicitly requests these fields,
including `POWER_MGMT_LIMIT` and `FAN_SPEED`. Fields unsupported by a given GPU
or driver are omitted by the exporter; the dashboards show no series for them.
`DCGM_FI_DEV_FB_TOTAL` is not requested because it is not consistently emitted;
the memory ratio uses `FB_FREE / (FB_FREE + FB_USED)`.

`DCGM_FI_DEV_SM_CLOCK` and `DCGM_FI_DEV_MEM_CLOCK` are exported in MHz. The
**SM and memory clocks** panel uses Grafana's `mhz` unit and displays the raw
values without multiplying them, so a 1980 MHz clock is shown as 1980 MHz rather
than 1.98 kHz.

DCGM Exporter adds labels such as `gpu`, `UUID`, `device`, `modelName`, and
`hostname`. Prometheus target labels add the stable `node_id`, `site`,
`gpu_model`, and `stack` labels from `file_sd`. Dashboards group by `node_id` and
`gpu`, never by hostname, so a renamed host does not break accounting.

### DCGM 4.9.0 caveat

DCGM Exporter 4.9.0 (November 2026) renames default fields and changes units
(clocks to hertz, utilization to a 0-1 ratio, framebuffer memory to bytes, and
NVLink throughput to bytes per second). The classic metric names in this
reference would be wrong under that image. This package pins 4.8.4 and documents
the migration as future work. Do not mix a 4.9.0 exporter with these
dashboards.

## Host metrics (node-exporter)

| Metric | Unit | Meaning | Used by |
|---|---|---|---|
| `node_cpu_seconds_total` | seconds counter | CPU time by mode | Server health |
| `node_load1` | load | 1-minute load average | Server health |
| `node_memory_MemAvailable_bytes` | bytes | Available memory | Server health |
| `node_memory_MemTotal_bytes` | bytes | Total memory | Server health |
| `node_filesystem_avail_bytes` | bytes | Free filesystem bytes | Server health, disk rule |
| `node_filesystem_size_bytes` | bytes | Filesystem size | Server health, disk rule |
| `node_filesystem_readonly` | boolean | 1 if read-only | Server health |
| `node_disk_read_bytes_total` | bytes counter | Bytes read | Server health |
| `node_disk_written_bytes_total` | bytes counter | Bytes written | Server health |
| `node_network_receive_bytes_total` | bytes counter | Received bytes | Server health |
| `node_network_transmit_bytes_total` | bytes counter | Transmitted bytes | Server health |
| `node_network_receive_errs_total` | errors counter | Receive errors | Server health |
| `node_network_transmit_errs_total` | errors counter | Transmit errors | Server health |
| `node_boot_time_seconds` | Unix seconds | Boot time | Uptime panel |
| `node_time_seconds` | Unix seconds | Exporter current time | Documented, not charted |

Filesystem selectors exclude pseudo-filesystems (`tmpfs`, `overlay`,
`squashfs`, `ramfs`) and boot partitions in alert/ratio expressions.

## vLLM metrics

Current vLLM (0.34.0) uses these exposition names:

| Metric | Type / unit | Notes |
|---|---|---|
| `vllm:num_requests_running` | gauge | Running requests; labels include `model_name`, `engine` |
| `vllm:num_requests_waiting` | gauge | Waiting requests |
| `vllm:kv_cache_usage_perc` | gauge, 0-1 fraction | Current name in 0.34.0 |
| `vllm:gpu_cache_usage_perc` | gauge, 0-1 fraction | Older name; queried as a fallback with `or` |
| `vllm:prompt_tokens_total` | counter | Prometheus client appends `_total` to `vllm:prompt_tokens` |
| `vllm:generation_tokens_total` | counter | Appended `_total` from `vllm:generation_tokens` |
| `vllm:request_success_total` | counter | Label `finished_reason` |
| `vllm:e2e_request_latency_seconds_bucket` | histogram buckets | `histogram_quantile` p50/p95 |
| `vllm:time_to_first_token_seconds_bucket` | histogram buckets | TTFT p50/p95 |
| `vllm:inter_token_latency_seconds_bucket` | histogram buckets | ITL p95, current versions |

The cache panel uses:

```promql
avg by (instance) (vllm:gpu_cache_usage_perc{instance=~"$instance"}) * 100
or
avg by (instance) (vllm:kv_cache_usage_perc{instance=~"$instance"}) * 100
```

If an older or newer vLLM exposes only one name, the other side is empty. If both
exist, the first branch wins for matching labels. No synthetic zero is added.

The `model` dashboard variable is populated from
`label_values(vllm:num_requests_running, model_name)`. SGLang also labels
`model_name` on its metrics. Triton uses `model`; the scrape config copies
`model` to `model_name` and `version` to `model_version` so one panel can group
across engines.

## SGLang metrics

| Metric | Type / unit | Notes |
|---|---|---|
| `sglang:num_running_reqs` | gauge | Running requests |
| `sglang:num_queue_reqs` | gauge | Waiting queue |
| `sglang:token_usage` | gauge, 0-1 fraction | KV pool usage |
| `sglang:prompt_tokens_total` | counter | Prompt tokens |
| `sglang:generation_tokens_total` | counter | Generation tokens |
| `sglang:e2e_request_latency_seconds_bucket` | histogram buckets | p50/p95 |
| `sglang:time_to_first_token_seconds_bucket` | histogram buckets | TTFT |
| `sglang:inter_token_latency_seconds_bucket` | histogram buckets | ITL |

SGLang metrics carry `model_name`, `engine_type`, `tp_rank`, `pp_rank`, and
related labels. The dashboards aggregate with `sum by (instance)` or
`sum by (model_name)` and therefore do not expose rank/pod identifiers as
truncated label sets. `sglang:num_requests_total` exists upstream but is not used
in the six default dashboards.

## Triton metrics

| Metric | Type / unit | Notes |
|---|---|---|
| `nv_inference_request_success` | counter | Successful requests |
| `nv_inference_request_failure` | counter | Failed requests |
| `nv_inference_request_duration_us` | counter, microseconds | End-to-end cumulative; not used for p95 |
| `nv_inference_queue_duration_us` | counter, microseconds | Cumulative queue time |
| `nv_inference_compute_infer_duration_us` | counter, microseconds | Cumulative compute time |
| `nv_inference_count` | counter | Inferences, including batching |
| `nv_inference_exec_count` | counter | Batch executions |

Triton does not expose an end-to-end latency histogram in the selected metric
set. The inference dashboard computes average queue and compute time from the
cumulative microsecond counters divided by successful requests. It also computes
average batch size as `nv_inference_count / nv_inference_exec_count`. There is no
Triton p95 panel and no Triton p95 alert; that is a documented limitation, not a
hidden approximation.

Triton labels include `model` and `version`; the Prometheus job copies them to
`model_name` and `model_version` for cross-engine grouping. The original labels
remain.

## Gateway metrics

These are the `pai_` custom metrics defined by the private inference gateway
contract. This repository has no gateway implementation to run, so it does not
claim a live gateway test.

| Metric | Type / unit | Notes |
|---|---|---|
| `pai_gateway_requests_total` | counter | Gateway requests |
| `pai_gateway_request_duration_seconds` | histogram (assumed) | `_bucket`, `_sum`, `_count` used |
| `pai_gateway_active_requests` | gauge | In-flight requests |
| `pai_gateway_streaming_requests` | gauge | Streaming requests |
| `pai_gateway_upstream_errors_total` | counter | Upstream errors |
| `pai_gateway_upstream_up` | gauge 0/1 | Per-upstream health |

The p95 panel and p95 alert assume `pai_gateway_request_duration_seconds` is a
Prometheus histogram with `_bucket`. If the gateway emits only a summary, the
average panel still works from `_sum`/`_count`, while p95 remains empty. This is
explicitly documented because a summary cannot produce a true quantile.

No customer prompts, completions, request IDs, API keys, or authorization
headers are used as labels. Gateway and runtime labels must stay bounded; model
names and upstream names are acceptable, request IDs are not.

## Prometheus synthetic and self metrics

| Metric | Source | Use |
|---|---|---|
| `up` | Prometheus scrape | target health, exporter-down rules |
| `ALERTS` / `ALERTS_FOR_STATE` | Prometheus rule engine | alert count and active alert tables |
| `prometheus_config_last_reload_successful` | Prometheus self | config reload alert |
| `prometheus_rule_evaluation_failures_total` | Prometheus self | rule evaluation failure alert |
| `otel` internal metrics | Collector telemetry | scraped at `otel-collector:8888` |
| OTLP application metrics | Collector Prometheus exporter | scraped at `otel-collector:8889` |

## OTLP metrics conversion

The collector adds resource attributes as Prometheus constant labels
(`resource_constant_labels.included: ["*"]`, with service identity labels excluded). This can increase
cardinality if applications send unbounded resource attributes. Keep service
name, deployment environment, and model identifiers bounded; do not send user
IDs, request IDs, or prompt text as resource attributes.

## Absence and alert behavior

- A missing series returns an empty vector. PromQL dashboards show "No data";
  no fabricated zero is plotted.
- Comparisons and `histogram_quantile` do not fire alerts on empty input.
- `up{job=...} == 0` fires only when Prometheus has a target for that job; if a
  job has no configured targets, there is no series and no false alert.
- DCGM fields suppressed by hardware/driver support are absent; panels for fan,
  power limit, memory temperature, NVLink, and Triton p95 may be empty on some
  systems.

## Cardinality guidance

- `node_id`, `gpu`, `site`, `model_name`, `engine`, `inference`, and
  `gateway_name` are bounded by configuration or model catalog.
- Do not add tenant IDs, API key IDs, request IDs, prompt hashes, or arbitrary
  user input to metrics.
- The gateway's `pai_gateway_*` contract should expose status/upstream labels
  only; the dashboards intentionally aggregate by `instance` to avoid depending
  on an unbounded label set.
- The OTel resource-constant-label conversion can create unexpected labels. Audit
  application resource attributes before production.

## Metric source links

- DCGM Exporter default counters: `https://github.com/NVIDIA/dcgm-exporter/blob/4.8.4/etc/default-counters.csv`
- DCGM Exporter 4.9.0 release notes: `https://github.com/NVIDIA/dcgm-exporter/releases/tag/4.9.0`
- vLLM metrics source: `https://github.com/vllm-project/vllm/blob/v0.34.0/vllm/v1/metrics/loggers.py`
- SGLang metrics source: `https://github.com/sgl-project/sglang/blob/v0.5.23/python/sglang/srt/observability/metrics_collector.py`
- Triton metrics: `https://github.com/triton-inference-server/server/blob/v2.75.0/docs/user_guide/metrics.md`