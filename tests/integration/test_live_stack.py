from __future__ import annotations

import os

import httpx
import pytest


@pytest.mark.integration
def test_live_stack_readiness() -> None:
    if os.environ.get("PAI_OBSERVABILITY_RUN_INTEGRATION") != "1":
        pytest.skip(
            "Set PAI_OBSERVABILITY_RUN_INTEGRATION=1 and start the stack to run live checks"
        )
    endpoints = {
        "prometheus": os.environ.get("PROMETHEUS_URL", "http://localhost:9090/-/ready"),
        "grafana": os.environ.get("GRAFANA_URL", "http://localhost:3000/api/health"),
    }
    for name, url in endpoints.items():
        response = httpx.get(url, timeout=10)
        assert response.status_code == 200, (name, response.status_code)


@pytest.mark.integration
def test_live_prometheus_has_expected_jobs() -> None:
    if os.environ.get("PAI_OBSERVABILITY_RUN_INTEGRATION") != "1":
        pytest.skip(
            "Set PAI_OBSERVABILITY_RUN_INTEGRATION=1 and start the stack to run live checks"
        )
    base = os.environ.get("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")
    response = httpx.get(f"{base}/api/v1/targets", timeout=10)
    response.raise_for_status()
    payload = response.json()
    jobs = {item["labels"]["job"] for item in payload["data"]["activeTargets"]}
    assert "prometheus" in jobs
    assert "dcgm-exporter" in jobs
    assert "node-exporter" in jobs
