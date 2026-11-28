# Architecture

## Goals

This package is the observability layer of the private AI infrastructure
collection. It composes upstream services; it does not implement a metrics
store, a dashboard product, a GPU collector, or an alerting engine.

It must answer four operational questions without requiring GPU access from the
control plane:

1. Are the GPU nodes and their exporters healthy?
2. Is each inference runtime serving, queueing, and meeting latency targets?
3. Is the gateway routing successfully and how are its upstreams behaving?
4. Are the monitoring components themselves alive and correctly configured?

## Components

| Component | Image | Role | Profile |
|---|---|---|---|
| Prometheus | `prom/prometheus:v3.16.0` | Scrape, rule evaluation, PromQL API | core |
| Grafana | `grafana/grafana:13.3.2` | Dashboards and datasources | core |
| DCGM Exporter | `nvcr.io/nvidia/k8s/dcgm-exporter:4.6.1-4.8.4-distroless` | NVIDIA GPU telemetry | core |
| node-exporter | `prom/node-exporter:v1.13.1` | Host CPU, memory, filesystem, disk, network | core |
| OTel Collector Contrib | `otel/opentelemetry-collector-contrib:0.166.0` | OTLP receivers, Prometheus exporter, Loki/Tempo fan-out | core |
| Loki | `grafana/loki:3.7.11` | Logs | full |
| Tempo | `grafana/tempo:3.1.1` | Traces | full |
| Alertmanager | `prom/alertmanager:v0.35.1` | Route alerts | full |
| alert-sink | `python:3.12.16-alpine3.24` | Local webhook receiver that logs alerts to stdout | full |

## Data flows

```mermaid
flowchart LR
  subgraph GPU node
    GPU[GPU] --> DCGM[DCGM Exporter]
    HOST[Host] --> NE[node-exporter]
    VLLM[vLLM] --> M1[/metrics]
    RUNTIME[vLLM / SGLang / Triton] --> M2[/metrics]
  end
  subgraph Control plane
    P[Prometheus]
    G[Grafana]
    AM[Alertmanager]
    SINK[alert-sink]
    O[OTel Collector]
    L[Loki]
    T[Tempo]
  end
  DCGM -->|scrape 9400| P
  NE -->|scrape 9100| P
  M1 -->|scrape| P
  M2 -->|scrape| P
  P -->|evaluate rules| P
  P -->|alerts| AM
  AM -->|webhook| SINK
  P -->|PromQL| G
  O -->|Prometheus exporter 8889| P
  O -->|OTLP HTTP| L
  O -->|OTLP gRPC| T
  L --> G
  T --> G
```

Prometheus scrapes metrics; it is not an OTLP receiver. OTel metrics that need
to be queryable are exposed through the collector's Prometheus exporter and
scraped by Prometheus. Logs and traces are stored in Loki/Tempo and queried by
Grafana.

## Configuration flow

```text
YAML + ${ENV} interpolation
  -> Pydantic ObservabilityStack model
  -> generator modules
     -> Prometheus config + rule files + file_sd JSON
     -> Grafana datasources + provider + six dashboard JSON files
     -> Compose document with pinned images and profiles
     -> OTel/Loki/Tempo/Alertmanager configs
     -> DCGM collector CSV and alert-sink source
  -> deterministic render directory
```

The demo uses the same path as production rendering. No separate "demo mode"
dashboards or fake metrics exist.

## Ports

Container-internal ports:

| Service | Internal | Host default |
|---|---|---|
| Prometheus | 9090 | 127.0.0.1:9090 |
| Grafana | 3000 | 127.0.0.1:3000 (configurable) |
| DCGM Exporter | 9400 | 127.0.0.1:9400 |
| node-exporter | 9100 | 127.0.0.1:9100 |
| OTel OTLP HTTP | 4318 | 127.0.0.1:4318 |
| OTel OTLP gRPC | 4317 | 127.0.0.1:4317 |
| OTel telemetry | 8888 | not published |
| OTel Prometheus exporter | 8889 | not published |
| Loki | 3100 | 127.0.0.1:3100 (full) |
| Tempo | 3200 | 127.0.0.1:3200 (full) |
| Alertmanager | 9093 | 127.0.0.1:9093 (full) |
| alert-sink | 9099 | not published |
| Tempo OTLP | 4317 | not published |

Prometheus scrapes `otel-collector:8888` for collector internal metrics and
`otel-collector:8889` for application metrics exported through OTLP.

## Central multi-node monitoring

In the recommended topology:

- The monitoring host runs Prometheus, Grafana, OTel, and (optionally) Loki,
  Tempo, and Alertmanager.
- Each GPU node runs its own DCGM Exporter and node-exporter, plus the
  inference runtime and gateway.
- Prometheus is configured with one `file_sd` target file per exporter family.
  Targets carry `node_id` and node labels.
- One Prometheus can scrape hundreds of nodes; DCGM is not centralized into a
  single GPU collector.
- The monitoring stack does not need a GPU. The local `dcgm-exporter` service is
  useful when the monitoring host is also a GPU node; on a CPU-only host it is
  expected to fail and should not be started.

See [multi-node.md](multi-node.md).

## Storage

| Service | Volume | Contents |
|---|---|---|
| Prometheus | `prometheus-data` | TSDB blocks and WAL |
| Grafana | `grafana-data` | Grafana state, users, preferences |
| Loki | `loki-data` | chunks, index, compactor work |
| Tempo | `tempo-data` | WAL and local blocks |
| Alertmanager | `alertmanager-data` | notification silences and state |

Loki uses filesystem storage with a 7-day retention period and the TSDB schema
v13. Tempo uses local storage with 24-hour block retention. Neither is a durable
object-store design for large production deployments; replace local storage with
an object store before scaling beyond a single control-plane host.

## Failure modes

| Failure | Effect | Detection |
|---|---|---|
| DCGM Exporter down | GPU metrics and GPU alerts blind | `GpuExporterDown`, `up{job="dcgm-exporter"}` |
| node-exporter down | Host metrics missing | `NodeExporterDown` |
| Inference runtime down | Runtime metrics missing; clients may fail | `InferenceRuntimeDown` |
| Gateway metrics down | Routing and upstream visibility lost | `GatewayExporterDown` |
| OTel Collector down | OTLP metrics/logs/traces ingestion stops | `OtelCollectorDown` |
| Loki/Tempo down | Logs/traces unavailable; collector retries | Grafana datasource health, collector logs |
| Alertmanager down | Rules still evaluate; notifications not delivered | No dedicated alert (would be self-referential); inspect Compose state |
| Prometheus misconfigured | Rules/dashboards missing | `PrometheusConfigReloadFailed` and `promtool` |
| alert-sink down | Alertmanager queues/retries; no silent drop | Alertmanager logs and sink state |

Prometheus's `ALERTS` series still exists if Alertmanager is disabled, so the
infrastructure overview can show firing alerts even in core mode after a rule
fires.

## Security boundaries

- Compose attaches services to an internal bridge network; service names resolve
  internally.
- Host port mappings are loopback by default.
- The collector accepts OTLP only on explicitly mapped ports.
- The alert sink has no host mapping and runs non-root with a read-only root
  filesystem.
- Grafana's admin password is required at runtime; anonymous access is off.
- There is no TLS, SSO, RBAC, or tenant isolation in this package. Front
  Prometheus/Grafana/Loki/Tempo with the security repository or a reverse proxy
  when exposing them beyond localhost.

## Deliberate non-goals

- Implementing Prometheus, Grafana, DCGM Exporter, Loki, Tempo, or Alertmanager.
- Scraping or exposing customer prompts and completions.
- Claiming metrics that the selected upstream versions do not expose.
- Providing a default password, committed secret, or remote-write credential.
- Acting as a general-purpose Kubernetes operator or Helm chart.

## Version compatibility

The pinned images are listed in the README. DCGM Exporter 4.9.0 renamed fields
and changed units, so this package pins 4.8.4. The dashboards also handle both
vLLM `gpu_cache_usage_perc` and the newer `kv_cache_usage_perc`, and use the
documented Triton metric set. See [metrics.md](metrics.md).