# Development

## Setup

```bash
uv venv
uv pip install -e '.[dev]'
uv run gpu-observability version
```

`uv.lock` pins the resolved development dependency set. `uv sync --frozen --extra dev`
reproduces it. The package requires Python 3.11+ and is tested on 3.11, 3.12, and
3.13.

## Repository layout

```text
src/gpu_inference_observability/
  models.py          strict pai/v1 Pydantic models and validation
  config.py          YAML load, ${ENV} interpolation, error normalization
  targets.py         file_sd generation and label inheritance
  prometheus.py      scrape/alerting config
  alerts.py          templated Prometheus rules
  dashboards.py      six dashboard builders
  grafana.py         datasource/provider provisioning
  observability.py   OTel/Loki/Tempo/Alertmanager/DCGM configs, alert sink
  compose.py         pinned Compose services and profiles
  render.py          deterministic file tree + manifest
  promql.py          conservative structural checks
  dockercompose.py   availability checks and safe compose invocations
  demo.py            in-memory three-node demo
  cli.py             Typer commands
  templates/         rendered README template
schemas/             dashboard JSON Schema
tests/unit           CPU-only tests (default)
tests/integration    live stack tests (skipped by default)
tests/gpu            live DCGM tests (skipped by default)
examples/            source configurations + generated example
docs/                required documentation
```

## Code style

```bash
uv run ruff check .
uv run ruff format --check .
```

Ruff is configured with `E`, `F`, `I`, `UP`, `B`, `SIM`; line length is 100
(E501 is ignored because PromQL strings are long). Keep modules small and keep
rendering deterministic: no timestamps, random values, or absolute host paths in
generated files.

## Adding or changing a dashboard

1. Edit `dashboards.py` using `DashboardBuilder`.
2. Use only real upstream metric names documented in `docs/metrics.md`.
3. Add the dashboard to `DASHBOARD_IDS` and `DashboardId` if it is new.
4. Update `schemas/dashboard.schema.json` only if the structural contract
   changes.
5. Add tests in `tests/unit/test_dashboards.py`.
6. Regenerate `examples/generated` and commit the result.

Do not add panels that depend on plan-specific metrics without documenting the
source and version. Prefer `or` fallbacks for known renames, but do not invent a
zero series.

## Adding or changing an alert

1. Add a `_rule(...)` entry in `alerts.py` with `expr`, `for`, severity,
   component, summary, description, and runbook anchor.
2. Add a matching section and anchor to `docs/alerts.md`.
3. Add the alert name to `REQUIRED_ALERTS` in `tests/unit/test_alerts.py`.
4. Regenerate the example and run `promtool check rules` if available.

Every rule must have `expr`, `for`, `labels.severity`, and
`annotations.summary`; the test suite enforces this.

## Changing configuration

- Add fields to `models.py` with strict constraints and defaults.
- Reject unsafe or ambiguous values at validation time.
- Update `docs/configuration.md` with type, default, and bounds.
- Add valid/invalid tests.
- Never add a password/secret field. Use environment interpolation only for
  non-secret deployment values, and keep secrets out of committed YAML.

## Image updates

The images are pinned in `compose.py` and documented in the README. Before
bumping:

1. Check the upstream release notes for metric/config schema changes.
2. Verify Docker tag availability on the upstream registry.
3. DCGM: 4.9.0 renamed fields and units; do not bump without rewriting the
   collector file, PromQL, thresholds, and tests.
4. Loki/Tempo/OTel: check config schema changes against the generated files.
5. Run the full default suite and Compose validation.
6. Regenerate `examples/generated`.

This repository does not pull images in CI. Tag availability checks are manual.

## Generated example

```bash
uv run gpu-observability render \
  --config examples/three-node.yaml \
  --output examples/generated
```

The `test_generated_example_matches_renderer` test fails when the checked-in
output is stale. Commit both generator and regenerated files together.

## Release process

- `VERSION` and `pyproject.toml` must match `__version__`.
- Update `CHANGELOG.md` (Keep a Changelog).
- Tag `v0.1.0` locally when ready; do not create a remote automatically.
- Container images for the Python CLI are not built by this repository's default
  CI. The Compose stack uses upstream images.
- Breaking configuration or CLI changes require a major version bump per the
  shared conventions.

## Debugging a render

```bash
uv run gpu-observability render --config CONFIG --output /tmp/out --json
find /tmp/out -type f | sort
uv run python -m json.tool /tmp/out/render-manifest.json
```

Validate YAML/JSON with Python:

```bash
uv run python - <<'PY'
import pathlib, yaml, json
for p in pathlib.Path('/tmp/out').rglob('*.yml'):
    yaml.safe_load(p.read_text())
for p in pathlib.Path('/tmp/out').rglob('*.json'):
    json.loads(p.read_text())
print('ok')
PY
```

Do not run `up` while iterating on rendering. Use the demo or `--dry-run`.

## Contributing

See `CONTRIBUTING.md`. Run the unit suite before every change; integration/GPU
tests are opt-in. Do not modify global Git configuration, add remotes, or push
from this repository.