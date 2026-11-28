"""Small shared helpers for validation and rendering."""

from __future__ import annotations

import ipaddress
import json
import math
import re
from typing import Any

_DURATION_PART = re.compile(r"(\d+)(ms|s|m|h|d|w|y)")
_DURATION_UNITS = {
    "ms": 0.001,
    "s": 1.0,
    "m": 60.0,
    "h": 3600.0,
    "d": 86400.0,
    "w": 604800.0,
    "y": 31536000.0,
}
_DURATION_RE = re.compile(r"^(?:\d+(?:ms|s|m|h|d|w|y))+$")


def parse_duration_seconds(value: str) -> float:
    """Parse a Prometheus-style duration such as ``15s``, ``1h30m`` or ``15d``.

    Raises:
        ValueError: if the string is not a valid non-zero duration.
    """

    if not value or not _DURATION_RE.fullmatch(value):
        raise ValueError(
            "must be a Prometheus duration built from ms, s, m, h, d, w, y "
            "(for example 15s, 5m, 1h30m, 15d)"
        )
    total = 0.0
    for amount, unit in _DURATION_PART.findall(value):
        total += int(amount) * _DURATION_UNITS[unit]
    if total <= 0:
        raise ValueError("duration must be greater than zero")
    return total


def format_number(value: float | int) -> str:
    """Format a number for safe inclusion in a PromQL expression."""

    if isinstance(value, bool):  # bool is an int subclass; reject it explicitly
        raise TypeError("boolean thresholds are not supported")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("thresholds must be finite")
    if number.is_integer():
        return str(int(number))
    formatted = f"{number:.6f}".rstrip("0").rstrip(".")
    return formatted or "0"


def canonical_json(value: Any) -> str:
    """Serialize JSON deterministically with a trailing newline."""

    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def format_host_port(host: str, port: int) -> str:
    """Format a host and port for Prometheus, bracketing IPv6 literals."""

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return f"{host}:{port}"
    if address.version == 6:
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def job_name(prefix: str, name: str) -> str:
    """Return a deterministic Prometheus job name for a configured target."""

    return f"{prefix}-{name}"
