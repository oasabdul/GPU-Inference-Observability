SHELL := /bin/bash
PYTHON ?= python3
UV ?= uv
CONFIG ?= examples/three-node.yaml
OUTPUT ?= examples/generated

.PHONY: help install lock lint format format-check check test test-cov validate render demo compose-config build clean

help:
	@echo "Targets:"
	@echo "  install       Create .venv and install the package with dev extras"
	@echo "  lock          Refresh uv.lock"
	@echo "  lint          Run ruff check"
	@echo "  format        Run ruff format"
	@echo "  format-check  Check formatting without changing files"
	@echo "  check         Run lint, format-check, and unit tests"
	@echo "  test          Run unit tests (excludes integration/gpu)"
	@echo "  test-cov      Run unit tests with coverage"
	@echo "  validate      Validate $(CONFIG)"
	@echo "  render        Render $(CONFIG) to $(OUTPUT)"
	@echo "  demo          Run the GPU-free three-node demo"
	@echo "  compose-config Validate the generated Compose file with a throwaway password"
	@echo "  build         Build sdist and wheel"

install:
	$(UV) venv
	$(UV) pip install -e '.[dev]'

lock:
	$(UV) lock

lint:
	$(UV) run ruff check .

format:
	$(UV) run ruff format .

format-check:
	$(UV) run ruff format --check .

check: lint format-check test

test:
	$(UV) run pytest -m "not integration and not gpu" -q

test-cov:
	$(UV) run pytest -m "not integration and not gpu" --cov=gpu_inference_observability --cov-report=term-missing -q

validate:
	$(UV) run gpu-observability validate --config $(CONFIG)

render:
	$(UV) run gpu-observability render --config $(CONFIG) --output $(OUTPUT)

demo:
	$(UV) run gpu-observability demo

compose-config:
	@if ! command -v docker >/dev/null 2>&1; then \
		echo "docker CLI not found; skipping compose validation" >&2; \
		exit 0; \
	fi
	@GRAFANA_ADMIN_PASSWORD="$$(openssl rand -hex 16)" \
		docker compose -f $(OUTPUT)/compose.yaml config --quiet
	@echo "docker compose config passed"

build:
	$(UV) build

clean:
	rm -rf build dist .pytest_cache .ruff_cache .coverage htmlcov
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name '*.egg-info' -prune -exec rm -rf {} +