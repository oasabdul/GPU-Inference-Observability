# Contributing

## Before you start

- Python 3.11+ and `uv`.
- Docker Compose is optional for development; it is used only for Compose syntax
  validation and live deployment.
- No GPU is required for the default test suite.
- Do not commit secrets, default passwords, or customer data.
- Do not add a GitHub remote, push, or modify global Git configuration as part of
  a contribution.

## Set up

```bash
uv venv
uv pip install -e '.[dev]'
uv run gpu-observability version
```

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not integration and not gpu" -q
uv run gpu-observability validate --config examples/three-node.yaml
uv run gpu-observability demo
uv build
```

`make check` runs `ruff check`, `ruff format --check`, and the unit suite in one
step. It is a convenience wrapper; CI runs the same checks separately.

If Docker Compose is available:

```bash
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```

`promtool` is optional. If installed, the test suite runs
`promtool check rules`; otherwise that check is skipped and must not be described
as full validation.

### Optional pre-commit hooks

The repository includes `.pre-commit-config.yaml` for local, staged-file checks.
It is not a dependency and CI does not run it. Install it once with:

```bash
uvx pre-commit install
```

The hooks run `ruff check --fix` and `ruff format` on staged Python files. They
mutate files, so re-stage anything they change. CI still runs the non-mutating
`ruff check .` and `ruff format --check .` gates.

## Making changes

### Configuration

- Add fields to `models.py` with strict validation, sensible defaults, and
  `extra="forbid"`.
- Never add a password or secret field.
- Update `docs/configuration.md`.
- Add valid and invalid tests.

### Metrics and dashboards

- Use only real upstream metric names. Document the source and version in
  `docs/metrics.md`.
- Handle version-dependent names with safe PromQL (for example the vLLM cache
  fallback), not invented series.
- Add panels through `DashboardBuilder`; do not hand-edit dashboard JSON.
- Add structural/metric tests.
- Regenerate `examples/generated`.

### Alerts

- Every rule needs `expr`, `for`, `labels.severity`, `labels.component`,
  `annotations.summary`, `annotations.description`, and a runbook URL.
- Add a matching anchored section to `docs/alerts.md`.
- Add the alert name to `tests/unit/test_alerts.py`.
- Keep thresholds in `spec.alerts`, within documented safe bounds.

### Compose and images

- Pin exact image tags. Do not use `:latest`.
- Do not add default credentials.
- Keep host port binds loopback by default.
- Preserve the core/full profile split.
- Check upstream release notes and config schema changes before bumping images.
- DCGM 4.9.0 renames metrics/units; read the migration notes before changing the
  pinned DCGM version.

## Generated files

`examples/generated/` is deterministic output. Regenerate it, do not edit it:

```bash
uv run gpu-observability render \
  --config examples/three-node.yaml \
  --output examples/generated
```

The test `test_generated_example_matches_renderer` fails when it is stale.

## Tests

- Add unit tests under `tests/unit`.
- Add live-stack tests under `tests/integration` with
  `@pytest.mark.integration`; they must skip by default.
- Add hardware tests under `tests/gpu` with `@pytest.mark.gpu`; they must skip
  without the documented environment variable.
- Never require a GPU, Docker daemon, or network service for the default suite.
- Prefer exact assertions over snapshotting generated JSON wholesale.

## Code style

- Ruff `E`, `F`, `I`, `UP`, `B`, `SIM`; line length 100; formatter enforced.
- Keep modules focused. Rendering must be deterministic: no timestamps, random
  data, or absolute paths in output.
- Use type hints and clear error messages.
- Do not log secrets or configuration values that may contain them.

## Commit and release

- Keep commits focused and use imperative messages.
- Update `CHANGELOG.md` for user-visible changes.
- `VERSION`, `pyproject.toml`, and `__version__` must agree.
- Semantic versioning per the shared conventions. Initial release is `0.1.0`.
- Do not create a remote or push as part of a contribution.

## Reporting bugs

Include:

- operating system and Python version
- `uv run gpu-observability version`
- the configuration with secrets redacted
- the exact command and output
- whether Docker/Compose/promtool/GPU were available

Security reports belong in the private channel described in `SECURITY.md`, not
the public issue tracker.