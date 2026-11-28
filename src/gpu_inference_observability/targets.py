"""Prometheus ``file_sd`` target generation for multi-node monitoring."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Node, ObservabilityStack
from .utils import canonical_json, format_host_port


def _node_match(address: str, nodes: list[Node]) -> Node | None:
    host = _host_only(address)
    for node in nodes:
        if node.address.casefold().rstrip(".") == host.casefold().rstrip("."):
            return node
    return None


def _host_only(address: str) -> str:
    if address.startswith("["):
        end = address.find("]")
        return address[1:end]
    return address.rsplit(":", 1)[0]


def _labels(node: Node | None, stack_name: str, **extra: str) -> dict[str, str]:
    labels: dict[str, str] = {}
    if node is not None:
        labels.update(node.labels)
        labels["node_id"] = node.node_id
    labels.update(extra)
    labels["stack"] = stack_name
    return dict(sorted(labels.items()))


def _group(target: str, labels: dict[str, str]) -> dict[str, object]:
    return {"targets": [target], "labels": labels}


@dataclass
class TargetPlan:
    """All file_sd groups generated from one configuration."""

    dcgm: list[dict[str, object]] = field(default_factory=list)
    node: list[dict[str, object]] = field(default_factory=list)
    inference: dict[str, list[dict[str, object]]] = field(default_factory=dict)
    gateway: dict[str, list[dict[str, object]]] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        return {
            "dcgm_targets": len(self.dcgm),
            "node_targets": len(self.node),
            "inference_targets": sum(len(groups) for groups in self.inference.values()),
            "gateway_targets": sum(len(groups) for groups in self.gateway.values()),
        }

    def files(self) -> dict[str, str]:
        """Return relative path -> JSON document for every target file."""

        files: dict[str, str] = {
            "prometheus/targets/dcgm-exporter.json": canonical_json(self.dcgm),
            "prometheus/targets/node-exporter.json": canonical_json(self.node),
        }
        for name, groups in self.inference.items():
            files[f"prometheus/targets/inference-{name}.json"] = canonical_json(groups)
        for name, groups in self.gateway.items():
            files[f"prometheus/targets/gateway-{name}.json"] = canonical_json(groups)
        return files


def build_targets(config: ObservabilityStack) -> TargetPlan:
    """Build DCGM, node, inference, and gateway file_sd groups."""

    stack_name = config.metadata.name
    nodes = config.spec.nodes
    plan = TargetPlan()

    for node in nodes:
        node_labels = _labels(node, stack_name)
        plan.dcgm.append(_group(format_host_port(node.address, node.dcgm_port), node_labels))
        plan.node.append(
            _group(
                format_host_port(node.address, node.node_exporter_port),
                _labels(node, stack_name),
            )
        )

    for target in config.spec.inference:
        node = _node_match(target.address, nodes)
        plan.inference[target.name] = [
            _group(
                target.address,
                _labels(node, stack_name, inference=target.name, engine=target.engine),
            )
        ]

    for gateway in config.spec.gateway:
        node = _node_match(gateway.address, nodes)
        plan.gateway[gateway.name] = [
            _group(
                gateway.address,
                _labels(node, stack_name, gateway_name=gateway.name),
            )
        ]

    return plan
