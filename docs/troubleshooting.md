# Troubleshooting

For dashboard, alert, and multi-node questions, start with
[faq.md](faq.md). The sections below cover command and deployment failures.

## The CLI cannot find the package

Run from the repository root and use the project environment:

```bash
uv venv
uv pip install -e '.[dev]'
uv run gpu-observability version
```

If you installed with `pip`, verify the console script is on `PATH`:
`python -m gpu_inference_observability version`.

## `docker compose config` fails with GRAFANA_ADMIN_PASSWORD

This is intentional. The generated Compose file uses
`${GRAFANA_ADMIN_PASSWORD:?GRAFANA_ADMIN_PASSWORD must be set}` so the stack
cannot start Grafana with an empty/default password. For a syntax-only check:

```bash
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```

For a real start, export a strong password in the same shell or `.env` used by
Compose. `gpu-observability up` checks this before prompting.

## `up` says Docker is unavailable

- Install Docker Engine and the Compose v2 plugin.
- `docker compose version` must work without `sudo`.
- `gpu-observability up --dry-run` works without Docker; it only prints the
  command.
- The CLI's `up` checks the plugin, not a running daemon. If the plugin is present
  but the daemon is down, Compose itself fails with a connection error.

## DCGM Exporter fails to start

Symptoms: container restart loop, `nvidia-container-cli` errors, or
`failed to initialize NVML`.

Check:

```bash
nvidia-smi
docker info | grep -i -A4 nvidia
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu22.04 nvidia-smi
```

The last command pulls an image; run it manually only on the node, never in CI.
Common causes:

- NVIDIA Container Toolkit not configured/restarted.
- Driver too old for the DCGM/Exporter image.
- The Compose service is on a CPU-only host. Do not start `dcgm-exporter` there.
- SELinux/AppArmor or device cgroup restrictions.
- A custom counters file contains a field unsupported by the installed DCGM
  version. Check exporter logs; the generated file targets DCGM 4.6.1/Exporter
  4.8.4.

## GPU panels are empty

1. `gpu-observability targets` shows the expected node addresses.
2. From the monitoring host, `curl http://<node>:9400/metrics` returns
   `DCGM_FI_DEV_GPU_UTIL`.
3. Prometheus **Status → Targets** shows `dcgm-exporter` targets up.
4. The PromQL query `DCGM_FI_DEV_GPU_UTIL` returns series in Prometheus.
5. The dashboard `node` variable has values and is not filtering them out.
6. The exporter version is 4.8.x. 4.9.0 renamed fields and units.

If only specific panels are empty, they may be hardware-dependent: fan speed,
power limit, memory temperature, NVLink, or XID fields.

## No inference data

- Confirm the runtime serves `/metrics` at the configured `metrics_path`.
- Check job labels: `inference-<name>` and `instance` should appear in Prometheus.
- vLLM metric names changed across versions. Current vLLM uses
  `vllm:kv_cache_usage_perc`; older versions use `vllm:gpu_cache_usage_perc`.
  The dashboards query both.
- vLLM counters are exposed with `_total` suffixes even though the Python
  definitions omit them (`vllm:prompt_tokens_total`, etc.).
- SGLang labels include `model_name`, `engine_type`, and rank labels. Panels
  aggregate by instance/model.
- Triton metrics require `--allow-metrics` (default true in standard builds) and
  the metrics port. The generated Triton target inherits the node labels only if
  the address matches a configured node.

## Triton p95 panel/alert is empty

Expected. Triton does not expose an end-to-end latency histogram in the selected
metric set. The dashboard shows average queue/compute time derived from
cumulative microsecond counters. There is deliberately no Triton p95 alert.

## Gateway p95 panel/alert is empty

The generated p95 panel assumes `pai_gateway_request_duration_seconds` is a
histogram with `_bucket`. If the gateway exposes a summary, only `_sum`/`_count`
exist. The average latency panel still works. Either fix the gateway
instrumentation or add a summary-compatible average alert after review. Do not
fabricate a quantile from a summary.

## All dashboards show "No data"

- Verify Prometheus targets are up.
- Verify Grafana's Prometheus datasource URL is `http://prometheus:9090` (the
  generated provisioning uses the Compose service name).
- Check the dashboard `node`/`instance` variables; All expands to `.*`.
- A dashboard with a `model_name` filter and a vLLM-only variable on a
  SGLang-only dataset still uses All `.*` and matches missing labels, but check
  the actual label names in Prometheus.
- Prometheus may be running with an empty/mis-mounted config. Check
  `prometheus_config_last_reload_successful` and its logs.

## Grafana does not show the dashboards

- Check `docker compose logs grafana` for provisioning errors.
- Verify the mounted path `/var/lib/grafana/dashboards` contains the six JSON
  files.
- Grafana provisioning is read-only; edit the generator, not the UI.
- If the dashboard JSON is invalid, Grafana logs the file and skips it. Run
  `pytest tests/unit/test_dashboards.py` locally.
- Check the folder **Private AI**.

## Prometheus config reload failed

```
promtool check config /etc/prometheus/prometheus.yml
promtool check rules /etc/prometheus/rules/*.yml
```

Inside the container, `promtool` is available in the Prometheus image. If you
extended mounts or added a rule file, a syntax error can leave Prometheus running
the previous config. The alert `PrometheusConfigReloadFailed` fires after 10m.

## `promtool` is not installed locally

The test suite skips the full rule check and uses a conservative structural
parser. This is not equivalent to `promtool`. To run full validation:

- Install Prometheus tools from a trusted package source, or use the Prometheus
  container's `promtool` without starting the service, or
- Run `promtool check rules examples/generated/prometheus/rules/*.yml` on a host
  where `promtool` is available.

Do not claim full validation when only the structural parser ran.

## Loki/Tempo errors in core mode

The OTel Collector has logs/traces pipelines by default, but Loki and Tempo are
full-profile services. In core mode the collector retries and logs export
errors. This is expected. Either:

- Use `--profile full` / `docker compose --profile full up -d`, or
- Set `spec.otel.logs_enabled: false` and/or `traces_enabled: false` and
  re-render.

## Alertmanager does not deliver alerts

- Alertmanager is full-profile. Check `docker compose ps alertmanager`.
- The default receiver is the internal `alert-sink`; check its logs:
  `docker compose logs alert-sink`.
- Alertmanager queues and retries if the sink is down. It does not silently
  discard, but repeated failures appear in its logs.
- Check Prometheus `alerting` config points at `alertmanager:9093`.
- Check the rule is firing (`ALERTS{alertstate="firing"}`).
- The sink logs payloads; do not put secrets in alert labels/annotations.

## `status` reports `unknown`

Docker Compose cannot contact the daemon, or the generated Compose file is
missing. `status` still renders the stack to a local directory; it does not
start it. Check `docker info` and `docker compose version`. The `message` field
contains the Compose error.

## Query command fails

- Pass `--url` or set `PROMETHEUS_URL` to an API-reachable URL.
- The URL must be `http` or `https` without embedded credentials, query, or
  fragment.
- A non-200 response exits 1; the error includes up to 300 characters of the
  response.
- Prometheus may be bound to `127.0.0.1` on the monitoring host. From another
  host, use a port-forward or a reverse proxy; do not expose Prometheus without
  authentication.

## Port already in use

The generated host ports are loopback by default, but they can still conflict
with a local Prometheus/Grafana. Change `spec.grafana.port` for Grafana, or stop
the conflicting service. DCGM/node-exporter/OTLP/Loki/Tempo/Alertmanager ports
are fixed by the stack; the validator rejects Grafana/OTel collisions with those
fixed ports. If a non-configured service occupies 9090, Compose will fail at
startup; inspect `docker compose ps` and host listeners.

## Paths with spaces fail in Compose

The CLI passes paths as argument arrays, not shell strings, so `up`/`down`
handle spaces. If you copy commands manually, quote paths:
`docker compose -f "/path/with space/compose.yaml" config`. Generated mounts are
relative and do not embed absolute host paths.

## Resetting the stack

```bash
gpu-observability down --config CONFIG --yes   # keeps volumes
# inspect named volumes before deleting data
docker volume ls | grep pai-obs
```

Do not use `down -v` casually; it deletes Prometheus TSDB, Grafana state, Loki
chunks, Tempo blocks, and Alertmanager state.