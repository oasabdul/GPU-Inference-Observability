# GPU Inference Observability

A deployable observability package for private NVIDIA GPU inference infrastructure. It
integrates DCGM Exporter, Prometheus, Grafana, Node Exporter, the OpenTelemetry
Collector, Loki, Tempo, and Alertmanager into one validated configuration and one
Compose stack. It does not reimplement Prometheus or Grafana.

- Python package: `gpu_inference_observability`
- CLI: `gpu-observability`
- Version: `0.1.0`
- Python: `>=3.11`

## Overview

The package turns a small `ObservabilityStack` YAML document into a complete,
pinned Compose stack: Prometheus scrape and rule files, multi-node `file_sd`
targets, Grafana datasource/dashboard provisioning, six dashboards, alert rules,
OTel Collector/Loki/Tempo/Alertmanager configuration, and a deterministic demo.
It is designed for a central monitoring host that scrapes DCGM Exporters and
inference runtimes running on many GPU nodes.

The stack never contains a default Grafana password. Grafana's admin password is
required from `GRAFANA_ADMIN_PASSWORD` at Compose runtime. Prometheus, Grafana,
Alertmanager, Loki, Tempo, and OTLP endpoints bind to loopback by default.

## Features

- Strict `apiVersion: pai/v1`, `kind: ObservabilityStack` validation with unknown
  key rejection, duplicate detection, port/address checks, and unsafe alert
  threshold bounds.
- Prometheus configuration with `file_sd` targets for DCGM, node-exporter,
  vLLM, SGLang, Triton, and gateway metrics.
- Six provisioned Grafana dashboards with real upstream metric names and
  `node`, `gpu`, `model`, and `instance` template variables.
- Prometheus alert rules with severity labels, runbook URLs, and thresholds
  templated from configuration.
- OTel Collector OTLP HTTP/gRPC receivers, Prometheus exporter, optional Loki
  and Tempo exporters.
- Core and full Compose profiles. Loki, Tempo, Alertmanager, and a logging
  webhook sink are full-profile services.
- Deterministic `gpu-observability demo` that works without a GPU or Docker.
- Connector-aware PromQL that tolerates absent metrics and version-dependent
  names.

## Architecture

```mermaid
flowchart LR
  subgraph Nodes
    D[DCGM Exporter :9400]
    N[node-exporter :9100]
    V[vLLM /metrics]
    S[SGLang /metrics]
    T[Triton :8002/metrics]
  end
  subgraph Gateway
    G[Private gateway /metrics]
  end
  subgraph Monitoring
    P[Prometheus :9090]
    A[Alertmanager :9093]
    SINK[alert-sink :9099]
    GRAF[Grafana :3000]
    O[OTel Collector :4317/:4318]
    L[Loki :3100]
    TMP[Tempo :3200]
  end
  D -->|file_sd scrape| P
  N -->|file_sd scrape| P
  V --> P
  S --> P
  T --> P
  G --> P
  O -->|prometheus exporter| P
  P -->|rules| A
  A -->|webhook| SINK
  P --> GRAF
  O -->|OTLP logs| L
  O -->|OTLP traces| TMP
  L --> GRAF
  TMP --> GRAF
```

See [docs/architecture.md](docs/architecture.md) for data flows, ports, profiles,
and central-monitoring design.

## Quick start

```bash
# Install in a local development environment
uv venv
uv pip install -e '.[dev]'

# Validate and render a three-node example without Docker or a GPU
uv run gpu-observability validate --config examples/three-node.yaml
uv run gpu-observability render --config examples/three-node.yaml --output /tmp/observability

# Inspect the six-dashboard demo, including Compose syntax validation when available
uv run gpu-observability demo
```

Start the core stack:

```bash
export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)"
uv run gpu-observability up --config examples/three-node.yaml --profile core
```

Start everything, including Loki, Tempo, Alertmanager, and the logging sink:

```bash
uv run gpu-observability up --config examples/three-node.yaml --profile full
```

`up` renders the stack to `.gpu-observability/<name>` by default, asks for
confirmation, and runs `docker compose up -d`. `--dry-run` prints the command
without changing state. `down` stops containers and keeps named volumes.

A generated stack is checked into [examples/generated](examples/generated) for
review. Render it yourself rather than editing it.

## Installation

Requirements:

- Python 3.11, 3.12, or 3.13 for the CLI.
- Docker Engine with the Compose plugin for deployment.
- Linux hosts for node-exporter host mounts and NVIDIA GPU metrics.
- NVIDIA driver and NVIDIA Container Toolkit for DCGM Exporter.
- Network access from the monitoring host to each exporter port.

Install the package:

```bash
python -m pip install .
# or, for development:
uv venv && uv pip install -e '.[dev]'
```

The CLI does not require a GPU for `validate`, `render`, `targets`, `demo`, or
the default unit tests. `up` requires Docker and explicit confirmation.

See [docs/installation.md](docs/installation.md).

## Configuration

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
  inference:
    - name: vllm-main
      engine: vllm
      address: 10.0.0.11:8000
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
  otel:
    enabled: true
    otlp_http_port: 4318
    otlp_grpc_port: 4317
```

`${VAR}` and `${VAR:-default}` interpolation is supported in the YAML file.
Unknown keys are rejected. Secrets are never valid configuration fields; provide
the Grafana password only through the environment at Compose runtime. The full
schema, defaults, bounds, and examples are in
[docs/configuration.md](docs/configuration.md).

## Usage

```text
gpu-observability validate --config CONFIG [--json]
gpu-observability render --config CONFIG --output DIR [--json]
gpu-observability up --config CONFIG [--dry-run] [--profile core|full] [--yes]
gpu-observability down --config CONFIG [--dry-run] [--yes]
gpu-observability status --config CONFIG [--json]
gpu-observability targets --config CONFIG [--json]
gpu-observability query --config CONFIG --query PROMQL [--json]
gpu-observability demo
gpu-observability version
```

Examples:

```bash
uv run gpu-observability targets --config examples/three-node.yaml --json | jq '.counts'
uv run gpu-observability query --config examples/three-node.yaml \
  --query 'sum(up)' --url http://localhost:9090
```

`query` uses the `PROMETHEUS_URL` environment variable when `--url` is absent,
then the configured `spec.prometheus.external_url`. See
[docs/usage.md](docs/usage.md).

## Integration

This repository is one component of the private AI infrastructure collection:

- `gpu-node-bootstrap` prepares NVIDIA drivers, Docker, and DCGM Exporter on nodes.
- `inference-runtime-manager` exposes vLLM/SGLang/Triton metrics at `/metrics`.
- `private-inference-gateway` exposes `pai_gateway_*` metrics and upstream health.
- `inference-usage-metering` exports its own `/metrics`; add it as an inference-like
  or gateway-like target only if it exposes the expected metric prefixes.
- `inference-security` terminates TLS and fronts Grafana/Prometheus; this stack
  keeps UI ports on loopback.

Cross-repository contracts are documented in
[../INTEGRATION.md](../INTEGRATION.md). This package uses the shared metric
prefix `pai_` for custom metrics and retains upstream metric names unchanged.

## Dashboards and alerts

Dashboards are provisioned as code and validated by JSON Schema:

1. **GPU hardware** — utilization, framebuffer and memory pressure, temperature,
   power, clocks, fan, XID, PCIe replays, NVLink bandwidth.
2. **Server health** — CPU, load, memory, filesystems, disk I/O, network,
   uptime, read-only filesystems.
3. **Inference performance** — running/queued requests, token rates, request
   success/failure, p50/p95 e2e latency, TTFT, ITL, cache usage.
4. **Model-level metrics** — per-model token rates, cache usage, request counts,
   latency, and Triton model metrics.
5. **Gateway performance** — request rate, error ratio, p95/average latency,
   active/streaming requests, upstream health.
6. **Infrastructure overview** — target count, GPU count/utilization, capacity,
   disk pressure, firing alerts.

Alert rules cover DCGM/node exporter down, GPU temperature, framebuffer
pressure and exhaustion, XID errors, abnormal power, disk exhaustion, inference
runtime down, high p95 latency, queue depth, Triton failures, gateway
failures/latency/upstream health, and Prometheus/OTel platform failures. See
[docs/dashboards.md](docs/dashboards.md) and [docs/alerts.md](docs/alerts.md).

## Multi-node monitoring

Each configured node produces a DCGM target at `<address>:<dcgm_port>` and a
node-exporter target at `<address>:<node_exporter_port>`, with `node_id` and
custom labels. Inference and gateway targets inherit the matching node's labels
when their host matches a node address. A central Prometheus can therefore
scrape many nodes; DCGM Exporter runs once per GPU node. See
[docs/multi-node.md](docs/multi-node.md) for firewall, TLS, and security notes.

## Testing

```bash
uv venv
uv pip install -e '.[dev]'
uv run ruff check .
uv run pytest -m "not integration and not gpu" -q
uv run gpu-observability demo
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```

Tests validate YAML/JSON, dashboard structure, alert rules, rendering,
multi-node targets, the demo, and Compose syntax when Docker Compose is
available. They do not require a GPU or a running Docker daemon. GPU and
integration tests are skipped by default. See [docs/testing.md](docs/testing.md).

## Troubleshooting

Common issues:

- **Grafana refuses to start**: `GRAFANA_ADMIN_PASSWORD` is unset. Generate a
  strong value and export it in the same shell that runs Compose.
- **DCGM container fails**: the NVIDIA Container Toolkit is not configured, or
  no GPU is visible. A CPU-only host cannot run the local `dcgm-exporter`
  service, but `docker compose config`, `demo`, and dashboards still work.
- **No GPU panels**: Prometheus cannot reach the configured node addresses or
  the node exporters. Check `gpu-observability targets` and Prometheus targets.
- **No inference data**: verify `metrics_path`, the engine version, and metric
  names. vLLM renamed `gpu_cache_usage_perc` to `kv_cache_usage_perc`; the
  dashboards query both.
- **Loki/Tempo not running**: they are in the `full` profile. Use
  `--profile full`, or expect collector export errors in core mode.
- **`docker compose config` fails**: Compose enforces the required password even
  for syntax validation. Supply a throwaway value.

More detail in [docs/troubleshooting.md](docs/troubleshooting.md) and the
[dashboard, alert, and multi-node FAQ](docs/faq.md).

## Security

- No default passwords or committed secrets. Grafana's password is required from
  the environment with a `:?` Compose guard.
- Host ports bind to `127.0.0.1` by default. Exporter ports are opt-in exposure.
- Containers run as non-root where upstream images permit; the alert sink runs
  as UID/GID 65534 with a read-only filesystem.
- TLS, authentication, and authorization for Grafana/Prometheus/Loki/Tempo are
  intentionally delegated to a reverse proxy or the security repository. This
  stack is not a substitute for network isolation.
- Prometheus is configured without remote-write credentials. Add a trusted
  internal remote-write endpoint or extend the config; never commit secrets.

Read [SECURITY.md](SECURITY.md) and [docs/security.md](docs/security.md).

## Pinned images

Selected on 2026-11-28. Docker Hub tags were checked directly; the DCGM tag is the upstream 4.8.4 Helm default (`4.6.1-4.8.4-distroless`).

| Service | Image |
|---|---|
| Prometheus | `prom/prometheus:v3.16.0` |
| Grafana | `grafana/grafana:13.3.2` |
| DCGM Exporter | `nvcr.io/nvidia/k8s/dcgm-exporter:4.6.1-4.8.4-distroless` |
| node-exporter | `prom/node-exporter:v1.13.1` |
| OTel Collector Contrib | `otel/opentelemetry-collector-contrib:0.166.0` |
| Loki | `grafana/loki:3.7.11` |
| Tempo | `grafana/tempo:3.1.1` |
| Alertmanager | `prom/alertmanager:v0.35.1` |
| Alert sink | `python:3.12.16-alpine3.24` |

DCGM Exporter **4.9.0** is the newest release, but it renames default metrics
and changes units. This package pins **4.8.4** (`4.6.1-4.8.4-distroless`) so the
required classic metric names remain correct. 4.9.0 migration is a documented
future change.

## Known limitations

- DCGM Exporter is Linux/NVIDIA only. CPU-only development uses config/render/
  demo validation, not live GPU series.
- Triton does not expose an end-to-end latency histogram in the selected
  metrics, so p95 alerting covers vLLM and SGLang; Triton panels show average
  queue/compute time.
- The gateway p95 panel and alert assume `pai_gateway_request_duration_seconds`
  is a Prometheus histogram. If it is a summary, those panels stay empty; the
  average latency panel still works from `_sum`/`_count`.
- `DCGM_FI_DEV_FAN_SPEED` and `DCGM_FI_DEV_POWER_MGMT_LIMIT` are requested in
  the generated collector file but are absent on hardware/drivers that do not
  expose them. Unsupported series are skipped.
- `promtool` is optional. Tests run full rule validation when it is installed and
  otherwise use a conservative PromQL structural check; this is not equivalent.
- No TLS, SSO, or multi-tenant isolation is implemented in this stack.
- Remote-write is URL-only in generated configuration; authenticated remote-write
  requires a vetted extension or secret-file mount.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run lint and unit tests before opening a
change. Do not commit generated secrets or edit `examples/generated` by hand.
Near-term plans and explicit non-goals are listed in [docs/roadmap.md](docs/roadmap.md).

## Licence

Apache License 2.0. See [LICENSE](LICENSE).