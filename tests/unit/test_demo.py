from __future__ import annotations

import io
from pathlib import Path

from rich.console import Console

from gpu_inference_observability.config import load_config_text
from gpu_inference_observability.demo import demo_config_dict, run_demo


def test_demo_config_is_valid() -> None:
    from gpu_inference_observability.models import ObservabilityStack

    config = ObservabilityStack.model_validate(demo_config_dict())
    assert len(config.spec.nodes) == 3
    assert len(config.spec.inference) == 3
    assert len(config.spec.gateway) == 1


def test_demo_renders_without_gpu_or_docker(tmp_path: Path) -> None:
    output = tmp_path / "demo"
    buffer = io.StringIO()
    result = run_demo(output_dir=output, console=Console(file=buffer, width=120))
    text = buffer.getvalue()

    assert result.output_dir == output
    assert result.rule_count == 18
    assert len(result.rendered.dashboards) == 6
    assert (output / "compose.yaml").is_file()
    assert (output / "grafana/dashboards/infrastructure-overview.json").is_file()
    assert (output / "prometheus/rules/gpu.yml").is_file()
    assert result.compose_check.status in {"passed", "skipped"}
    assert "GPU inference observability demo" in text
    assert "Prometheus" in text
    assert "Grafana" in text
    assert "No secret was generated" in text
    assert "GRAFANA_ADMIN_PASSWORD" in text
    assert not (output / ".env").exists()


def test_demo_config_loads_from_yaml() -> None:
    import yaml

    config = load_config_text(yaml.safe_dump(demo_config_dict()), source="<demo-test>")
    assert config.spec.alerts.p95_latency_seconds == 30
