# Security

## Scope and threat model

This package deploys an internal observability control plane for GPU inference.
It is assumed to run on a trusted management network, with GPU nodes and
inference runtimes reachable over a private network or VPN. It is not a
public-facing monitoring SaaS and does not implement tenant isolation, SSO, or
end-to-end encryption.

Threats explicitly considered:

- accidental exposure of Prometheus/Grafana/Loki/Tempo to the public internet
- a committed or default Grafana password
- credential leakage through generated config, logs, metrics labels, or the CLI
- alert payloads containing customer prompts or secrets
- a compromised exporter increasing cardinality or exhausting storage
- supply-chain drift from unpinned images

## Secrets

- There is no default Grafana password. Compose uses
  `${GRAFANA_ADMIN_PASSWORD:?GRAFANA_ADMIN_PASSWORD must be set}` and refuses to
  render a resolved config without a value.
- `GRAFANA_ADMIN_PASSWORD` is supplied by the operator at runtime. It is not
  accepted as a YAML field, not written by `render`, and not printed by the CLI.
- `.env.example` contains an empty value and comments; no real credentials.
- The validator does not echo input values in error messages, so a mistyped
  secret-like value is not printed in a `--json` error.
- The alert sink logs Alertmanager webhook payloads. Alert labels/annotations
  must not contain prompts, API keys, or raw authorization data.
- Remote write is URL-only in generated config. Do not embed credentials in
  `remote_write_url`; the validator rejects userinfo. Authenticated remote write
  requires a reviewed extension or secret-file mount.
- Query uses Prometheus's HTTP API without a token flag and does not log requests
  with credentials. Use a local port-forward or authenticated proxy.

## Network exposure

Default host bindings are loopback:

- Prometheus `127.0.0.1:9090`
- Grafana `127.0.0.1:3000`
- DCGM node exporter `127.0.0.1:9400` and node-exporter `127.0.0.1:9100`
- OTLP `127.0.0.1:4317/4318`
- Loki/Tempo/Alertmanager `127.0.0.1` in the full profile

`PAI_EXPORTER_BIND_ADDRESS` and the other `*_BIND_ADDRESS` variables are explicit
exposure decisions. Use firewall rules and a management network. Do not set
`0.0.0.0` on a host with a public interface.

The generated Prometheus command includes `--web.enable-lifecycle`, which allows
an unauthenticated `POST /-/reload` on the Prometheus HTTP listener. It is
loopback-bound by default. If you expose Prometheus, disable that flag or
authenticate at a reverse proxy.

Grafana disables anonymous access and sign-up. The admin username defaults to
`admin`, but the password is required and must be strong. The stack does not
provide TLS; terminate TLS and add authentication at a reverse proxy.

Loki and Tempo have no authentication enabled in their generated configs. They
are full-profile, loopback-bound services. Expose them only behind an
authenticating proxy.

## Containers

- The alert sink runs as UID/GID 65534 with a read-only root filesystem and a
  read-only script mount.
- DCGM Exporter uses a device reservation (`driver: nvidia`) rather than
  `privileged` or host networking.
- node-exporter mounts the host root filesystem read-only and uses host PID
  visibility for host metrics. It is intentionally privileged in visibility, not
  in the container-security sense; review before deploying on shared hosts.
- Services run as the upstream image's default user where possible. Grafana,
  Loki, Tempo, and Prometheus use their image defaults. Do not override to root
  without a reason.
- Images are pinned to exact tags. No `:latest` is generated. Pinning is not a
  substitute for digest pinning; a production deployment should review digests
  and use a mirror.

## Metrics and log privacy

- Dashboards query only operational metrics. They do not expose prompts,
  completions, request bodies, API keys, or authorization headers.
- Custom `pai_` metrics must not use request IDs, prompt text, API keys, or
  arbitrary user input as labels.
- OTel resource-constant-label conversion can accidentally add unbounded labels.
  Audit application resources before production.
- The alert sink logs the entire webhook JSON payload. Keep alert annotations
  free of sensitive data. Alertmanager's default route groups by alertname and
  severity.
- The generated JSON Lines alert log includes the timestamp, event name, and
  payload. It goes to stdout and is captured by Docker's log driver; configure
  log rotation and access controls.

## Supply chain

- Python dependencies are range-pinned in `pyproject.toml` and resolved in
  `uv.lock`; CI uses `uv sync --frozen`.
- Container images are exact tags selected on 2026-11-28. Image digests are not
  embedded in the Compose file; review and pin digests for regulated
  environments.
- CI does not pull images or start services. It builds the Python package and
  runs unit/Compose-config tests.
- Dependabot/automated dependency updates are not configured in this repository;
  dependency review is manual.

## Known limitations

- No TLS, SSO, RBAC, or multi-tenant isolation.
- No authentication on Prometheus, Loki, Tempo, or Alertmanager.
- No secret manager integration; `GRAFANA_ADMIN_PASSWORD` is an environment
  variable.
- No guarantee that every upstream metric label is bounded; gateway/runtime
  implementations must enforce their own cardinality policy.
- Fan/power/NVLink fields are hardware-dependent and may be absent.
- `promtool` validation is optional in CI; the fallback parser is conservative,
  not complete.
- Compose profiles are a deployment convenience, not a security boundary.

## Reporting a vulnerability

Do not open a public issue with exploit details. Use the private security channel
through which this repository was distributed, or the repository host's private
security advisory feature if one is enabled. Include:

- affected version/commit
- configuration relevant to reproduction
- steps and expected/actual behavior
- whether secrets or customer data may be exposed

You will receive an acknowledgement when the maintainer reviews the report. Do
not include real API keys, prompts, or customer data in the report; redact them.

## Hardening checklist

- [ ] `GRAFANA_ADMIN_PASSWORD` generated with a cryptographic RNG and stored in a
      secret manager or protected `.env`.
- [ ] Grafana/Prometheus/Loki/Tempo behind an authenticating TLS proxy.
- [ ] Host firewall restricts exporter ports to the monitoring subnet.
- [ ] Prometheus lifecycle endpoint not exposed.
- [ ] Remote write uses TLS and secret-file authentication.
- [ ] Alert annotations contain no prompts or credentials.
- [ ] Image digests reviewed and pinned for production.
- [ ] Docker log rotation configured for the alert sink and collectors.
- [ ] Retention sized for disk and privacy requirements.
- [ ] Access to the Docker socket and host rootfs mounts restricted to admins.