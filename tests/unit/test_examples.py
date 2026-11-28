from __future__ import annotations

from pathlib import Path

import pytest

from gpu_inference_observability.config import load_config
from gpu_inference_observability.render import render

ROOT = Path(__file__).parents[2]


def test_examples_validate() -> None:
    paths = sorted((ROOT / "examples").glob("*.yaml"))
    assert paths
    for path in paths:
        config = load_config(path)
        assert config.spec.nodes


def test_three_node_example_shape() -> None:
    config = load_config(ROOT / "examples/three-node.yaml")
    assert config.metadata.name == "three-node"
    assert [node.node_id for node in config.spec.nodes] == ["gpu-01", "gpu-02", "gpu-03"]
    assert [target.engine for target in config.spec.inference] == ["vllm", "sglang", "triton"]
    assert config.spec.gateway[0].name == "private-gateway"
    assert len(config.spec.grafana.dashboards) == 6


def test_minimal_example_uses_defaults() -> None:
    config = load_config(ROOT / "examples/minimal.yaml")
    assert config.spec.grafana.port == 3000
    assert config.spec.alerts.disk_free_ratio == 0.10
    assert config.spec.gateway == []
    assert config.spec.inference[0].engine == "vllm"


def test_generated_example_matches_renderer(tmp_path: Path) -> None:
    generated = ROOT / "examples/generated"
    if not generated.exists():
        pytest.skip("examples/generated has not been rendered in this checkout")
    config = load_config(ROOT / "examples/three-node.yaml")
    fresh = render(config, tmp_path / "fresh")
    generated_files = {
        path.relative_to(generated).as_posix()
        for path in generated.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    fresh_files = {item.path for item in fresh.files}
    assert generated_files == fresh_files
    for relative in fresh_files:
        assert (generated / relative).read_bytes() == (fresh.output_dir / relative).read_bytes(), (
            f"stale generated file: {relative}; re-run make render"
        )


def test_generated_has_no_secret() -> None:
    generated = ROOT / "examples/generated"
    if not generated.exists():
        pytest.skip("examples/generated has not been rendered in this checkout")
    assert not (generated / ".env").exists()
    env_example = (generated / ".env.example").read_text(encoding="utf-8")
    assert "GRAFANA_ADMIN_PASSWORD=\n" in env_example
    compose = (generated / "compose.yaml").read_text(encoding="utf-8")
    assert "${GRAFANA_ADMIN_PASSWORD:?" in compose
    for line in env_example.splitlines():
        if line.startswith("GRAFANA_ADMIN_PASSWORD="):
            assert line == "GRAFANA_ADMIN_PASSWORD="
