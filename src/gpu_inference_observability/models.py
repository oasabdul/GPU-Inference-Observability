"""Strict configuration model for the observability stack (``pai/v1``)."""

from __future__ import annotations

import ipaddress
import math
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .utils import parse_duration_seconds

DASHBOARD_IDS: tuple[str, ...] = (
    "gpu-hardware",
    "server-health",
    "inference-performance",
    "model-metrics",
    "gateway-performance",
    "infrastructure-overview",
)

DashboardId = Literal[
    "gpu-hardware",
    "server-health",
    "inference-performance",
    "model-metrics",
    "gateway-performance",
    "infrastructure-overview",
]

Engine = Literal["vllm", "sglang", "triton"]

SLUG = r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
TARGET_NAME = r"^[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])$"

# Host ports bound by this stack. Used to reject ambiguous Compose port maps.
FIXED_HOST_PORTS: dict[int, str] = {
    9090: "Prometheus",
    9400: "DCGM exporter",
    9100: "node-exporter",
    3100: "Loki",
    3200: "Tempo",
    9093: "Alertmanager",
}

_RESERVED_NODE_LABELS = {
    "job",
    "instance",
    "node_id",
    "inference",
    "engine",
    "gateway_name",
}


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def validate_host(host: str, *, field: str = "address") -> str:
    """Validate a bare hostname or IP address (no scheme, port or path)."""

    value = host.strip()
    if not value:
        raise ValueError(f"{field} must not be empty")
    if any(char.isspace() for char in value):
        raise ValueError(f"{field} must not contain whitespace")
    if "://" in value or "/" in value or "?" in value or "#" in value or "@" in value:
        raise ValueError(f"{field} must be a bare hostname or IP address, not a URL or path")
    if _is_ip(value):
        return value
    if ":" in value:
        raise ValueError(
            f"{field} must not include a port; use the dedicated port fields where available"
        )
    candidate = value[:-1] if value.endswith(".") else value
    if not candidate or len(candidate) > 253:
        raise ValueError(f"{field} is not a valid hostname")
    labels = candidate.split(".")
    if any(
        not label
        or len(label) > 63
        or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?", label)
        for label in labels
    ):
        raise ValueError(f"{field} is not a valid hostname or IP address")
    return value


def validate_host_port(value: str, *, field: str = "address") -> str:
    """Validate ``host:port`` or ``[ipv6]:port`` without a scheme or path."""

    text = value.strip()
    if not text:
        raise ValueError(f"{field} must not be empty")
    if any(char.isspace() for char in text):
        raise ValueError(f"{field} must not contain whitespace")
    if "://" in text or "/" in text or "?" in text or "#" in text or "@" in text:
        raise ValueError(f"{field} must be host:port, not a URL or path")
    if text.startswith("["):
        match = re.fullmatch(r"\[([^\]]+)\]:(\d+)", text)
        if not match:
            raise ValueError(f"{field} must be [ipv6]:port")
        host, port_text = match.groups()
        if not _is_ip(host):
            raise ValueError(f"{field} contains an invalid IPv6 address")
    else:
        if text.count(":") != 1:
            raise ValueError(f"{field} must include exactly one host and port (use [ipv6]:port)")
        host, port_text = text.rsplit(":", 1)
        if ":" in host:
            raise ValueError(f"{field} must bracket IPv6 literals, for example [::1]:8000")
        validate_host(host, field=field)
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ValueError(f"{field} has a non-numeric port") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"{field} port must be between 1 and 65535")
    return text


def validate_http_url(value: str, *, field: str = "url") -> str:
    """Validate an HTTP(S) URL without credentials, query or fragment."""

    text = value.strip()
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"}:
        raise ValueError(f"{field} must use http or https")
    if parts.username or parts.password:
        raise ValueError(f"{field} must not embed credentials; use a secret manager or proxy")
    if not parts.hostname:
        raise ValueError(f"{field} must include a hostname")
    if parts.query or parts.fragment:
        raise ValueError(f"{field} must not include a query string or fragment")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError(f"{field} has an invalid port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError(f"{field} has an invalid port")
    return text


def _validate_metrics_path(value: str) -> str:
    path = value.strip()
    if not path.startswith("/"):
        raise ValueError("metrics_path must start with '/'")
    if "?" in path or "#" in path or any(char.isspace() for char in path):
        raise ValueError("metrics_path must not contain whitespace, query strings or fragments")
    if ".." in path:
        raise ValueError("metrics_path must not contain '..'")
    if len(path) > 256:
        raise ValueError("metrics_path must be at most 256 characters")
    return path


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Metadata(StrictModel):
    name: Annotated[str, StringConstraints(pattern=SLUG)]


class Node(StrictModel):
    node_id: Annotated[str, StringConstraints(pattern=SLUG)]
    address: str
    labels: dict[str, str] = Field(default_factory=dict)
    dcgm_port: int = Field(default=9400, ge=1, le=65535)
    node_exporter_port: int = Field(default=9100, ge=1, le=65535)

    @field_validator("address")
    @classmethod
    def _address(cls, value: str) -> str:
        return validate_host(value, field="node address")

    @field_validator("labels")
    @classmethod
    def _labels(cls, value: dict[str, str]) -> dict[str, str]:
        for key, label_value in value.items():
            if not re.fullmatch(r"[a-z_][a-z0-9_]{0,31}", key):
                raise ValueError(
                    f"label key {key!r} must be lowercase snake_case, at most 32 characters"
                )
            if key in _RESERVED_NODE_LABELS or key.startswith("__"):
                raise ValueError(f"label key {key!r} is reserved by the observability stack")
            if not label_value:
                raise ValueError(f"label {key!r} must not be empty")
            if len(label_value) > 128 or any(char in label_value for char in "\r\n"):
                raise ValueError(f"label {key!r} must be at most 128 characters on one line")
        return value

    @model_validator(mode="after")
    def _ports(self) -> Node:
        if self.dcgm_port == self.node_exporter_port:
            raise ValueError("dcgm_port and node_exporter_port must differ on the same node")
        return self


class InferenceTarget(StrictModel):
    name: Annotated[str, StringConstraints(pattern=TARGET_NAME)]
    engine: Engine
    address: str
    metrics_path: str = "/metrics"

    @field_validator("address")
    @classmethod
    def _address(cls, value: str) -> str:
        return validate_host_port(value, field="inference address")

    @field_validator("metrics_path")
    @classmethod
    def _metrics_path(cls, value: str) -> str:
        return _validate_metrics_path(value)


class GatewayTarget(StrictModel):
    name: Annotated[str, StringConstraints(pattern=TARGET_NAME)]
    address: str
    metrics_path: str = "/metrics"

    @field_validator("address")
    @classmethod
    def _address(cls, value: str) -> str:
        return validate_host_port(value, field="gateway address")

    @field_validator("metrics_path")
    @classmethod
    def _metrics_path(cls, value: str) -> str:
        return _validate_metrics_path(value)


class PrometheusConfig(StrictModel):
    retention: str = "15d"
    scrape_interval: str = "15s"
    evaluation_interval: str = "15s"
    external_url: str = "http://localhost:9090"
    remote_write_url: str | None = None

    @field_validator("retention", "scrape_interval", "evaluation_interval")
    @classmethod
    def _duration(cls, value: str) -> str:
        parse_duration_seconds(value)
        return value

    @field_validator("scrape_interval", "evaluation_interval")
    @classmethod
    def _interval_floor(cls, value: str) -> str:
        if parse_duration_seconds(value) < 1:
            raise ValueError("scrape_interval and evaluation_interval must be at least 1s")
        return value

    @field_validator("external_url")
    @classmethod
    def _external_url(cls, value: str) -> str:
        return validate_http_url(value, field="prometheus.external_url")

    @field_validator("remote_write_url")
    @classmethod
    def _remote_write_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_http_url(value, field="prometheus.remote_write_url")


class GrafanaConfig(StrictModel):
    port: int = Field(default=3000, ge=1, le=65535)
    admin_user: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,64}$")] = "admin"
    dashboards: list[DashboardId] = Field(default_factory=lambda: list(DASHBOARD_IDS), min_length=1)

    @field_validator("dashboards")
    @classmethod
    def _dashboard_ids(cls, value: list[DashboardId]) -> list[DashboardId]:
        if len(set(value)) != len(value):
            raise ValueError("grafana.dashboards must not contain duplicate dashboard IDs")
        return value


class AlertThresholds(StrictModel):
    gpu_temperature_c: float = 85
    gpu_memory_free_ratio: float = 0.05
    gpu_memory_used_ratio: float = 0.90
    gpu_power_ratio: float = 1.1
    request_failure_ratio: float = 0.05
    p95_latency_seconds: float = 30
    disk_free_ratio: float = 0.10
    queue_depth: int = 32

    @field_validator("gpu_temperature_c")
    @classmethod
    def _temperature(cls, value: float) -> float:
        if not math.isfinite(value) or not 50 <= value <= 100:
            raise ValueError(
                "gpu_temperature_c must be between 50 and 100; higher values are unsafe "
                "and lower values cause alert noise"
            )
        return value

    @field_validator("gpu_memory_free_ratio")
    @classmethod
    def _memory_free_ratio(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.01 <= value <= 0.50:
            raise ValueError("gpu_memory_free_ratio must be between 0.01 and 0.50")
        return value

    @field_validator("gpu_memory_used_ratio")
    @classmethod
    def _memory_used_ratio(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.50 <= value <= 0.99:
            raise ValueError("gpu_memory_used_ratio must be between 0.50 and 0.99")
        return value

    @field_validator("gpu_power_ratio")
    @classmethod
    def _power_ratio(cls, value: float) -> float:
        if not math.isfinite(value) or not 1.0 <= value <= 2.0:
            raise ValueError("gpu_power_ratio must be between 1.0 and 2.0")
        return value

    @field_validator("request_failure_ratio")
    @classmethod
    def _failure_ratio(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.001 <= value <= 0.50:
            raise ValueError("request_failure_ratio must be between 0.001 and 0.50")
        return value

    @field_validator("p95_latency_seconds")
    @classmethod
    def _latency(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.1 <= value <= 600:
            raise ValueError("p95_latency_seconds must be between 0.1 and 600")
        return value

    @field_validator("disk_free_ratio")
    @classmethod
    def _disk_free_ratio(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.01 <= value <= 0.50:
            raise ValueError("disk_free_ratio must be between 0.01 and 0.50")
        return value

    @field_validator("queue_depth")
    @classmethod
    def _queue_depth(cls, value: int) -> int:
        if not 1 <= value <= 10000:
            raise ValueError("queue_depth must be between 1 and 10000")
        return value


class OtelConfig(StrictModel):
    enabled: bool = True
    otlp_http_port: int = Field(default=4318, ge=1, le=65535)
    otlp_grpc_port: int = Field(default=4317, ge=1, le=65535)
    metrics_port: int = Field(default=8889, ge=1, le=65535)
    telemetry_port: int = Field(default=8888, ge=1, le=65535)
    logs_enabled: bool = True
    traces_enabled: bool = True
    memory_limit_mib: int = Field(default=512, ge=64, le=8192)

    @model_validator(mode="after")
    def _unique_ports(self) -> OtelConfig:
        ports = [
            self.otlp_http_port,
            self.otlp_grpc_port,
            self.metrics_port,
            self.telemetry_port,
        ]
        if len(set(ports)) != len(ports):
            raise ValueError("otel ports must be distinct")
        return self


class Spec(StrictModel):
    prometheus: PrometheusConfig = Field(default_factory=PrometheusConfig)
    grafana: GrafanaConfig = Field(default_factory=GrafanaConfig)
    nodes: list[Node] = Field(min_length=1)
    inference: list[InferenceTarget] = Field(default_factory=list)
    gateway: list[GatewayTarget] = Field(default_factory=list)
    alerts: AlertThresholds = Field(default_factory=AlertThresholds)
    otel: OtelConfig = Field(default_factory=OtelConfig)

    @model_validator(mode="after")
    def _cross_checks(self) -> Spec:
        node_ids = [node.node_id for node in self.nodes]
        if len(set(node_ids)) != len(node_ids):
            raise ValueError("duplicate node_id values are not allowed")

        addresses = [node.address.casefold().rstrip(".") for node in self.nodes]
        if len(set(addresses)) != len(addresses):
            raise ValueError("duplicate node addresses are not allowed")

        inference_names = [target.name for target in self.inference]
        if len(set(inference_names)) != len(inference_names):
            raise ValueError("duplicate inference target names are not allowed")
        inference_endpoints = [(target.address, target.metrics_path) for target in self.inference]
        if len(set(inference_endpoints)) != len(inference_endpoints):
            raise ValueError("duplicate inference address/metrics_path pairs are not allowed")

        gateway_names = [target.name for target in self.gateway]
        if len(set(gateway_names)) != len(gateway_names):
            raise ValueError("duplicate gateway target names are not allowed")
        gateway_endpoints = [(target.address, target.metrics_path) for target in self.gateway]
        if len(set(gateway_endpoints)) != len(gateway_endpoints):
            raise ValueError("duplicate gateway address/metrics_path pairs are not allowed")

        if self.grafana.port in FIXED_HOST_PORTS:
            raise ValueError(
                f"grafana.port {self.grafana.port} conflicts with "
                f"{FIXED_HOST_PORTS[self.grafana.port]}"
            )

        if self.otel.enabled:
            for name, port in (
                ("otel.otlp_http_port", self.otel.otlp_http_port),
                ("otel.otlp_grpc_port", self.otel.otlp_grpc_port),
                ("otel.metrics_port", self.otel.metrics_port),
                ("otel.telemetry_port", self.otel.telemetry_port),
            ):
                if port in FIXED_HOST_PORTS:
                    raise ValueError(f"{name} {port} conflicts with {FIXED_HOST_PORTS[port]}")
                if port == self.grafana.port:
                    raise ValueError(f"{name} {port} conflicts with grafana.port")
        return self


class ObservabilityStack(StrictModel):
    apiVersion: Literal["pai/v1"]
    kind: Literal["ObservabilityStack"]
    metadata: Metadata
    spec: Spec
