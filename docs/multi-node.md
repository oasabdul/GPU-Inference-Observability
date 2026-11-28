# Multi-node monitoring

## Topology

One Prometheus can scrape many GPU nodes. DCGM Exporter is a per-node process
because it talks to the local NVIDIA driver and GPUs; it is not centralized.

```text
                    +-----------------------------+
                    | Monitoring host             |
                    |  Prometheus  Grafana  OTel   |
                    |  (optional Loki/Tempo/AM)   |
                    +--------------+--------------+
                                   |
             +---------------------+---------------------+
             |                     |                     |
      +------+------+       +------+------+       +------+------+
      | gpu-01      |       | gpu-02      |       | gpu-03      |
      | DCGM :9400  |       | DCGM :9400  |       | DCGM :9400  |
      | node :9100  |       | node :9100  |       | node :9100  |
      | vLLM :8000  |       | SGLang:30000|       | Triton:8002 |
      +-------------+       +-------------+       +-------------+
```

The generated Prometheus configuration uses `file_sd_configs` for DCGM and
node-exporter targets, and one scrape job per inference/gateway target (because
`metrics_path` is per target). Prometheus reloads file_sd files every 30 seconds.

## Generated target files

For three nodes:

```text
prometheus/targets/dcgm-exporter.json
prometheus/targets/node-exporter.json
prometheus/targets/inference-vllm-main.json
prometheus/targets/inference-sglang-main.json
prometheus/targets/inference-triton-main.json
prometheus/targets/gateway-private-gateway.json
```

`dcgm-exporter.json` contains one group per node:

```json
[
  {
    "targets": ["10.0.0.11:9400"],
    "labels": {
      "gpu_model": "h100-sxm",
      "node_id": "gpu-01",
      "site": "dc1",
      "stack": "three-node"
    }
  }
]
```

Prometheus attaches those labels to every series scraped from that target. The
dashboards use `node_id` for grouping instead of the exporter's hostname, so node
renames do not change accounting.

Inference/gateway targets inherit the matching node's labels when their host
matches a node address:

```json
[
  {
    "targets": ["10.0.0.11:8000"],
    "labels": {
      "engine": "vllm",
      "gpu_model": "h100-sxm",
      "inference": "vllm-main",
      "node_id": "gpu-01",
      "site": "dc1",
      "stack": "three-node"
    }
  }
]
```

This correlation is best-effort: if the inference address uses a DNS name that
does not exactly match the node address, the target gets only the engine/name
labels. Use consistent addresses (IP or DNS) if you want automatic correlation.

## Prometheus scrape configuration

The generated file has:

```yaml
scrape_configs:
  - job_name: dcgm-exporter
    file_sd_configs:
      - files: [/etc/prometheus/targets/dcgm-exporter.json]
        refresh_interval: 30s
  - job_name: node-exporter
    file_sd_configs:
      - files: [/etc/prometheus/targets/node-exporter.json]
        refresh_interval: 30s
  - job_name: inference-vllm-main
    metrics_path: /metrics
    file_sd_configs:
      - files: [/etc/prometheus/targets/inference-vllm-main.json]
        refresh_interval: 30s
```

The Triton job has `metric_relabel_configs` that copy `model` to `model_name` and
`version` to `model_version`. This is a copy, not a replacement, so original
Triton labels remain available.

## Adding a node

1. Add a `spec.nodes[]` entry with a unique `node_id` and address.
2. Add labels (`site`, `gpu_model`, rack, tenant-safe identifiers).
3. Render again.
4. Reload Prometheus (or wait for file_sd refresh) and verify targets in the
   Prometheus UI.

The Prometheus container mounts the rendered `targets/` directory read-only.
Re-rendering the stack into the same output directory updates the JSON files;
Prometheus picks them up without a restart. If you change the Prometheus YAML
itself, POST `/-/reload` or restart Prometheus.

## Firewall and network requirements

From the monitoring host to each GPU node:

| Port | Protocol | Purpose |
|---|---|---|
| 9400 | TCP/HTTP | DCGM Exporter `/metrics` |
| 9100 | TCP/HTTP | node-exporter `/metrics` |
| inference port | TCP/HTTP | vLLM/SGLang/Triton `/metrics` |
| gateway port | TCP/HTTP | gateway `/metrics` |
| 4317/4318 | TCP | OTLP to the collector, if applications send remotely |
| 3100 | TCP/HTTP | Loki, only if remote collectors push directly |
| 3200 | TCP/HTTP | Tempo query UI, only if remote Grafana accesses it |

From the monitoring host to node exporters should be restricted to the
monitoring subnet or a management VPN. Do not expose Prometheus, Grafana, Loki,
or Tempo directly to the public internet. The package binds their host ports to
loopback by default; changing `*_BIND_ADDRESS` is an explicit exposure decision.

If Prometheus must cross an untrusted network:

- Terminate TLS at a reverse proxy or use a service mesh.
- Require authentication at the proxy.
- Restrict source IPs with firewall rules.
- Do not enable `--web.enable-lifecycle` on a publicly reachable Prometheus; the
  generated command enables it for loopback convenience.
- Keep the Prometheus admin API disabled (it is not enabled in this stack).

## Per-node deployment

On each GPU node, run DCGM Exporter with the generated counters file. The package
does not install a node agent. A typical deployment is a small Compose file or a
systemd unit. The only requirements are:

- The exporter listens on the address Prometheus can reach.
- The chosen port matches `spec.nodes[].dcgm_port`.
- It uses DCGM Exporter 4.8.x with classic metric names.
- The counters file requests the fields in
  [metrics.md](metrics.md), especially power limit and fan if you want those
  panels.

Do not run a second DCGM Exporter inside the central monitoring stack unless the
monitoring host itself has a GPU and you intentionally configure it as a node.

## Gateway and runtime placement

The gateway is usually a separate service. Its target does not need to match a
GPU node. Inference targets can be one per runtime replica; add each replica as
its own `spec.inference[]` entry with a unique name. The generated scrape jobs
create one job per entry, so all replicas are scraped even if their
`metrics_path` differs.

Example with two vLLM replicas:

```yaml
inference:
  - name: vllm-a
    engine: vllm
    address: 10.0.0.11:8000
  - name: vllm-b
    engine: vllm
    address: 10.0.0.12:8000
```

They produce separate jobs `inference-vllm-a` and `inference-vllm-b` and
separate target files. Dashboard panels aggregate by `instance` and cause no
duplicate counting because each job has distinct targets.

## Scaling Prometheus

A single Prometheus is enough for hundreds of GPU nodes if:

- Scrape intervals are 15-30s, not 1s.
- DCGM Exporter returns only the fields you need.
- You do not enable high-cardinality profiling/DCP fields unnecessarily.
- Retention is sized for the TSDB volume.

For very large fleets, use Prometheus federation or a remote-write backend. The
generated config supports a URL-only `remote_write_url`; authenticated remote
write requires an extension that reads a secret file, because this repository
will not write credentials to generated YAML. Document and review any extension
before production.

## Alertmanager and central routing

The full profile runs Alertmanager and a local webhook sink. The default route
groups by `alertname` and `severity`, waits 30s, repeats every 4h, and posts to
the sink. The sink logs JSON payloads to stdout and returns 200. If the sink is
down, Alertmanager retries according to its notification queue rather than
silently dropping the alert.

For real paging, add a receiver (PagerDuty, Opsgenie, SMTP, or an internal
webhook) to `alertmanager/alertmanager.yml` after rendering, or extend the
generator. Never commit webhook secrets; use Alertmanager's file-based secret
support or a proxy.

## Validating a multi-node render without nodes

`validate`, `render`, `targets`, and `demo` do not contact nodes. You can verify
the target files and labels on a control-plane host:

```bash
gpu-observability targets --config examples/three-node.yaml --json | jq .
```

The live check requires Prometheus:

```bash
gpu-observability query --config examples/three-node.yaml \
  --query 'count by (node_id) (up{job="dcgm-exporter"})'
```