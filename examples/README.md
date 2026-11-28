# Examples

- `minimal.yaml` — one GPU node, one vLLM target, defaults for Prometheus,
  Grafana, alerts, and OTel.
- `three-node.yaml` — three GPU nodes with labels, vLLM/SGLang/Triton targets, a
  gateway, and all six dashboards. This is the source for `examples/generated`.
- `generated/` — the deterministic output of
  `gpu-observability render --config examples/three-node.yaml --output examples/generated`.
  Do not edit it by hand; re-render after changing the source YAML.

Validate any example without a GPU or Docker daemon:

```bash
uv run gpu-observability validate --config examples/three-node.yaml
```

The repository also validates the generated Compose file with:

```bash
GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 16)" \
  docker compose -f examples/generated/compose.yaml config
```