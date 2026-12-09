from __future__ import annotations

import json

import pytest

from gpu_inference_observability.models import (
    GatewayTarget,
    InferenceTarget,
    Node,
    ObservabilityStack,
)
from gpu_inference_observability.targets import build_targets
from gpu_inference_observability.utils import format_host_port


def test_three_node_targets(stack: ObservabilityStack) -> None:
    plan = build_targets(stack)
    assert plan.counts() == {
        "dcgm_targets": 3,
        "node_targets": 3,
        "inference_targets": 3,
        "gateway_targets": 1,
    }
    assert plan.dcgm[0]["targets"] == ["10.0.0.11:9400"]
    assert plan.node[0]["targets"] == ["10.0.0.11:9100"]
    assert plan.dcgm[0]["labels"]["node_id"] == "gpu-01"
    assert plan.dcgm[0]["labels"]["site"] == "dc1"
    assert plan.dcgm[0]["labels"]["gpu_model"] == "rtx-pro-6000-blackwell"


def test_inference_target_inherits_node_labels(stack: ObservabilityStack) -> None:
    plan = build_targets(stack)
    vllm = plan.inference["vllm-main"][0]
    assert vllm["targets"] == ["10.0.0.11:8000"]
    assert vllm["labels"]["inference"] == "vllm-main"
    assert vllm["labels"]["engine"] == "vllm"
    assert vllm["labels"]["node_id"] == "gpu-01"
    assert vllm["labels"]["site"] == "dc1"


def test_gateway_target_has_gateway_name_and_no_node(stack: ObservabilityStack) -> None:
    plan = build_targets(stack)
    gateway = plan.gateway["private-gateway"][0]
    assert gateway["targets"] == ["10.0.0.10:8080"]
    assert gateway["labels"]["gateway_name"] == "private-gateway"
    assert "node_id" not in gateway["labels"]


def test_ipv6_targets_inherit_node_labels(stack: ObservabilityStack) -> None:
    config = stack.model_copy(deep=True)
    config.spec.nodes = [Node(node_id="gpu-ipv6", address="2001:db8::10", labels={"site": "dc2"})]
    config.spec.inference = [
        InferenceTarget(name="vllm-ipv6", engine="vllm", address="[2001:db8::10]:8000")
    ]
    config.spec.gateway = [GatewayTarget(name="gw-ipv6", address="[2001:db8::10]:8080")]

    plan = build_targets(config)

    assert plan.dcgm[0]["targets"] == ["[2001:db8::10]:9400"]
    inference = plan.inference["vllm-ipv6"][0]
    assert inference["targets"] == ["[2001:db8::10]:8000"]
    assert inference["labels"]["node_id"] == "gpu-ipv6"
    assert inference["labels"]["site"] == "dc2"
    gateway = plan.gateway["gw-ipv6"][0]
    assert gateway["labels"]["node_id"] == "gpu-ipv6"
    assert gateway["labels"]["site"] == "dc2"


def test_target_files_are_valid_json(rendered) -> None:
    target_files = [item.path for item in rendered.files if item.kind == "prometheus-targets"]
    assert len(target_files) == 6
    for relative in target_files:
        data = json.loads((rendered.output_dir / relative).read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert data
        for group in data:
            assert set(group) == {"targets", "labels"}
            assert group["targets"]
            assert isinstance(group["labels"], dict)
            assert "job" not in group["labels"]
            assert "instance" not in group["labels"]


def test_target_labels_are_sorted(rendered) -> None:
    path = rendered.output_dir / "prometheus/targets/dcgm-exporter.json"
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    labels = list(data[0]["labels"])
    assert labels == sorted(labels)
    assert text.endswith("\n")


@pytest.mark.parametrize(
    ("host", "port", "expected"),
    [
        ("10.0.0.11", 9400, "10.0.0.11:9400"),
        ("gpu-01.example", 9100, "gpu-01.example:9100"),
        ("::1", 9400, "[::1]:9400"),
        ("2001:db8::5", 9100, "[2001:db8::5]:9100"),
    ],
)
def test_format_host_port(host: str, port: int, expected: str) -> None:
    assert format_host_port(host, port) == expected
