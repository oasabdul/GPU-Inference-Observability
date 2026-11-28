from __future__ import annotations

import json
from pathlib import Path

import yaml
from typer.testing import CliRunner

from gpu_inference_observability import cli
from gpu_inference_observability.compose import build_compose, expected_services
from gpu_inference_observability.dockercompose import ComposePs

runner = CliRunner()


def invoke(*args: str, env: dict[str, str] | None = None, input: str | None = None):
    return runner.invoke(cli.app, list(args), env=env, input=input)


def test_version() -> None:
    result = invoke("version")
    assert result.exit_code == 0
    assert "gpu-observability 0.1.0" in result.output


def test_help_lists_all_commands() -> None:
    result = invoke("--help")
    assert result.exit_code == 0
    for command in (
        "validate",
        "render",
        "up",
        "down",
        "status",
        "targets",
        "query",
        "demo",
        "version",
    ):
        assert command in result.output


def test_validate_json(config_file: Path) -> None:
    result = invoke("validate", "--config", str(config_file), "--json")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["valid"] is True
    assert payload["name"] == "demo-private-ai"
    assert payload["nodes"] == 3
    assert len(payload["dashboards"]) == 6
    assert payload["warnings"]


def test_validate_invalid_json(config_file: Path, tmp_path: Path) -> None:
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    data["spec"]["unexpected"] = True
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(data), encoding="utf-8")
    result = invoke("validate", "--config", str(bad), "--json")
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["valid"] is False
    assert payload["errors"]


def test_validate_invalid_human(config_file: Path, tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("apiVersion: pai/v1\nkind: ObservabilityStack\n", encoding="utf-8")
    result = invoke("validate", "--config", str(bad))
    assert result.exit_code == 1
    assert "invalid configuration" in result.output.lower() or "Error" in result.output


def test_render_json_and_files(config_file: Path, tmp_path: Path) -> None:
    output = tmp_path / "rendered"
    result = invoke("render", "--config", str(config_file), "--output", str(output), "--json")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert Path(payload["output"]) == output
    assert len(payload["dashboards"]) == 6
    assert payload["targets"]["dcgm_targets"] == 3
    assert (output / "compose.yaml").is_file()
    assert (output / "grafana/dashboards/gpu-hardware.json").is_file()


def test_targets_json(config_file: Path) -> None:
    result = invoke("targets", "--config", str(config_file), "--json")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["counts"] == {
        "dcgm_targets": 3,
        "node_targets": 3,
        "inference_targets": 3,
        "gateway_targets": 1,
    }
    assert payload["dcgm"][0]["labels"]["node_id"] == "gpu-01"


def test_up_dry_run_does_not_require_password(
    config_file: Path, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("GRAFANA_ADMIN_PASSWORD", raising=False)
    output = tmp_path / "stack"
    result = invoke(
        "up",
        "--config",
        str(config_file),
        "--dry-run",
        "--profile",
        "full",
        "--output",
        str(output),
    )
    assert result.exit_code == 0, result.output
    assert "Dry run" in result.output
    assert "docker compose" in result.output
    assert "--profile full" in result.output
    assert "up -d" in result.output
    assert (output / "compose.yaml").is_file()


def test_down_dry_run(config_file: Path, tmp_path: Path) -> None:
    output = tmp_path / "stack"
    result = invoke("down", "--config", str(config_file), "--dry-run", "--output", str(output))
    assert result.exit_code == 0, result.output
    assert "docker compose" in result.output
    assert "down" in result.output
    assert (output / "compose.yaml").is_file()


def test_up_refuses_without_password_and_without_docker(
    config_file: Path, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("GRAFANA_ADMIN_PASSWORD", raising=False)
    monkeypatch.setattr(cli, "docker_compose_available", lambda: (True, "ok"))
    result = invoke(
        "up",
        "--config",
        str(config_file),
        "--yes",
        "--output",
        str(tmp_path / "stack"),
    )
    assert result.exit_code == 1
    assert "GRAFANA_ADMIN_PASSWORD" in result.output

    monkeypatch.setattr(cli, "docker_compose_available", lambda: (False, "docker CLI not found"))
    monkeypatch.setenv("GRAFANA_ADMIN_PASSWORD", "test-password")
    result = invoke(
        "up",
        "--config",
        str(config_file),
        "--yes",
        "--output",
        str(tmp_path / "stack2"),
    )
    assert result.exit_code == 1
    assert "docker CLI not found" in result.output


def test_up_confirmation_can_abort(config_file: Path, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GRAFANA_ADMIN_PASSWORD", "test-password")
    monkeypatch.setattr(cli, "docker_compose_available", lambda: (True, "ok"))

    def fail_run(*_args, **_kwargs):
        raise AssertionError("compose must not run after abort")

    monkeypatch.setattr(cli, "_run_compose", fail_run)
    result = invoke(
        "up",
        "--config",
        str(config_file),
        "--output",
        str(tmp_path / "stack"),
        input="n\n",
    )
    assert result.exit_code == 1
    assert "Aborted" in result.output


def test_status_json_unavailable(config_file: Path, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        cli,
        "compose_ps",
        lambda _path: ComposePs("unavailable", "docker daemon unavailable"),
    )
    result = invoke(
        "status",
        "--config",
        str(config_file),
        "--json",
        "--output",
        str(tmp_path / "stack"),
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["state"] == "unknown"
    assert payload["docker"] == "unavailable"
    assert len(payload["services"]) == len(expected_services(cli._load(config_file)))


def test_status_running_core_when_compose_reports_it(
    config_file: Path, tmp_path: Path, monkeypatch
) -> None:
    configuration = cli._load(config_file)
    core = [
        name
        for name, service in build_compose(configuration)["services"].items()
        if not service.get("profiles")
    ]
    rows = [{"Service": name, "State": "running"} for name in core]
    monkeypatch.setattr(cli, "compose_ps", lambda _path: ComposePs("ok", "ok", rows))
    result = invoke(
        "status",
        "--config",
        str(config_file),
        "--json",
        "--output",
        str(tmp_path / "stack"),
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["state"] == "running"


def test_query_json_with_mocked_prometheus(config_file: Path, monkeypatch) -> None:
    class Response:
        status_code = 200
        text = ""

        def json(self) -> dict:
            return {
                "status": "success",
                "data": {
                    "resultType": "vector",
                    "result": [{"metric": {"__name__": "up"}, "value": [1, "1"]}],
                },
            }

    def fake_get(url: str, params: dict, timeout: float) -> Response:
        assert url.endswith("/api/v1/query")
        assert params["query"] == "up"
        assert timeout == 5.0
        return Response()

    monkeypatch.setattr(cli.httpx, "get", fake_get)
    result = invoke(
        "query",
        "--config",
        str(config_file),
        "--query",
        "up",
        "--url",
        "http://prometheus.example:9090",
        "--json",
        "--timeout",
        "5",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["result"][0]["value"][1] == "1"


def test_query_rejects_empty_query(config_file: Path) -> None:
    result = invoke("query", "--config", str(config_file), "--query", "   ", "--json")
    assert result.exit_code == 1
    assert "must not be empty" in result.output


def test_query_rejects_bad_url(config_file: Path) -> None:
    result = invoke(
        "query",
        "--config",
        str(config_file),
        "--query",
        "up",
        "--url",
        "ftp://example.com",
        "--json",
    )
    assert result.exit_code == 1
    assert "http or https" in result.output


def test_demo_command(config_file: Path, monkeypatch) -> None:
    called = {"value": False}

    def fake_demo() -> None:
        called["value"] = True

    monkeypatch.setattr(cli, "run_demo", fake_demo)
    result = invoke("demo")
    assert result.exit_code == 0
    assert called["value"] is True


def test_missing_config_is_an_error(tmp_path: Path) -> None:
    result = invoke("validate", "--config", str(tmp_path / "missing.yaml"), "--json")
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["valid"] is False
    assert "cannot read" in payload["errors"][0]["message"]
