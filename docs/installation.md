# Installation

## Python CLI

The CLI requires Python 3.11 or newer. It does not need a GPU for validation,
rendering, target generation, or the demo.

```bash
cd gpu-inference-observability
uv venv
uv pip install -e '.[dev]'
uv run gpu-observability version
```

For a non-development install:

```bash
python -m pip install .
gpu-observability version
```

The console script is `gpu-observability`; the equivalent module entry point is
`python -m gpu_inference_observability`.

## Docker deployment

Requirements:

| Requirement | Why |
|---|---|
| Docker Engine 24+ with Compose v2 | Runs the stack and parses profiles |
| Linux host for full host metrics | node-exporter mounts `/` and reads host filesystems |
| NVIDIA driver | DCGM Exporter talks to the driver |
| NVIDIA Container Toolkit | Exposes GPUs to the `dcgm-exporter` container |
| Network reachability to nodes | Central Prometheus scrapes per-node exporters |

Install the Compose stack by rendering it first:

```bash
export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)"
uv run gpu-observability up --config examples/three-node.yaml --profile core
```

or manually:

```bash
uv run gpu-observability render --config examples/three-node.yaml --output /opt/pai-observability
cd /opt/pai-observability
export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)"
GRAFANA_ADMIN_PASSWORD="$GRAFANA_ADMIN_PASSWORD" docker compose config
docker compose up -d
```

`docker compose config` needs `GRAFANA_ADMIN_PASSWORD` because the generated
Compose file deliberately uses the `:?` guard. This is a syntax guard, not a
stored secret. Use a throwaway value if you only want to validate.

## GPU prerequisites

1. Install the NVIDIA data-center or production driver on each GPU host.
2. Install Docker and the NVIDIA Container Toolkit.
3. Configure the Docker daemon, for example:

   ```bash
   sudo nvidia-ctk runtime configure --runtime=docker
   sudo systemctl restart docker
   ```

4. Verify GPU visibility:

   ```bash
   docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu22.04 nvidia-smi
   ```

   Do not use that command in CI; it pulls an image. It is a manual host check.

5. Verify DCGM Exporter separately on each node. The Compose service uses a
   device reservation and NVIDIA driver capabilities. It is not `privileged`.

The selected DCGM Exporter image is `nvcr.io/nvidia/k8s/dcgm-exporter:4.6.1-4.8.4-distroless`
(DCGM 4.6.1). Do not substitute 4.9.0 without updating dashboards and units; see
[metrics.md](metrics.md).

## Core and full profiles

| Profile | Services |
|---|---|
| core (default, unprofiled) | Prometheus, Grafana, DCGM Exporter, node-exporter, OTel Collector |
| full | adds Loki, Tempo, Alertmanager, and the logging alert sink |

`docker compose up -d` starts core services. `docker compose --profile full up -d`
starts core plus full services. `gpu-observability up --profile full` does the
same. The core collector still has log and trace pipelines by default, so it will
report export failures until Loki/Tempo are started; set
`spec.otel.logs_enabled: false` and/or `spec.otel.traces_enabled: false` if you
run core only.

## Non-GPU development mode

The following work on a CPU-only laptop:

```bash
uv run gpu-observability validate --config examples/three-node.yaml
uv run gpu-observability render --config examples/three-node.yaml --output /tmp/stack
uv run gpu-observability targets --config examples/three-node.yaml
uv run gpu-observability demo
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
uv run pytest -m "not integration and not gpu" -q
```

Do not start the `dcgm-exporter` service on a machine without an NVIDIA GPU. The
rest of the core services can be started for dashboard/provisioning work if the
DCGM service is excluded:

```bash
GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)" \
  docker compose -f examples/generated/compose.yaml up -d prometheus grafana node-exporter otel-collector
```

Prometheus scrapes configured node addresses, not a local mock. GPU panels stay
empty until real DCGM series arrive. The repository does not ship a fake GPU
exporter.

## Default binding

All host ports bind to `127.0.0.1` by default:

- Prometheus `9090`
- Grafana `3000` (configurable)
- Alertmanager `9093` (full)
- Loki `3100` (full)
- Tempo `3200` (full)
- DCGM Exporter `9400`
- node-exporter `9100`
- OTLP HTTP/gRPC `4318`/`4317`

Set `PROMETHEUS_BIND_ADDRESS`, `GRAFANA_BIND_ADDRESS`,
`PAI_EXPORTER_BIND_ADDRESS`, `OTEL_BIND_ADDRESS`, `LOKI_BIND_ADDRESS`,
`TEMPO_BIND_ADDRESS`, or `ALERTMANAGER_BIND_ADDRESS` to expose a port on a
trusted interface. This package does not add TLS or authentication; use a
reverse proxy and firewall. See [multi-node.md](multi-node.md) and
[security.md](security.md).

## Verification checklist

- `gpu-observability validate --config CONFIG --json` reports `valid: true`.
- `gpu-observability render ...` reports 30 files and six dashboards.
- `docker compose config --quiet` succeeds with a throwaway password.
- Prometheus target page shows `dcgm-exporter`, `node-exporter`, inference, and
  gateway jobs up.
- Grafana shows the six dashboards in the **Private AI** folder.
- `gpu-observability query --config CONFIG --query 'sum(up)'` returns data once
  Prometheus is running.
- Alert rules appear under **Alerting** with the `severity` labels.