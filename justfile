# MS4 repeatable local/CI quality checks (Python 3.13)
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]
python := "python3"
paths := "src:src/agentic_model_monitor:src/frontend.M4/src/api"

help:
    @just --list

unit:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/unit

integration:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/integration

# The FastAPI endpoint and integration test suite exercises HTTP-level system behavior.
system:
    PYTHONPATH={{paths}} {{python}} -m pytest -q src/frontend.M4/src/api/tests

# Avoid running the cloud-dependent/manual training tests as part of offline CI.
test:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/unit tests/integration src/data_processor/testing

# Coverage scope: API, data processor, and agent package (including unexecuted modules).
# Do not add tests, notebooks or vendor code to the denominator.
# pytest-cov --cov-fail-under=50 FAILS CI when real aggregate coverage is below 50.
coverage:
    PYTHONPATH={{paths}} {{python}} -m pytest -q \
        tests/unit tests/integration src/data_processor/testing src/frontend.M4/src/api/tests \
        --cov=src/frontend.M4/src/api \
        --cov=src/data_processor \
        --cov=src/agentic_model_monitor/agentic_monitoring/agent \
        --cov-config=.coveragerc \
        --cov-report=term-missing \
        --cov-report=xml:coverage.xml \
        --cov-fail-under=50 \
        --junitxml=pytest-results.xml

lint:
    ruff check --config ruff.toml tests src/frontend.M4/src/api src/data_processor src/agentic_model_monitor/agentic_monitoring/agent

format-check:
    ruff format --check --config ruff.toml tests src/frontend.M4/src/api/tests

build-check:
    {{python}} -m compileall -q tests src/frontend.M4/src/api src/data_processor/monitoring_data.py src/agentic_model_monitor/agentic_monitoring/agent/evaluation_evidence.py

ci: build-check lint coverage
