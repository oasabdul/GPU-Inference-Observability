# Usage

## Command summary

```text
gpu-observability validate --config CONFIG [--json]
gpu-observability render --config CONFIG --output DIR [--json]
gpu-observability up --config CONFIG [--dry-run] [--profile core|full] [--yes] [--output DIR]
gpu-observability down --config CONFIG [--dry-run] [--yes] [--output DIR]
gpu-observability status --config CONFIG [--json] [--output DIR]
gpu-observability targets --config CONFIG [--json]
gpu-observability query --config CONFIG --query PROMQL [--json] [--url URL] [--timeout SECONDS]
gpu-observability demo
gpu-observability version
```

`--yes` and `--output` are convenience extensions for automation. `--profile`
defaults to `core`.

## validate

```bash
gpu-observability validate --config examples/three-node.yaml
gpu-observability validate --config examples/three-node.yaml --json
```

Exit code `0` means the model is valid. Exit code `1` means configuration or I/O
failure. Warnings are deployment caveats, not errors: for example, OTel
logs/traces require the full profile, or no inference targets were configured.

## render

```bash
gpu-observability render --config examples/three-node.yaml --output /tmp/stack
```

Output tree:

```text
compose.yaml
render-manifest.json
README.md
.env.example
prometheus/
  prometheus.yml
  rules/{gpu,host,inference,gateway,platform}.yml
  targets/
    dcgm-exporter.json
    node-exporter.json
    inference-<name>.json
    gateway-<name>.json
grafana/
  provisioning/datasources/datasources.yml
  provisioning/dashboards/dashboards.yml
  dashboards/<uid>.json
otel/config.yaml
loki/loki.yaml
tempo/tempo.yaml
alertmanager/alertmanager.yml
alert-sink/server.py
dcgm-exporter/counters.csv
```

The renderer is deterministic. Running it twice with the same configuration
produces byte-identical files. On a re-render it removes files recorded in the
previous `render-manifest.json` that are no longer generated (for example a
dashboard removed from the config, or OTel/Loki/Tempo files after disabling
OTel), and leaves unrelated files in the output directory untouched. `render-manifest.json` records
relative paths, sizes, SHA-256 digests, images, profiles, targets, dashboards,
and warnings.

`render --json` emits a machine-readable summary. It does not include secret
values because none are read into the renderer.

## up

```bash
export GRAFANA_ADMIN_PASSWORD="$(openssl rand -base64 24)"
gpu-observability up --config examples/three-node.yaml --profile core
```

The command validates, renders to `.gpu-observability/<name>`, checks that the
Docker CLI and Compose plugin exist, requires `GRAFANA_ADMIN_PASSWORD`, asks for
confirmation, then runs the equivalent of:

```bash
docker compose -f .gpu-observability/<name>/compose.yaml up -d
```

Full profile:

```bash
gpu-observability up --config examples/three-node.yaml --profile full
# docker compose -f ... --profile full up -d
```

Dry run:

```bash
gpu-observability up --config examples/three-node.yaml --dry-run
```

`--dry-run` prints the exact command, renders the configuration, and does not
call Docker. It does not require a Docker daemon or a password. The real `up`
does not start anything unless the confirmation is accepted or `--yes` is
passed.

## down

```bash
gpu-observability down --config examples/three-node.yaml --dry-run
gpu-observability down --config examples/three-node.yaml --yes
```

`down` runs `docker compose ... --profile full down`, so full-profile services
are included, and deliberately does not pass `-v`. Named volumes are retained.
It uses an ephemeral in-process password only to satisfy Compose interpolation;
no value is written or printed. If you want to delete data, do it explicitly
after reviewing the named volumes.

## status

```bash
gpu-observability status --config examples/three-node.yaml --json
```

The command renders the configuration to a local directory and asks Compose for
service state with `docker compose ps --format json --all`. It does not start
containers. If Docker or the daemon is unavailable, state is `unknown` and the
JSON still includes the expected service list. Exit code is `0` for a successful
status report, including `unknown`; scripts should check the `state` field.

Example:

```json
{
  "stack": "three-node",
  "compose_file": ".gpu-observability/three-node/compose.yaml",
  "state": "running",
  "docker": "ok",
  "message": "docker compose ps succeeded",
  "services": [
    {"name": "prometheus", "state": "running", "health": "", "image": "prom/prometheus:v3.16.0"}
  ]
}
```

Core services determine `state`. Full-profile services that have never been
created are listed as `not_created`.

## targets

```bash
gpu-observability targets --config examples/three-node.yaml
gpu-observability targets --config examples/three-node.yaml --json
```

Prints the generated file_sd groups and counts. The JSON shape is:

```json
{
  "nodes": [{"node_id": "gpu-01", "address": "10.0.0.11", "dcgm_port": 9400}],
  "counts": {"dcgm_targets": 3, "node_targets": 3, "inference_targets": 3, "gateway_targets": 1},
  "dcgm": [{"targets": ["10.0.0.11:9400"], "labels": {"node_id": "gpu-01"}}],
  "inference": {"vllm-main": [{"targets": ["10.0.0.11:8000"], "labels": {}}]}
}
```

## query

```bash
gpu-observability query \
  --config examples/three-node.yaml \
  --query 'sum by (job) (up)' \
  --url http://localhost:9090
```

Resolution order for the base URL:

1. `--url`
2. `PROMETHEUS_URL` environment variable
3. `spec.prometheus.external_url`
4. Built-in `http://localhost:9090` (the default `external_url`)

The query is sent to `<base>/api/v1/query`. A non-200 response exits 1. `--json`
prints the Prometheus API response unchanged. The default table renders vector
results as labels and values. Queries are not executed during validation or
rendering; a running Prometheus is required for this command.

There is no bearer-token flag. If Prometheus is behind an authenticating proxy,
use a local port-forward or a trusted network path; this package intentionally
does not read token files in the CLI.

## demo

```bash
gpu-observability demo
```

The demo:

1. Loads an in-memory three-node configuration (vLLM, SGLang, Triton, gateway).
2. Validates it through the same model as production YAML.
3. Renders all 30 files to a new temp directory.
4. Checks every dashboard and rule PromQL expression with the conservative
   structural validator.
5. Runs `docker compose config --quiet` when Docker Compose is available, with a
   throwaway in-process password.
6. Prints service URLs, file counts, warnings, and next steps.

It does not require a GPU, a Docker daemon, or a running service. The temp dir is
kept so you can inspect the output; the path is printed.

## version

```bash
gpu-observability version
# gpu-observability 0.1.0
```

## Environment variables

| Variable | Used by | Notes |
|---|---|---|
| `GRAFANA_ADMIN_PASSWORD` | Compose `up`/manual Compose | Required; never generated into files |
| `PROMETHEUS_URL` | `query` | Overrides config `external_url` |
| `PROMETHEUS_BIND_ADDRESS` | Compose | Default `127.0.0.1` |
| `GRAFANA_BIND_ADDRESS` | Compose | Default `127.0.0.1` |
| `GRAFANA_ROOT_URL` | Compose | Default `http://localhost:3000` |
| `PAI_EXPORTER_BIND_ADDRESS` | Compose | DCGM/node-exporter bind; default loopback |
| `OTEL_BIND_ADDRESS` | Compose | OTLP bind; default loopback |
| `LOKI_BIND_ADDRESS` | Compose | Full profile; default loopback |
| `TEMPO_BIND_ADDRESS` | Compose | Full profile; default loopback |
| `ALERTMANAGER_BIND_ADDRESS` | Compose | Full profile; default loopback |
| `NVIDIA_VISIBLE_DEVICES` | Compose | Passed to DCGM; default `all` |
| `PAI_LOG_LEVEL` / `PAI_LOG_FORMAT` | Shared convention | Not consumed by this renderer |

See [configuration.md](configuration.md) for YAML fields and
[installation.md](installation.md) for deployment prerequisites.