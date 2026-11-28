"""Prometheus scrape configuration generation."""

from __future__ import annotations

from typing import Any

from .models import ObservabilityStack
from .utils import job_name


def _file_sd(filename: str) -> dict[str, Any]:
    return {
        "files": [f"/etc/prometheus/targets/{filename}"],
        "refresh_interval": "30s",
    }


def build_prometheus_config(config: ObservabilityStack) -> dict[str, Any]:
    """Build ``prometheus.yml`` for all configured targets."""

    scrape_configs: list[dict[str, Any]] = [
        {
            "job_name": "prometheus",
            "static_configs": [{"targets": ["localhost:9090"]}],
        },
        {
            "job_name": "dcgm-exporter",
            "file_sd_configs": [_file_sd("dcgm-exporter.json")],
        },
        {
            "job_name": "node-exporter",
            "file_sd_configs": [_file_sd("node-exporter.json")],
        },
    ]

    for target in config.spec.inference:
        job: dict[str, Any] = {
            "job_name": job_name("inference", target.name),
            "metrics_path": target.metrics_path,
            "file_sd_configs": [_file_sd(f"inference-{target.name}.json")],
        }
        if target.engine == "triton":
            # Triton uses ``model``/``version`` labels. Copy them to the vLLM /
            # SGLang naming so one Grafana model variable can span engines.
            job["metric_relabel_configs"] = [
                {
                    "action": "replace",
                    "source_labels": ["model"],
                    "target_label": "model_name",
                },
                {
                    "action": "replace",
                    "source_labels": ["version"],
                    "target_label": "model_version",
                },
            ]
        scrape_configs.append(job)

    for target in config.spec.gateway:
        scrape_configs.append(
            {
                "job_name": job_name("gateway", target.name),
                "metrics_path": target.metrics_path,
                "file_sd_configs": [_file_sd(f"gateway-{target.name}.json")],
            }
        )

    if config.spec.otel.enabled:
        scrape_configs.extend(
            [
                {
                    "job_name": "otel-collector",
                    "static_configs": [
                        {"targets": [f"otel-collector:{config.spec.otel.telemetry_port}"]}
                    ],
                },
                {
                    "job_name": "otel-metrics",
                    "static_configs": [
                        {"targets": [f"otel-collector:{config.spec.otel.metrics_port}"]}
                    ],
                },
            ]
        )

    result: dict[str, Any] = {
        "global": {
            "scrape_interval": config.spec.prometheus.scrape_interval,
            "evaluation_interval": config.spec.prometheus.evaluation_interval,
            "external_labels": {"stack": config.metadata.name},
        },
        "alerting": {
            "alertmanagers": [
                {
                    "static_configs": [
                        {"targets": ["alertmanager:9093"]},
                    ]
                }
            ]
        },
        "rule_files": ["/etc/prometheus/rules/*.yml"],
        "scrape_configs": scrape_configs,
    }

    if config.spec.prometheus.remote_write_url:
        result["remote_write"] = [{"url": config.spec.prometheus.remote_write_url}]

    return result
