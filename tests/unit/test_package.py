from __future__ import annotations

import json
import tomllib
from pathlib import Path

import gpu_inference_observability

ROOT = Path(__file__).parents[2]


def test_version_matches_version_file() -> None:
    assert gpu_inference_observability.__version__ == "0.1.0"
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == "0.1.0"


def test_pyproject_version_and_console_script() -> None:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        pyproject = tomllib.load(handle)
    project = pyproject["project"]
    assert project["version"] == gpu_inference_observability.__version__
    assert project["requires-python"] == ">=3.11"
    assert project["scripts"]["gpu-observability"] == "gpu_inference_observability.cli:main"
    for dependency in ("typer", "pydantic", "PyYAML", "httpx", "jinja2", "rich"):
        assert any(dependency.lower() in item.lower() for item in project["dependencies"])


def test_dashboard_schema_is_valid_json() -> None:
    schema = json.loads((ROOT / "schemas/dashboard.schema.json").read_text(encoding="utf-8"))
    assert schema["$schema"].endswith("2020-12/schema")
    assert "panels" in schema["required"]


def test_license_is_apache_2() -> None:
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text
    assert "Version 2.0, January 2004" in license_text


def test_required_repository_files_exist() -> None:
    required = [
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "Makefile",
        ".env.example",
        ".gitignore",
        "docs/installation.md",
        "docs/configuration.md",
        "docs/architecture.md",
        "docs/usage.md",
        "docs/metrics.md",
        "docs/dashboards.md",
        "docs/alerts.md",
        "docs/multi-node.md",
        "docs/troubleshooting.md",
        "docs/development.md",
        "docs/testing.md",
        "docs/security.md",
        ".github/workflows/ci.yml",
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    assert not missing, f"missing required files: {missing}"
