# Dashboards

Six dashboards are generated as JSON and provisioned by Grafana. They are not
created through the Grafana UI, and no manual editing is required for them to
load. The JSON Schema they must satisfy is
[`schemas/dashboard.schema.json`](../schemas/dashboard.schema.json).

## Provisioning

Grafana mounts:

- `grafana/provisioning/datasources/datasources.yml` — `Prometheus` (UID
  `prometheus`), plus `Loki` and `Tempo` when enabled.
- `grafana/provisioning/dashboards/dashboards.yml` — file provider, folder
  **Private AI**, `allowUiUpdates: false`.
- `grafana/dashboards/*.json` — provisioned dashboards.

The Prometheus datasource is the default. All dashboard panels reference the
stable UID `prometheus`, not a datasource name selected by ID. `schemaVersion`
is 39, which Grafana 13 reads correctly. Dashboards have stable UIDs matching
their file names.

Grafana's home dashboard is `infrastructure-overview` when it is selected;
`gpu-observability` renders a different home path if you remove it from
`spec.grafana.dashboards`.

## Common template variables

Every dashboard includes:

| Variable | Type | Query / behavior |
|---|---|---|
| `datasource` | datasource | `prometheus` |
| `node` | query, multi, All | `label_values(up{job=~"dcgm-exporter|node-exporter"}, node_id)` |
| `gpu` | query, multi, All | GPU index values from `DCGM_FI_DEV_GPU_UTIL`, filtered by `$node` |
| `model` | query, multi, All | `label_values(vllm:num_requests_running, model_name)` |
| `instance` | query, multi, All | Context-specific target instances |
| `interval` | interval | Hidden; 15s-15m auto |

`All` expands to `.*` because every query variable sets `allValue: ".*"`.
Panels use regular-expression label filters such as `node_id=~"$node"` and
`model_name=~"$model"`. If a dataset has no values for a variable, All still
matches the empty label, so panels do not disappear merely because vLLM is
absent on a SGLang-only host.

The `model` variable is populated from vLLM because it is the common
`model_name` source. SGLang uses `model_name` too. Triton uses `model`; the model
dashboard has an extra `triton_model` variable for those panels.

## 1. GPU hardware

UID `gpu-hardware`.

Panels:

- GPU utilization (`DCGM_FI_DEV_GPU_UTIL`)
- Memory copy utilization (`DCGM_FI_DEV_MEM_COPY_UTIL`)
- GPU memory used/free (`FB_USED`, `FB_FREE`), computed used ratio, and a
  **GPU memory pressure** stat whose thresholds come from
  `spec.alerts.gpu_memory_used_ratio`
- GPU temperature and memory temperature (temperature thresholds come from
  `spec.alerts.gpu_temperature_c`)
- Power draw vs configured limit (`POWER_USAGE`, `POWER_MGMT_LIMIT`)
- SM and memory clocks (MHz; displayed with Grafana's `mhz` unit, no conversion)
- Fan speed (`FAN_SPEED`)
- XID error code (last code, not a count) and GPU count
- PCIe replay rate and NVLink aggregate bandwidth

Some series are hardware-dependent. A passive data-center GPU has no fan; a
driver may suppress the power limit; a PCIe-only GPU has no NVLink bandwidth.

## 2. Server health

UID `server-health`.

Panels cover CPU utilization (derived from `node_cpu_seconds_total{mode="idle"}`),
load average, memory used/available, filesystem free ratio/bytes, disk read and
write throughput, network receive/transmit, network errors, uptime, read-only
filesystems, and CPU core count.

Filesystem panels exclude `tmpfs`, `overlay`, `squashfs`, `ramfs`, and boot
partitions. Network panels exclude loopback and container/veth interfaces.

## 3. Inference performance

UID `inference-performance`.

Panels:

- Running and queued requests (vLLM/SGLang gauges)
- Prompt and generation token rates
- vLLM successful requests by `finished_reason`
- Triton successful/failed request rates and average batch size
- End-to-end p50/p95 latency (vLLM/SGLang histograms)
- TTFT p50/p95 (vLLM/SGLang histograms)
- ITL p95 (vLLM/SGLang, where the version exposes it)
- KV cache usage (both vLLM cache metric names, plus SGLang)
- Triton average queue and compute time (cumulative microseconds divided by
  successful requests)

Triton has no end-to-end histogram in the selected metric set, so there is no
Triton p95 panel. This is intentional.

## 4. Model-level metrics

UID `model-metrics`.

Per-model views of generation/prompt token rates, running requests, KV cache
usage, vLLM p95/TTFT, SGLang p95/TTFT, vLLM success rate, and Triton inference
count, success/failure, and average compute time.

The `model` variable filters vLLM and SGLang metrics by `model_name`. The
`triton_model` variable filters Triton metrics by `model`. The Triton scrape job
copies `model` to `model_name`, so the table labels are consistent.

## 5. Gateway performance

UID `gateway-performance`.

Panels:

- Request rate (`pai_gateway_requests_total`)
- Upstream error rate and failure ratio
- Request latency p95 (assumes a histogram) and average latency (histogram or
  summary via `_sum`/`_count`)
- Active and streaming requests
- Unhealthy upstream count and total reporting upstreams
- Upstream health table (`pai_gateway_upstream_up`)

If the gateway exposes a summary instead of a histogram, the p95 panel and its
alert stay empty. The average panel still works. See
[metrics.md](metrics.md).

## 6. Infrastructure overview

UID `infrastructure-overview`.

Stat panels for targets up/down, GPU count, average GPU utilization, firing and
pending alerts, maximum GPU temperature, aggregate framebuffer free ratio, node
targets up, gateway upstreams down, and inference targets up. Time-series panels
show GPU utilization and framebuffer free ratio by node and minimum filesystem
free ratio by instance. Tables list every target's `up` value and every pending
or firing alert with its labels.

The `ALERTS` series is produced by Prometheus rule evaluation even if
Alertmanager is not running, so the overview remains useful in core mode.

## Panel rendering behavior

- Every panel has a datasource, one or more targets, a non-empty expression, a
  unique integer ID, and a grid position within Grafana's 24-column grid.
- Targets use `editorMode: code`, `range: true` for time series and
  `format: table, instant: true` for tables.
- Empty results show Grafana's standard "No data" state; the generator does not
  inject fake samples.
- Provisioned dashboards are not editable in the UI (`allowUiUpdates: false` and
  `editable: false`). Change the generator, then re-render.

## Adding a dashboard

1. Add the UID to the `DashboardId` literal and `DASHBOARD_IDS` in
   `models.py`.
2. Implement a builder in `dashboards.py` using `DashboardBuilder`.
3. Register it in `_BUILDERS`.
4. Add it to the default Grafana list and to the examples if appropriate.
5. Add the file to the expected dashboard tests and regenerate
   `examples/generated`.

The JSON Schema test accepts any dashboard that satisfies the required fields;
the metric and panel tests in `tests/unit/test_dashboards.py` assert the six
defaults and their real metric names.

## Testing the dashboards without Grafana

The test suite validates:

- six JSON files, UIDs, titles, schema version
- required top-level fields and panel structure via JSON Schema
- unique panel IDs and valid grid positions
- datasource references and non-empty PromQL expressions
- template variables `node`, `gpu`, `model`, and `instance`
- presence of real DCGM/node/vLLM/SGLang/Triton/gateway metric names
- conservative PromQL structural checks

It does not render the dashboards in a live Grafana instance by default. A live
check belongs in an integration environment; see [testing.md](testing.md).