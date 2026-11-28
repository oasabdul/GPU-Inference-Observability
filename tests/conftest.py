from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from gpu_inference_observability.config import load_config_text
from gpu_inference_observability.demo import demo_config_dict
from gpu_inference_observability.models import ObservabilityStack
from gpu_inference_observability.render import render


@pytest.fixture
def config_dict() -> dict:
    return copy.deepcopy(demo_config_dict())


@pytest.fixture
def stack(config_dict: dict) -> ObservabilityStack:
    return ObservabilityStack.model_validate(config_dict)


@pytest.fixture
def config_file(tmp_path: Path, config_dict: dict) -> Path:
    path = tmp_path / "stack.yaml"
    path.write_text(yaml.safe_dump(config_dict, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture
def rendered(tmp_path: Path, stack: ObservabilityStack):
    return render(stack, tmp_path / "rendered")


def dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False)


def load(data: dict) -> ObservabilityStack:
    return load_config_text(dump(data), source="<test>")


def parse_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def parse_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)
