# Configuration

The configuration is YAML with the shared `pai/v1` envelope. Validation is
implemented by Pydantic models in `src/gpu_inference_observability/models.py`.
Unknown keys are rejected at every level, including nested service settings.

```yaml
apiVersion: pai/v1
kind: ObservabilityStack
metadata:
  name: private-ai
spec: {}
```

## Precedence and interpolation

- CLI flags override environment variables where both apply (for example
  `query --url` overrides `PROMETHEUS_URL`, which overrides
  `spec.prometheus.external_url`).
- Configuration values come from the YAML file. Built-in defaults fill omitted
  fields.
- `${VAR}` and `${VAR:-default}` are expanded before YAML parsing. An unset
  variable with no default is a validation error naming the variable.
- `${VAR:-default}` uses the default when the variable is unset or empty.
- Secrets are not valid configuration fields. In particular,
  `spec.grafana.admin_password` is rejected as an unknown key. Grafana's password
  is supplied only through `GRAFANA_ADMIN_PASSWORD` when Compose runs.

## Full example

```yaml
apiVersion: pai/v1
kind: ObservabilityStack
metadata:
  name: private-ai
spec:
  prometheus:
    retention: 15d
    scrape_interval: 15s
    evaluation_interval: 15s
    external_url: http://localhost:9090
    remote_write_url: https://remote-write.example.internal/api/v1/write
  grafana:
    port: 3000
    admin_user: admin
    dashboards:
      - gpu-hardware
      - server-health
      - inference-performance
      - model-metrics
      - gateway-performance
      - infrastructure-overview
  nodes:
    - node_id: gpu-01
      address: 10.0.0.11
      labels:
        site: dc1
        gpu_model: rtx-pro-6000-blackwell
      dcgm_port: 9400
      node_exporter_port: 9100
  inference:
    - name: vllm-main
      engine: vllm
      address: 10.0.0.11:8000
      metrics_path: /metrics
    - name: sglang-main
      engine: sglang
      address: 10.0.0.12:30000
      metrics_path: /metrics
    - name: triton-main
      engine: triton
      address: 10.0.0.13:8002
      metrics_path: /metrics
  gateway:
    - name: private-gateway
      address: 10.0.0.10:8080
      metrics_path: /metrics
  alerts:
    gpu_temperature_c: 85
    gpu_memory_free_ratio: 0.05
    gpu_memory_used_ratio: 0.90
    gpu_power_ratio: 1.1
    request_failure_ratio: 0.05
    p95_latency_seconds: 30
    disk_free_ratio: 0.10
    queue_depth: 32
  otel:
    enabled: true
    otlp_http_port: 4318
    otlp_grpc_port: 4317
    metrics_port: 8889
    telemetry_port: 8888
    logs_enabled: true
    traces_enabled: true
    memory_limit_mib: 512
```

## Top-level fields

| Field | Required | Rules |
|---|---|---|
| `apiVersion` | yes | Exact literal `pai/v1` |
| `kind` | yes | Exact literal `ObservabilityStack` |
| `metadata.name` | yes | Lowercase slug `^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$`, used in the Compose project name and external label |
| `spec` | yes | Mapping described below |

No other top-level keys are accepted.

## `spec.prometheus`

| Field | Default | Rules |
|---|---|---|
| `retention` | `15d` | Prometheus duration (`ms`, `s`, `m`, `h`, `d`, `w`, `y`); must be > 0 |
| `scrape_interval` | `15s` | Prometheus duration, at least `1s` |
| `evaluation_interval` | `15s` | Prometheus duration, at least `1s` |
| `external_url` | `http://localhost:9090` | `http(s)` URL; no credentials, query, or fragment |
| `remote_write_url` | unset | Optional `http(s)` URL; no credentials, query, or fragment |

Retention is passed as `--storage.tsdb.retention.time`. Remote write is emitted
only when configured. Authenticated remote write is not generated because this
package will not write credentials to source files; use an internal trusted
endpoint or extend the Prometheus configuration with a secret file mount after
review.

## `spec.grafana`

| Field | Default | Rules |
|---|---|---|
| `port` | `3000` | 1-65535; must not collide with fixed host ports 9090, 9400, 9100, 3100, 3200, 9093 |
| `admin_user` | `admin` | `^[A-Za-z0-9._-]{1,64}$`; this is a username, not a password |
| `dashboards` | all six IDs | Non-empty, no duplicates; each must be a known ID |

Known IDs: `gpu-hardware`, `server-health`, `inference-performance`,
`model-metrics`, `gateway-performance`, `infrastructure-overview`.

The admin password is **never** a configuration field. Compose requires
`GRAFANA_ADMIN_PASSWORD` via `${GRAFANA_ADMIN_PASSWORD:?...}`. Anonymous access
is disabled, sign-up is disabled, and the default home dashboard is
`infrastructure-overview` when selected.

## `spec.nodes`

At least one node is required.

| Field | Default | Rules |
|---|---|---|
| `node_id` | required | Lowercase slug, unique |
| `address` | required | Bare IPv4, IPv6, or hostname; no scheme, port, path, or credentials; unique (case-insensitive) |
| `labels` | `{}` | Lowercase snake_case keys, max 32 chars; values 1-128 chars on one line; reserved keys rejected |
| `dcgm_port` | `9400` | 1-65535; must differ from `node_exporter_port` |
| `node_exporter_port` | `9100` | 1-65535 |

Reserved label keys: `job`, `instance`, `node_id`, `inference`, `engine`,
`gateway_name`, and anything beginning with `__`. `node_id` is added
automatically to every node target. Custom labels are copied to DCGM,
node-exporter, and matching inference/gateway targets.

The node `address` must not include a port; ports are separate fields. IPv6
targets are bracketed automatically (`[2001:db8::5]:9400`).

## `spec.inference` and `spec.gateway`

Both are lists; either can be empty, though dashboards and alerts stay empty for
that category.

Inference fields:

| Field | Required | Rules |
|---|---|---|
| `name` | yes | Lowercase slug with `_`/`-`; unique; used in job and target file names |
| `engine` | yes | One of `vllm`, `sglang`, `triton` |
| `address` | yes | `host:port` or `[ipv6]:port`; no scheme/path/credentials |
| `metrics_path` | no (`/metrics`) | Starts with `/`, no whitespace/query/fragment, no `..`, max 256 chars |

Gateway fields are `name`, `address`, and `metrics_path` with the same rules.
Duplicate names and duplicate `(address, metrics_path)` pairs are rejected
within each list.

When an inference or gateway host exactly matches a node `address`, the target
inherits that node's `node_id` and custom labels. This lets dashboard panels
correlate inference metrics with a GPU node without guessing.

## `spec.alerts`

All values are templated into Prometheus rule expressions. Unsafe ranges are
rejected so a typo cannot silently disable a critical alert.

| Field | Default | Allowed range | Meaning |
|---|---|---|---|
| `gpu_temperature_c` | `85` | 50-100 | GPU temperature alert threshold in Celsius |
| `gpu_memory_free_ratio` | `0.05` | 0.01-0.50 | Free framebuffer fraction below which to alert |
| `gpu_memory_used_ratio` | `0.90` | 0.50-0.99 | Used framebuffer fraction above which to alert (sustained pressure) |
| `gpu_power_ratio` | `1.1` | 1.0-2.0 | Power draw divided by configured limit |
| `request_failure_ratio` | `0.05` | 0.001-0.50 | Failed request fraction |
| `p95_latency_seconds` | `30` | 0.1-600 | p95 end-to-end latency threshold |
| `disk_free_ratio` | `0.10` | 0.01-0.50 | Filesystem free fraction |
| `queue_depth` | `32` | 1-10000 | Waiting/queued requests |

`queue_depth` is an optional extension used by the queue-depth rule. The other
fields follow the shared brief.

`gpu_memory_used_ratio` drives `GpuMemoryPressureHigh` and the **GPU memory
pressure** panel thresholds. `gpu_memory_free_ratio` drives
`GpuMemoryExhausted`; keep the used threshold below `1 - gpu_memory_free_ratio`
so pressure warns before exhaustion.

## `spec.otel`

| Field | Default | Rules |
|---|---|---|
| `enabled` | `true` | If false, no collector service/config and no OTel scrape jobs |
| `otlp_http_port` | `4318` | 1-65535, distinct from other OTel ports; must not collide with fixed host ports or Grafana |
| `otlp_grpc_port` | `4317` | Same |
| `metrics_port` | `8889` | Application metrics exported by the collector's Prometheus exporter |
| `telemetry_port` | `8888` | Collector internal telemetry (pull reader) |
| `logs_enabled` | `true` | Adds the `otlphttp/loki` exporter and logs pipeline |
| `traces_enabled` | `true` | Adds the `otlp/tempo` exporter and traces pipeline |
| `memory_limit_mib` | `512` | 64-8192; collector memory limiter limit |

The collector listens on OTLP gRPC/HTTP for all signals. Metrics are exposed on
`metrics_port` for Prometheus. Logs go to Loki's native OTLP endpoint
`http://loki:3100/otlp`; traces go to Tempo at `tempo:4317` with insecure gRPC
inside the Compose network.

If `logs_enabled` is false, no Loki service is rendered. If `traces_enabled` is
false, no Tempo service is rendered. The corresponding Grafana datasources are
also omitted.

## Validation and errors

```bash
gpu-observability validate --config CONFIG
gpu-observability validate --config CONFIG --json
```

Human output lists each issue as `path: message`. JSON output has this shape:

```json
{
  "valid": false,
  "config": "examples/private-ai.yaml",
  "errors": [
    {
      "path": "spec.nodes[0].address",
      "type": "value_error",
      "message": "node address must be a bare hostname or IP address, not a URL or path"
    }
  ]
}
```

Pydantic errors are normalized; original input values are not echoed, so a
mistyped secret-like value is not printed by the validator.

## Ports and collision checks

The model rejects:

- Grafana or OTel ports that collide with fixed host ports (Prometheus 9090,
  DCGM 9400, node-exporter 9100, Loki 3100, Tempo 3200, Alertmanager 9093).
- Duplicate OTel ports.
- A node's DCGM and node-exporter ports being identical.
- Duplicate node IDs or addresses.
- Duplicate dashboard IDs, inference names, gateway names, and endpoint/path
  pairs.

These checks prevent ambiguous Compose port mappings before Docker is involved.

## Multi-node patterns

A central monitoring host typically has a configuration like:

```yaml
nodes:
  - node_id: gpu-01
    address: 10.0.0.11
    labels: {site: dc1, gpu_model: h100-sxm}
  - node_id: gpu-02
    address: 10.0.0.12
    labels: {site: dc1, gpu_model: h100-sxm}
  - node_id: gpu-03
    address: 10.0.0.13
    labels: {site: dc2, gpu_model: h200}
```

Rendering creates `dcgm-exporter.json` and `node-exporter.json` with one target
group per node and copies labels. Prometheus reloads file_sd files every 30s.
See [multi-node.md](multi-node.md).

## Minimal valid configuration

```yaml
apiVersion: pai/v1
kind: ObservabilityStack
metadata:
  name: minimal
spec:
  nodes:
    - node_id: gpu-01
      address: 10.0.0.11
```

Defaults fill the rest. This still renders all six dashboards, the core stack,
and platform/inference/gateway rules; rules for absent targets simply have no
series.