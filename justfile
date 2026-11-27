# AC215 Milestone 4 — Team Testing and CI
# All checks are non-mutating for application source code.

set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

python := "python3"
paths := "src:src/agentic_model_monitor"

# Display available commands
help:
    @just --list

# Run all unit tests
unit:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/unit

# Run all integration tests
integration:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/integration

# Run all system tests
system:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/system

# Run all configured tests, including existing legacy tests
test:
    PYTHONPATH={{paths}} {{python}} -m pytest -q

# Full backend coverage report
coverage:
    PYTHONPATH={{paths}} {{python}} -m pytest -q \
        --cov=src/data_processor \
        --cov=src/agentic_model_monitor/agentic_monitoring \
        --cov=src/training \
        --cov=src/frontend \
        --cov-report=term-missing \
        --cov-report=xml:coverage.xml \
        --junitxml=pytest-results.xml

# Lint shared test infrastructure
lint:
    ruff check --config ruff.toml tests

# Check test formatting without changing files
format-check:
    ruff format --check --config ruff.toml tests

# Check syntax of all newly added test files
build-check:
    {{python}} -m compileall -q tests

# Run all team checks
ci: build-check lint format-check coverage
