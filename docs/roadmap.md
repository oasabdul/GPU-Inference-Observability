# Roadmap

This roadmap describes near-term improvements, not commitments or delivery
dates. Ordering reflects operational value and risk, and items may change as
upstream projects, metrics, and deployment reports evolve.

Guiding constraints:

- Use real upstream metric names and tolerate absent series instead of inventing
  data.
- Keep the default test suite deterministic and free of GPUs, Docker daemons,
  and network services.
- Keep the stack composable: upstream Prometheus, Grafana, Alertmanager, DCGM,
  and exporters remain replaceable.
- Do not add secrets to configuration or generated files.

## Near-term improvements

### 1. Opt-in live stack tests

The integration tests currently require a manually started stack and are
skipped by default. Add a reproducible Compose-based harness, run on a schedule
or manually, that verifies:

- Prometheus starts with the rendered configuration and every expected target is
  discovered.
- Grafana provisions all six dashboards and the expected datasources.
- A synthetic alert reaches Alertmanager and the logging sink.
- Rule files pass `promtool check rules` in CI when the binary is available.

Done when the harness can be run with one documented command and reports a clear
skip reason when Docker is unavailable.

### 2. DCGM Exporter 4.9 compatibility

The stack pins DCGM Exporter 4.8.4 because 4.9.0 renames default fields and
changes units (clocks, utilization ratios, framebuffer bytes, NVLink throughput).
Add an explicit compatibility layer or a tested migration path rather than
silently changing metric names. This needs version-aware dashboards and alerts,
fixture tests for both naming schemes, and an updated metric reference.

Done when a supported 4.9 configuration renders correct queries and the
limitations are documented for users who cannot upgrade.

### 3. Gateway latency contract

The gateway p95 panel and alert assume `pai_gateway_request_duration_seconds` is
a Prometheus histogram. A summary leaves p95 empty. Document a required bucket
set and expose a summary-safe average panel as the stable fallback. If the
gateway contract adds histogram buckets, add tests that assert the bucket
boundaries used by the p95 query.

Done when operators can tell from the configuration whether p95 is available,
and the dashboard makes the distinction explicit.

### 4. Alertmanager routing recipes

The bundled Alertmanager only routes to a logging sink. Add reviewed examples
for email, chat, and pager integrations that keep credentials in mounted secret
files or environment variables and never in generated YAML. Include inhibition
and grouping examples for node-level maintenance.

Done when a documented recipe can be copied without committing a secret and the
security limitations are stated.

### 5. Reverse proxy and authentication reference

TLS, SSO, and tenant isolation are intentionally delegated. A reference
deployment for a TLS-terminating, authenticating reverse proxy in front of
Grafana, Prometheus, Loki, and Tempo would reduce the most common unsafe
exposure. It must not imply that the stack itself provides authentication.

Done when the reference covers loopback bindings, forwarded headers, websocket
support for Grafana, and a hardening checklist.

### 6. Renderer drift check

Add a non-mutating command such as `render --check` that fails when generated
output differs from a checkout without rewriting files. This complements the
existing staleness test and makes review of generated changes easier.

Done when the command has tests, a documented exit code, and is available as a
Make target.

### 7. Supply-chain hardening

Images are pinned to exact tags but not digests. Evaluate digest pinning, image
signature or provenance verification, and an SBOM workflow for releases. Any
change must preserve the core/full profile split and document how users update
pins safely.

Done when the release process records verified digests and the trade-off between
reproducibility and upgrade friction is documented.

### 8. Cardinality and retention guidance

Add sizing guidance for large multi-node deployments: expected series counts
from DCGM and node-exporter, retention trade-offs, remote-write implications, and
when a single Prometheus is no longer appropriate. Where possible, back the
numbers with measured fixtures rather than rough guesses.

Done when the multi-node documentation includes concrete, sourced estimates and
a clear scaling boundary.

## Explicitly out of scope

These are not planned for the near term and should be evaluated as separate
projects:

- Built-in TLS termination, SSO, RBAC, or multi-tenant isolation.
- A metrics store, dashboard product, GPU collector, or alerting engine.
- Storing prompts, completions, request identifiers, or customer payloads.
- A Kubernetes operator or Helm chart. The generated files can be adapted, but
  operator lifecycle management is a different problem.
- Automatic GPU driver, DCGM, or inference runtime upgrades.
