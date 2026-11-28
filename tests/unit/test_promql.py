from __future__ import annotations

import pytest

from gpu_inference_observability.promql import (
    PromQLValidationError,
    validate_expression,
    validate_expressions,
)


@pytest.mark.parametrize(
    "expression",
    [
        'up{job="dcgm-exporter"} == 0',
        'sum by (node_id) (DCGM_FI_DEV_GPU_UTIL{node_id=~"$node"})',
        "histogram_quantile(0.95, sum by (le, instance) "
        "(rate(vllm:e2e_request_latency_seconds_bucket[5m]))) > 30",
        '100 * node_filesystem_avail_bytes / node_filesystem_size_bytes{fstype!~"tmpfs|overlay"}',
        "sum(rate(nv_inference_request_failure[5m])) / "
        "clamp_min(sum(rate(nv_inference_request_success[5m])), 1e-9)",
        'ALERTS{alertstate=~"firing|pending"}',
        "time() - node_boot_time_seconds",
    ],
)
def test_valid_expressions(expression: str) -> None:
    validate_expression(expression)


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "sum(",
        "sum(up))",
        'up{job="x"',
        'up{job="x"}}',
        "up +",
        "sum by () (up)",
        "rate(up[5m)",
        "up[abc]",
        "or up",
        "sum(up,,1)",
    ],
)
def test_invalid_expressions(expression: str) -> None:
    with pytest.raises(PromQLValidationError):
        validate_expression(expression)


def test_validate_expressions_reports_first_error() -> None:
    with pytest.raises(PromQLValidationError):
        validate_expressions(["up", "sum(up", "up"])


def test_string_contents_are_not_parsed_as_syntax() -> None:
    validate_expression('up{job=~"a)b|c[d"} == 1')
    validate_expression('label_replace(up, "x", "$1", "job", "(.*)")')


def test_grafana_interval_variables_are_allowed_in_ranges() -> None:
    validate_expression("rate(node_cpu_seconds_total[$__rate_interval])")
