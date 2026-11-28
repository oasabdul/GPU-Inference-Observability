# Testing

## Default command

```bash
uv run pytest -m "not integration and not gpu" -q
```

This is the required contribution gate. It does not require a GPU, a Docker
daemon, or network access. It does call `docker compose config` when the Docker
CLI and Compose plugin are available; otherwise that test is skipped with a clear
message.

Full verification used for this release:

```bash
uv venv
uv pip install -e '.[dev]'
uv run ruff check .
uv run pytest -m "not integration and not gpu" -q
uv run gpu-observability demo
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```

## Markers

| Marker | Default | Purpose |
|---|---|---|
| `integration` | excluded | Live Prometheus/Grafana stack checks |
| `gpu` | excluded | Live DCGM Exporter metrics |

`pytest.ini_options` in `pyproject.toml` declares the markers. The integration
tests require `PAI_OBSERVABILITY_RUN_INTEGRATION=1` and running services; the GPU
test requires `DCGM_METRICS_URL`.

## What the unit suite covers

### Configuration

- valid minimal and full configurations
- unknown keys at root, spec, service, and node levels
- missing metadata/spec/nodes, empty nodes
- duplicate node IDs/addresses, duplicate inference/gateway names and endpoints
- invalid hostnames, URLs, ports, and metrics paths
- unsupported engines
- unsafe alert thresholds and valid custom thresholds
- dashboard ID validation and duplicate detection
- `${VAR}`/`${VAR:-default}` interpolation and missing variables
- invalid YAML, empty documents, non-mapping roots
- Grafana password field rejection
- reserved node labels and node port collisions
- OTel port collisions and remote-write credential rejection

### Rendering

- 30 generated files and exact required paths
- every YAML and JSON file parses
- no secret values in output
- pinned images (no `:latest`)
- Compose profiles, GPU reservations, loopback port defaults
- Prometheus scrape jobs and Triton relabeling
- five rule files and their groups
- Grafana provisioning and six dashboards
- OTel/Loki/Tempo/Alertmanager configs
- deterministic byte-for-byte re-render
- manifest sizes and SHA-256 digests
- remote-write inclusion, OTel-disabled behavior, dashboard subsets, custom
  Grafana port
- output path safety

### Dashboards

- six dashboards with stable UIDs/titles
- JSON Schema validation
- required template variables in every dashboard
- unique panel IDs, valid grid positions, non-empty targets, datasource UID
- real DCGM/node/vLLM/SGLang/Triton/gateway metric names
- conservative PromQL checks
- expected panel families (hardware, host, latency, model, gateway, overview)
- no prompt/completion/request-ID/API-key text

### Alerts

- all 19 required alert names
- every rule has expression, `for`, severity/component, summary, description,
  runbook URL
- unique names and valid `for` durations
- thresholds reflected in expressions
- OTel alert removed when disabled
- rule files parse
- `promtool check rules` if available

### Targets and Compose

- three-node counts and label inheritance
- target JSON structure, sorted labels, no reserved job/instance labels
- IPv6 target formatting
- Compose image/profile/port/GPU checks
- `docker compose config --quiet` when available (skipped otherwise)
- generated example Compose validation when available

### CLI and demo

- `version` and help
- `validate` valid/invalid, human/JSON
- `render` JSON and files
- `targets` JSON
- `up --dry-run`, `down --dry-run` without a daemon
- confirmation abort and missing-password refusal
- `status` unknown/running behavior
- `query` with a mocked Prometheus and input validation
- demo rendering without GPU/Docker
- missing config I/O error

## Docker Compose test behavior

The test calls `docker compose config --quiet`. This validates the Compose YAML
and interpolation but does not start containers and does not contact the Docker
daemon. The helper supplies a random throwaway `GRAFANA_ADMIN_PASSWORD` because
the generated file intentionally requires one; the value is never written to
disk or printed.

When Docker/Compose is unavailable, the test calls `pytest.skip(...)` with the
reason. The release report records whether this happened. The presence of a
passing Compose test is not a claim that a live stack was started.

## `promtool` behavior

`promtool` is optional. If installed, the alert test runs:

```bash
promtool check rules examples/generated/prometheus/rules/*.yml
```

If it is not installed, the test is skipped with:

```text
promtool is not installed; full PromQL rule validation was not performed
```

The generator always runs its own conservative PromQL structural validator. This
is not a substitute for `promtool`, and the documentation does not claim full
PromQL validation when only the fallback ran. Dashboards are not rule files, so
`promtool check rules` does not validate dashboard expressions; the conservative
validator is used for them.

## Integration tests

```bash
PAI_OBSERVABILITY_RUN_INTEGRATION=1 \
PROMETHEUS_URL=http://localhost:9090 \
GRAFANA_URL=http://localhost:3000 \
uv run pytest -m integration -q
```

The live tests check:

- Prometheus readiness (`/-/ready`) and Grafana health (`/api/health`)
- expected Prometheus jobs exist (`prometheus`, `dcgm-exporter`,
  `node-exporter`)

Optional local validators are not test dependencies. During release validation
the generated OTel Collector, Loki, Tempo, Alertmanager, Prometheus config, and
Prometheus rules were also checked with their upstream binaries (`otelcol-contrib
validate`, `loki -verify-config`, `tempo -config.verify=true`, `amtool
check-config`, `promtool check config --syntax-only`, and `promtool check rules`).
The unit suite only requires these when explicitly installed; otherwise it skips
the `promtool` test and does not claim that validation occurred.

They do not start the stack. Start it separately, ideally in a disposable
environment. They will fail if no stack is running; that is why they are
excluded by default.

## GPU test

```bash
DCGM_METRICS_URL=http://gpu-01:9400/metrics uv run pytest -m gpu -q
```

The test downloads no image and needs no Docker. It fetches the metrics text and
asserts that core DCGM series are present. It is skipped without
`DCGM_METRICS_URL`. A GPU test passing does not validate every hardware-dependent
field (fan, power limit, NVLink).

## CI

`.github/workflows/ci.yml` runs on Python 3.11, 3.12, and 3.13:

- `uv sync --frozen --extra dev`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run pytest -m "not integration and not gpu" -q`
- `uv run gpu-observability validate --config examples/three-node.yaml`
- `uv run gpu-observability demo`
- `uv build`

CI does not start Docker services by default. GitHub-hosted Ubuntu runners have
Docker Compose, so the demo may run `compose config` there; that still does not
start a daemon-dependent service. If a runner lacks Compose, the demo prints a
clear skip.

## Test data

- `examples/minimal.yaml` and `examples/three-node.yaml` are the source fixtures.
- The demo builds the same three-node data in memory.
- Tests use temporary directories from pytest.
- No test uses production credentials, GPU devices, or a live network service
  (except the opt-in integration/GPU markers).

## Reproducing a failure

```bash
uv run pytest tests/unit/test_render.py -q
uv run pytest tests/unit/test_dashboards.py -q
uv run pytest -m "not integration and not gpu" -q -x
```

For a generated-file mismatch, re-render the example:

```bash
uv run gpu-observability render --config examples/three-node.yaml --output examples/generated
```

Then inspect the diff; generated output should never be edited by hand.