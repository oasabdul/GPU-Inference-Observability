# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `GpuMemoryPressureHigh` alert for sustained framebuffer usage above
  `spec.alerts.gpu_memory_used_ratio` (default `0.90` for 10 minutes), including
  a runbook and configurable warning threshold.
- **GPU memory pressure** panel on the `gpu-hardware` dashboard with thresholds
  driven by the same alert setting.

### Fixed

- The **SM and memory clocks** panel now uses Grafana's `mhz` unit for DCGM's
  megahertz values instead of labeling them as hertz.

## [0.1.0] - 2026-11-28

### Added

- Strict `pai/v1` `ObservabilityStack` configuration model with environment
  interpolation, unknown-key rejection, port/address checks, duplicate detection,
  and unsafe alert threshold bounds.
- `gpu-observability` CLI: `validate`, `render`, `up`, `down`, `status`,
  `targets`, `query`, `demo`, and `version`.
- Deterministic renderer for Compose, Prometheus scrape/rule files, multi-node
  `file_sd` targets, Grafana provisioning, six dashboards, OTel Collector, Loki,
  Tempo, Alertmanager, alert sink, and DCGM collector configuration.
- Six Grafana dashboards covering GPU hardware, server health, inference
  performance, model metrics, gateway performance, and infrastructure overview.
- Eighteen Prometheus alert rules with severity labels, templated thresholds, and
  anchored runbooks.
- Core/full Compose profiles with pinned images, loopback host bindings, GPU
  device reservation, and no default password.
- Generated three-node example and a GPU-free demo.
- Unit tests for validation, rendering, dashboards, alerts, targets, Compose
  syntax, CLI, and the demo; opt-in integration and GPU markers.
- Documentation for installation, configuration, architecture, usage, metrics,
  dashboards, alerts, multi-node deployment, troubleshooting, development,
  testing, and security.
- Apache-2.0 license, CI workflow, Makefile, and development lockfile.

### Security

- Grafana admin password required from `GRAFANA_ADMIN_PASSWORD` with a Compose
  `:?` guard; no committed default.
- UI/observability ports bind to `127.0.0.1` by default.
- Alert sink runs non-root with a read-only root filesystem.
- Remote-write URLs reject embedded credentials.

### Known limitations

- DCGM Exporter is pinned to 4.8.4 because 4.9.0 renames metrics and units.
- Triton has no end-to-end latency histogram in the selected metric set, so p95
  alerting covers vLLM/SGLang only.
- Gateway p95 assumes a Prometheus histogram; a summary leaves p95 empty.
- No TLS, SSO, RBAC, or multi-tenant isolation; use a reverse proxy.
- `promtool` rule validation is optional and skipped when unavailable.

[Unreleased]: https://github.com/oasabdul/GPU-Inference-Observability/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/oasabdul/GPU-Inference-Observability/releases/tag/v0.1.0