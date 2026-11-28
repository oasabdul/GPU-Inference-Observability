"""Grafana datasource and dashboard provisioning files."""

from __future__ import annotations

from typing import Any

from .models import ObservabilityStack


def build_datasources(config: ObservabilityStack) -> dict[str, Any]:
    """Provision Prometheus always and Loki/Tempo when their pipelines are enabled."""

    datasources: list[dict[str, Any]] = [
        {
            "name": "Prometheus",
            "uid": "prometheus",
            "type": "prometheus",
            "access": "proxy",
            "url": "http://prometheus:9090",
            "isDefault": True,
            "jsonData": {
                "httpMethod": "POST",
                "timeInterval": config.spec.prometheus.scrape_interval,
                "prometheusType": "Prometheus",
                "prometheusVersion": "3.16.0",
                "manageAlerts": True,
            },
        }
    ]
    if config.spec.otel.enabled and config.spec.otel.logs_enabled:
        datasources.append(
            {
                "name": "Loki",
                "uid": "loki",
                "type": "loki",
                "access": "proxy",
                "url": "http://loki:3100",
                "jsonData": {"maxLines": 1000},
            }
        )
    if config.spec.otel.enabled and config.spec.otel.traces_enabled:
        datasources.append(
            {
                "name": "Tempo",
                "uid": "tempo",
                "type": "tempo",
                "access": "proxy",
                "url": "http://tempo:3200",
                "jsonData": {"nodeGraph": {"enabled": True}},
            }
        )
    return {"apiVersion": 1, "datasources": datasources}


def build_dashboard_provider() -> dict[str, Any]:
    return {
        "apiVersion": 1,
        "providers": [
            {
                "name": "Private AI",
                "orgId": 1,
                "folder": "Private AI",
                "type": "file",
                "disableDeletion": True,
                "updateIntervalSeconds": 30,
                "allowUiUpdates": False,
                "options": {
                    "path": "/var/lib/grafana/dashboards",
                    "foldersFromFilesStructure": False,
                },
            }
        ],
    }
