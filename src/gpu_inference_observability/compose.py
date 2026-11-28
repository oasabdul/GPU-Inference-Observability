"""Docker Compose stack generation with pinned images and profiles."""

from __future__ import annotations

from typing import Any

from .models import ObservabilityStack

PROMETHEUS_IMAGE = "prom/prometheus:v3.16.0"
GRAFANA_IMAGE = "grafana/grafana:13.3.2"
DCGM_IMAGE = "nvcr.io/nvidia/k8s/dcgm-exporter:4.6.1-4.8.4-distroless"
NODE_EXPORTER_IMAGE = "prom/node-exporter:v1.13.1"
OTEL_IMAGE = "otel/opentelemetry-collector-contrib:0.166.0"
LOKI_IMAGE = "grafana/loki:3.7.11"
TEMPO_IMAGE = "grafana/tempo:3.1.1"
ALERTMANAGER_IMAGE = "prom/alertmanager:v0.35.1"
ALERT_SINK_IMAGE = "python:3.12.16-alpine3.24"

IMAGES: dict[str, str] = {
    "prometheus": PROMETHEUS_IMAGE,
    "grafana": GRAFANA_IMAGE,
    "dcgm-exporter": DCGM_IMAGE,
    "node-exporter": NODE_EXPORTER_IMAGE,
    "otel-collector": OTEL_IMAGE,
    "loki": LOKI_IMAGE,
    "tempo": TEMPO_IMAGE,
    "alertmanager": ALERTMANAGER_IMAGE,
    "alert-sink": ALERT_SINK_IMAGE,
}


def _common(service: dict[str, Any]) -> dict[str, Any]:
    service.setdefault("restart", "unless-stopped")
    service.setdefault("networks", ["observability"])
    return service


def _prometheus(config: ObservabilityStack) -> dict[str, Any]:
    prom = config.spec.prometheus
    return _common(
        {
            "image": PROMETHEUS_IMAGE,
            "command": [
                "--config.file=/etc/prometheus/prometheus.yml",
                "--storage.tsdb.path=/prometheus",
                f"--storage.tsdb.retention.time={prom.retention}",
                "--web.listen-address=0.0.0.0:9090",
                "--web.enable-lifecycle",
                f"--web.external-url={prom.external_url}",
            ],
            "ports": ["${PROMETHEUS_BIND_ADDRESS:-127.0.0.1}:9090:9090"],
            "volumes": [
                "./prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro",
                "./prometheus/rules:/etc/prometheus/rules:ro",
                "./prometheus/targets:/etc/prometheus/targets:ro",
                "prometheus-data:/prometheus",
            ],
        }
    )


def _grafana(config: ObservabilityStack) -> dict[str, Any]:
    dashboards = config.spec.grafana.dashboards
    home = "infrastructure-overview" if "infrastructure-overview" in dashboards else dashboards[0]
    return _common(
        {
            "image": GRAFANA_IMAGE,
            "ports": [f"${{GRAFANA_BIND_ADDRESS:-127.0.0.1}}:{config.spec.grafana.port}:3000"],
            "environment": {
                "GF_SECURITY_ADMIN_USER": config.spec.grafana.admin_user,
                "GF_SECURITY_ADMIN_PASSWORD": (
                    "${GRAFANA_ADMIN_PASSWORD:?GRAFANA_ADMIN_PASSWORD must be set}"
                ),
                "GF_SERVER_ROOT_URL": "${GRAFANA_ROOT_URL:-http://localhost:3000}",
                "GF_AUTH_ANONYMOUS_ENABLED": "false",
                "GF_USERS_ALLOW_SIGN_UP": "false",
                "GF_ANALYTICS_REPORTING_ENABLED": "false",
                "GF_ANALYTICS_CHECK_FOR_UPDATES": "false",
                "GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH": (
                    f"/var/lib/grafana/dashboards/{home}.json"
                ),
            },
            "depends_on": ["prometheus"],
            "volumes": [
                "./grafana/provisioning:/etc/grafana/provisioning:ro",
                "./grafana/dashboards:/var/lib/grafana/dashboards:ro",
                "grafana-data:/var/lib/grafana",
            ],
        }
    )


def _dcgm(config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": DCGM_IMAGE,
            "command": ["-f", "/etc/dcgm-exporter/counters.csv"],
            "ports": ["${PAI_EXPORTER_BIND_ADDRESS:-127.0.0.1}:9400:9400"],
            "environment": {
                "NVIDIA_VISIBLE_DEVICES": "${NVIDIA_VISIBLE_DEVICES:-all}",
                "NVIDIA_DRIVER_CAPABILITIES": "compute,utility",
            },
            "volumes": [
                "./dcgm-exporter/counters.csv:/etc/dcgm-exporter/counters.csv:ro",
            ],
            "deploy": {
                "resources": {
                    "reservations": {
                        "devices": [
                            {
                                "driver": "nvidia",
                                "count": "all",
                                "capabilities": ["gpu"],
                            }
                        ]
                    }
                }
            },
        }
    )


def _node_exporter(_config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": NODE_EXPORTER_IMAGE,
            "command": [
                "--path.rootfs=/host",
                "--collector.filesystem.mount-points-exclude="
                "^/(dev|proc|sys|var/lib/docker/.+)($|/)",
            ],
            "pid": "host",
            "ports": ["${PAI_EXPORTER_BIND_ADDRESS:-127.0.0.1}:9100:9100"],
            "volumes": ["/:/host:ro,rslave"],
        }
    )


def _otel(config: ObservabilityStack) -> dict[str, Any]:
    otel = config.spec.otel
    return _common(
        {
            "image": OTEL_IMAGE,
            "command": ["--config=/etc/otelcol-contrib/config.yaml"],
            "ports": [
                f"${{OTEL_BIND_ADDRESS:-127.0.0.1}}:{otel.otlp_http_port}:{otel.otlp_http_port}",
                f"${{OTEL_BIND_ADDRESS:-127.0.0.1}}:{otel.otlp_grpc_port}:{otel.otlp_grpc_port}",
            ],
            "volumes": [
                "./otel/config.yaml:/etc/otelcol-contrib/config.yaml:ro",
            ],
        }
    )


def _loki(_config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": LOKI_IMAGE,
            "command": ["-target=all", "-config.file=/etc/loki/loki.yaml"],
            "ports": ["${LOKI_BIND_ADDRESS:-127.0.0.1}:3100:3100"],
            "volumes": [
                "./loki/loki.yaml:/etc/loki/loki.yaml:ro",
                "loki-data:/loki",
            ],
            "profiles": ["full"],
        }
    )


def _tempo(_config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": TEMPO_IMAGE,
            "command": ["-target=all", "-config.file=/etc/tempo/tempo.yaml"],
            "ports": ["${TEMPO_BIND_ADDRESS:-127.0.0.1}:3200:3200"],
            "volumes": [
                "./tempo/tempo.yaml:/etc/tempo/tempo.yaml:ro",
                "tempo-data:/var/tempo",
            ],
            "profiles": ["full"],
        }
    )


def _alertmanager(_config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": ALERTMANAGER_IMAGE,
            "command": [
                "--config.file=/etc/alertmanager/alertmanager.yml",
                "--storage.path=/alertmanager",
                "--web.listen-address=0.0.0.0:9093",
            ],
            "ports": ["${ALERTMANAGER_BIND_ADDRESS:-127.0.0.1}:9093:9093"],
            "volumes": [
                "./alertmanager/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro",
                "alertmanager-data:/alertmanager",
            ],
            "depends_on": ["alert-sink"],
            "profiles": ["full"],
        }
    )


def _alert_sink(_config: ObservabilityStack) -> dict[str, Any]:
    return _common(
        {
            "image": ALERT_SINK_IMAGE,
            "command": ["python", "/app/server.py"],
            "user": "65534:65534",
            "read_only": True,
            "environment": {"PYTHONDONTWRITEBYTECODE": "1"},
            "volumes": ["./alert-sink/server.py:/app/server.py:ro"],
            "healthcheck": {
                "test": [
                    "CMD",
                    "python",
                    "-c",
                    (
                        "import urllib.request; "
                        "urllib.request.urlopen('http://127.0.0.1:9099/healthz', timeout=2)"
                    ),
                ],
                "interval": "30s",
                "timeout": "5s",
                "retries": 3,
            },
            "profiles": ["full"],
        }
    )


def expected_services(config: ObservabilityStack) -> list[str]:
    """Return services that can run for this configuration."""

    services = ["prometheus", "grafana", "dcgm-exporter", "node-exporter"]
    if config.spec.otel.enabled:
        services.append("otel-collector")
    if config.spec.otel.enabled and config.spec.otel.logs_enabled:
        services.append("loki")
    if config.spec.otel.enabled and config.spec.otel.traces_enabled:
        services.append("tempo")
    services.extend(["alertmanager", "alert-sink"])
    return services


def build_compose(config: ObservabilityStack) -> dict[str, Any]:
    """Build the Compose document for the configured stack."""

    services: dict[str, Any] = {
        "prometheus": _prometheus(config),
        "grafana": _grafana(config),
        "dcgm-exporter": _dcgm(config),
        "node-exporter": _node_exporter(config),
    }
    if config.spec.otel.enabled:
        services["otel-collector"] = _otel(config)
        if config.spec.otel.logs_enabled:
            services["loki"] = _loki(config)
        if config.spec.otel.traces_enabled:
            services["tempo"] = _tempo(config)
    services["alertmanager"] = _alertmanager(config)
    services["alert-sink"] = _alert_sink(config)

    volumes: dict[str, Any] = {
        "prometheus-data": {},
        "grafana-data": {},
        "alertmanager-data": {},
    }
    if config.spec.otel.enabled and config.spec.otel.logs_enabled:
        volumes["loki-data"] = {}
    if config.spec.otel.enabled and config.spec.otel.traces_enabled:
        volumes["tempo-data"] = {}

    return {
        "name": f"pai-obs-{config.metadata.name}",
        "services": services,
        "volumes": volumes,
        "networks": {"observability": {"driver": "bridge"}},
    }
