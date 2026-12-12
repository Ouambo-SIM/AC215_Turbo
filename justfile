# Turbo repeatable local/CI quality checks (Python 3.13)
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]
python := "python3"
paths := "src:src/agentic_model_monitor:src/app/api"

help:
    @just --list

unit:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/unit

integration:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/integration

# The FastAPI endpoint and integration test suite exercises HTTP-level system behavior.
system:
    PYTHONPATH={{paths}} {{python}} -m pytest -q src/app/api/tests

# Avoid running the cloud-dependent/manual training tests as part of offline CI.
test:
    PYTHONPATH={{paths}} {{python}} -m pytest -q tests/unit tests/integration src/data_processor/testing

# Coverage scope: API, data processor, and agent package (including unexecuted modules).
# Do not add tests, notebooks or vendor code to the denominator.
# pytest-cov --cov-fail-under=70 FAILS CI when real aggregate coverage is below 70.
coverage:
    PYTHONPATH={{paths}} {{python}} -m pytest -q \
        tests/unit tests/integration src/data_processor/testing src/app/api/tests \
        --cov=src/app/api \
        --cov=src/data_processor \
        --cov=src/agentic_model_monitor/agentic_monitoring/agent \
        --cov-config=.coveragerc \
        --cov-report=term-missing \
        --cov-report=xml:coverage.xml \
        --cov-fail-under=70 \
        --junitxml=pytest-results.xml

lint:
    ruff check --config ruff.toml tests src/app/api src/data_processor src/agentic_model_monitor/agentic_monitoring/agent scripts/manage_users.py scripts/generate_secrets.py scripts/load_test.py kubernetes/configure-env.py

format-check:
    ruff format --check --config ruff.toml tests src/app/api/tests

build-check:
    {{python}} -m compileall -q tests src/app/api src/data_processor/monitoring_data.py src/agentic_model_monitor/agentic_monitoring/agent/evaluation_evidence.py src/agentic_model_monitor/agentic_monitoring/main.py src/agentic_model_monitor/agentic_monitoring/job_runner.py scripts/manage_users.py scripts/generate_secrets.py scripts/load_test.py kubernetes/configure-env.py

ci: build-check lint coverage
