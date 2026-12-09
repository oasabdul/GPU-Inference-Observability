# Frequently asked questions

This page answers recurring questions about dashboards, alerts, multi-node
deployment, and troubleshooting. For field-level rules see
[configuration.md](configuration.md); for metric provenance see
[metrics.md](metrics.md).

## Dashboards

### Why are all panels empty after the stack starts?

Work through the data path from Prometheus outward:

1. Open Prometheus at `http://localhost:9090/targets`. Every configured DCGM,
   node-exporter, inference, and gateway target should be `UP`.
2. Run `up` in the Prometheus expression browser. A target with `up == 0` is
   unreachable; a missing series means the scrape job or `file_sd` file is not
   loaded.
3. Confirm the Grafana time range includes recent data. The default is the last
   six hours.
4. Check the dashboard variables. `All` expands to `.*`; a manually selected
   node, GPU, or instance that no longer exists filters every panel to nothing.
5. If only one engine is blank, its exporter may not expose the metric names
   listed in [metrics.md](metrics.md).

The generated Prometheus configuration reloads `file_sd` target files every
30 seconds, but a changed `prometheus.yml` needs a Prometheus restart or a
lifecycle reload.

### Why do the `node` and `gpu` variables have values but panels stay empty?

The variables and panels use different label assumptions. Panels group by
`node_id` and `gpu`, which are added by Prometheus `file_sd` labels and DCGM
respectively. If you scrape DCGM directly without the generated target files,
`node_id` is missing and the `node_id=~"$node"` filter removes every series.

Check a raw series:

```promql
DCGM_FI_DEV_GPU_UTIL{node_id="gpu-01"}
```

If this is empty but the target is up, inspect the target labels in Prometheus.
The generated files are under `prometheus/targets/`.

### Why are only some GPUs visible?

The `gpu` variable reads GPU indices from `DCGM_FI_DEV_GPU_UTIL` filtered by the
selected node. A GPU with no DCGM series, a disabled device, or a MIG instance
that the exporter does not enumerate will not appear. Confirm the exporter sees
the device:

```bash
nvidia-smi -L
docker compose exec dcgm-exporter nvidia-smi -L
```

Also check the dashboard's `gpu` selection; a stale multi-select can hide newly
added devices.

### Why does the vLLM KV cache panel sometimes have no data?

vLLM renamed the cache gauge across releases. The dashboard queries
`vllm:gpu_cache_usage_perc` and falls back to `vllm:kv_cache_usage_perc` with
PromQL `or`, so a supported version should populate one branch. If both are
absent, check the vLLM version and its `/metrics` output. Do not add invented
metric names; see [metrics.md](metrics.md).

### Why is there no Triton p95 latency panel?

Triton exposes cumulative queue/compute duration counters, not an end-to-end
request latency histogram in the metric set used here. The dashboard therefore
shows average queue and compute time, and the p95 latency alert covers vLLM and
SGLang only. This is a known limitation, not a missing query.

### Why is the gateway p95 panel empty while average latency works?

The p95 panel assumes `pai_gateway_request_duration_seconds` is a Prometheus
histogram with `_bucket` series. If the gateway exposes a summary, only `_sum`
and `_count` exist, so the average panel works and p95 has no data. Either emit
histogram buckets in the gateway or treat p95 as unavailable; do not fabricate a
quantile from `_sum`/`_count`.

## Alerts

### Why are no alerts firing when a threshold is exceeded?

Check the rule expression and the `for` duration first:

```promql
ALERTS{alertstate=~"pending|firing"}
```

- A condition must remain true for the rule's `for` period (often 5-15 minutes).
- `scrape_interval` and `evaluation_interval` default to 15 seconds. A shorter
  test window may show only `pending`.
- The configured threshold may differ from the number you expected. Thresholds
  live under `spec.alerts` and are rendered into the rule expression.
- Some rules depend on optional series. For example, `GpuPowerAbnormal` needs
  `DCGM_FI_DEV_POWER_MGMT_LIMIT`; if the driver or GPU does not export it, the
  rule cannot evaluate.

Run `uv run gpu-observability validate --config CONFIG` and inspect the rendered
files under `prometheus/rules/`.

### Why did an alert fire but no notification arrive?

Alertmanager is in the `full` Compose profile. In the core profile Prometheus
still references `alertmanager:9093`, so notifications fail until you start the
full profile or provide your own Alertmanager. The bundled Alertmanager routes
to the `alert-sink` container, which logs webhook payloads to stdout; it does not
send email, chat, or pager messages.

```bash
docker compose --profile full up -d alertmanager alert-sink
docker compose logs -f alert-sink
```

Do not put prompts, API keys, or customer data in alert annotations.

### How should I tune a noisy alert?

Change the smallest relevant setting rather than disabling the rule:

- Increase `for` in a reviewed rule change when the condition is real but short.
- Raise `gpu_temperature_c` only within its safe range and after checking cooling.
- Adjust `gpu_memory_used_ratio`, `p95_latency_seconds`, or `queue_depth` to match
  the workload's service objective.
- Keep `GpuMemoryPressureHigh` as an earlier warning before
  `GpuMemoryExhausted`; the two thresholds describe opposite sides of the same
  framebuffer.

Every rule change needs the matching runbook anchor in
[alerts.md](alerts.md).

## Multi-node deployment

### Does each node need its own Prometheus?

No. Run one central Prometheus and one DCGM Exporter and node-exporter per GPU
node. The generated `file_sd` files tell the central Prometheus where to scrape.
A single Prometheus is appropriate for a small cluster; very large clusters may
need sharding, longer retention, or remote write, which are outside this
package's current scope.

### Which ports must be reachable?

From the monitoring host to each GPU node:

- DCGM Exporter: `9400/tcp` by default (`spec.nodes[].dcgm_port`)
- node-exporter: `9100/tcp` by default (`spec.nodes[].node_exporter_port`)
- inference metrics: the configured `address` and `metrics_path`
- gateway metrics: the configured `address` and `metrics_path`

The generated host bindings are loopback by default because the stack assumes a
trusted management network. Open only the exporter ports required by the central
Prometheus, and keep Prometheus/Grafana behind a firewall or authenticating
proxy. See [multi-node.md](multi-node.md) and [security.md](security.md).

### Why does an inference target not inherit its node's labels?

Inheritance matches the inference or gateway host against `spec.nodes[].address`
exactly (case-insensitive, with a trailing dot ignored). `10.0.0.11:8000` matches
a node address of `10.0.0.11`; `gpu-01.example.com:8000` does not match
`10.0.0.11`. IPv6 targets must bracket the literal, for example
`[2001:db8::5]:8000`. When in doubt, list the generated labels:

```bash
uv run gpu-observability targets --config examples/three-node.yaml --json
```

### Why do panels disagree after a node rename?

Dashboards group by the stable `node_id` label from the configuration, not by
the hostname reported by the exporter. Rename `node_id` only with the
understanding that historical series keep the old label. Hostname changes alone
should not affect accounting, but they do affect exact-address inheritance for
inference and gateway targets.

### Do clocks need to be synchronized?

Yes. Prometheus, Grafana, and every exporter should use NTP or an equivalent.
Skewed clocks produce gaps, misleading rates, and alerts that appear late or
never satisfy their `for` duration.

## Troubleshooting

### Why does `docker compose config` fail with `GRAFANA_ADMIN_PASSWORD`?

This is intentional. Compose uses
`${GRAFANA_ADMIN_PASSWORD:?GRAFANA_ADMIN_PASSWORD must be set}` so Grafana cannot
start with an empty or default password. For a syntax-only check, provide a
throwaway value:

```bash
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```

### Why are Loki and Tempo not running?

They are in the `full` Compose profile. The core profile starts Prometheus,
Grafana, DCGM Exporter, node-exporter, and the OTel Collector. If OTel log/trace
export is enabled while Loki/Tempo are absent, the collector reports export
errors and Prometheus metrics are unaffected. Start the full profile or disable
the unused pipelines.

### Why did my configuration fail validation with a path like `spec.nodes[0].address`?

Errors are normalized to a JSON path so nested list entries are easy to find.
Unknown keys are rejected at every level. Fix the named field; do not add a
permissive catch-all. Secrets are not accepted as configuration fields, so
`spec.grafana.admin_password` is intentionally an error.

### Why is `examples/generated` different after I changed a dashboard?

`examples/generated` is deterministic renderer output and is covered by a
staleness test. Edit the source in `src/` or the YAML example, then regenerate:

```bash
uv run gpu-observability render \
  --config examples/three-node.yaml \
  --output examples/generated
```

Do not hand-edit generated JSON or YAML.

### Why do tests skip `promtool` or Compose checks?

`promtool` and Docker Compose are optional. The default suite skips the full
PromQL rule check when `promtool` is absent and skips Compose syntax validation
when the Compose plugin is unavailable. A skipped check is not a passed check;
install the tool or state the limitation in a pull request.

### Why do I see no prompts or request text in any dashboard?

The stack intentionally observes counts, latencies, tokens, cache, and hardware
state, not request or response bodies. Those values are sensitive and are not
exported by the supported metric contracts. Do not add prompt text as a metric
label; it creates both privacy and cardinality problems.
