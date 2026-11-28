# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |
| < 0.1 | No |

## Reporting a vulnerability

Do not disclose security issues in a public issue. Use the private channel
through which this repository was distributed, or the repository host's private
security advisory feature if enabled. Redact real API keys, prompts, and customer
data from reports.

Include the affected version/commit, relevant configuration, reproduction steps,
and whether secrets or customer data may be exposed.

## Security model and limitations

- No default Grafana password; `GRAFANA_ADMIN_PASSWORD` is required at Compose
  runtime and is never written by the renderer.
- UI and observability services bind to `127.0.0.1` by default.
- No TLS, SSO, RBAC, or multi-tenant isolation is implemented. Put
  Grafana/Prometheus/Loki/Tempo behind an authenticating proxy before exposing
  them beyond localhost.
- Prometheus is generated with `--web.enable-lifecycle`; the reload endpoint is
  unauthenticated. Keep Prometheus on loopback or disable the flag behind a
  proxy.
- Loki/Tempo generated configs have authentication disabled.
- The alert sink logs webhook payloads; do not put secrets or prompts in alert
  annotations.
- Images are pinned to exact tags but not digests.
- Tests use a throwaway in-process password for Compose syntax validation; it is
  not a deployment credential and is never persisted.

See [docs/security.md](docs/security.md) for the full threat model and hardening
checklist.

## Dependency and image security

Dependencies are range-pinned in `pyproject.toml` and resolved in `uv.lock`.
Container images are exact tags selected on 2026-11-28; review and pin digests
for regulated environments. CI does not pull images or run services.

## Disclosure

Please allow the maintainer reasonable time to investigate and release a fix
before public disclosure. There is no bug bounty or guaranteed response SLA.