from __future__ import annotations

import os
import re

import httpx
import pytest

REQUIRED_DCGM_SERIES = {
    "DCGM_FI_DEV_GPU_UTIL",
    "DCGM_FI_DEV_FB_FREE",
    "DCGM_FI_DEV_FB_USED",
    "DCGM_FI_DEV_GPU_TEMP",
    "DCGM_FI_DEV_XID_ERRORS",
    "DCGM_FI_DEV_POWER_USAGE",
}


@pytest.mark.gpu
def test_dcgm_exporter_exposes_expected_series() -> None:
    url = os.environ.get("DCGM_METRICS_URL")
    if not url:
        pytest.skip("Set DCGM_METRICS_URL (for example http://gpu-01:9400/metrics) to run")
    response = httpx.get(url, timeout=15)
    response.raise_for_status()
    text = response.text
    names = set(re.findall(r"^([A-Za-z_:][A-Za-z0-9_:]*)", text, flags=re.MULTILINE))
    missing = sorted(REQUIRED_DCGM_SERIES - names)
    assert not missing, f"missing DCGM series: {missing}"
