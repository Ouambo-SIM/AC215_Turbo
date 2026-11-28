# Milestone 4 — Automated Testing Guide

This directory contains the shared automated testing framework for
the Agentic Model Maintenance project.

The goal is simple: every teammate can add tests for their component,
run the same commands locally, and have GitHub automatically check
those tests whenever code is pushed or a pull request is opened.

You do not need to modify the Justfile every time you add a test.

## 1. Quick Start

Start from the repository root.

### Step 1: Create a Python environment (first time only)

    uv venv --python 3.13 .venv

Activate it on macOS/Linux:

    source .venv/bin/activate

### Step 2: Install testing dependencies

    uv pip install pytest pytest-cov ruff \
        pandas numpy pydantic PyYAML \
        scikit-learn pyarrow supabase \
        python-dotenv fastapi httpx python-multipart

These are the initial shared CI testing dependencies.
Additional packages may be needed as component owners add tests.
Use the dependency versions declared by the relevant component
when resolving incompatibilities.

Install the Just command runner:

macOS (Homebrew):

    brew install just

### Step 3: Verify everything is installed

    python -m pytest --version
    just --version

### Step 4: Run tests

    just test

No Supabase credentials or cloud account are required for the
existing offline tests. External services are mocked.

## 2. Testing Directory Structure

    tests/
    ├── README.md
    ├── conftest.py
    ├── unit/
    │   └── test_monitoring_data_unit.py
    ├── integration/
    │   └── test_data_handoff.py
    └── system/
        └── (future system tests)

Additional existing tests are located in component folders,
including:

    src/data_processor/testing/
    src/sales_ingestion/

The pytest.ini file tells pytest which directories to collect.

## 3. Understanding Test Types

### Unit Tests

Location:

    tests/unit/

Unit tests check individual functions without using real databases,
cloud services, or external APIs.

Example: does the Data Processor reject invalid timestamps?

Unit tests are generally fast and easy to debug.

Run:

    just unit

### Integration Tests

Location:

    tests/integration/

Integration tests check whether components work together.

Our current integration tests verify that:

- Yoseph's raw_data.py uses our shared Data Processor loader.
- A simulated Supabase response becomes a monitoring DataFrame.
- The resulting DataFrame contains usable historical lag columns.

The current tests mock Supabase, so they do not need credentials.

Run:

    just integration

### System Tests

Location:

    tests/system/

System tests evaluate application-level behavior.

Examples for future contributions:

- API health requests
- Upload validation
- A user submitting a model evaluation request
- Error handling across multiple application components

The uploaded repository currently has no tests in this directory.

A system/API test should verify actual application behavior,
not only call an unrelated function.

Run:

    just system

If the directory has no tests, pytest can exit with code 5,
meaning no tests were collected. This is not a failed application
assertion; it means system test coverage has not been added.

## 4. How to Add Your Own Tests

You do not need a new testing framework.

### Step 1: Pick the correct folder

Unit:

    tests/unit/

Integration:

    tests/integration/

System:

    tests/system/

### Step 2: Create a test file

Name it using the convention:

    test_<component_or_behavior>.py

Examples:

    test_drift_detection.py
    test_training_config.py
    test_api_upload.py

These are examples; teammates can choose descriptive names.

### Step 3: Write a pytest test

Example:

    import pytest

    @pytest.mark.unit
    def test_example():
        result = 2 + 2
        assert result == 4

Replace this illustrative example with a test that exercises
real project behavior.

Pytest discovers functions beginning with test_ automatically.

### Step 4: Run the test

Run one file:

    python -m pytest tests/unit/test_example.py -v

Or all configured tests:

    just test

Replace test_example.py with the file you created.

### Step 5: Check coverage

    just coverage

Commit your test file only when its checks pass.

If your new test needs an additional dependency, declare it in
the project's test environment so GitHub Actions can install it.

## 5. Justfile Command Reference

The root Justfile provides these commands:

    just --list

Displays the available commands.

    just unit

Runs the unit tests inside tests/unit/.

    just integration

Runs tests inside tests/integration/.

    just system

Runs tests inside tests/system/.

    just test

Runs every test collected by pytest.ini, including older tests
in supported component directories.

    just coverage

Runs the collected tests and generates backend coverage reports.

    just lint

Runs Ruff lint checks against the shared tests directory.

    just format-check

Checks test formatting without rewriting source files.

    just build-check

Checks syntax of Python files inside tests/ using compileall.

    just ci

Runs build-check, lint, format-check, and coverage together.

These commands do not intentionally reformat or modify application
source code. Python may generate cache files, and coverage generates
report files.

## 6. What Is Code Coverage?

Code coverage measures how much selected application code is executed
when automated tests run.

For example, a test that calls a function may cover the normal case,
but not its error-handling branches.

More meaningful tests can increase coverage by exercising:

- Valid inputs
- Invalid inputs
- Missing data
- Boundary conditions
- Error handling
- Interactions between components

Run:

    just coverage

The terminal shows which source lines are missing coverage.

Reports created by the current Justfile:

    coverage.xml
    pytest-results.xml

These files are used for CI reporting and are Git-ignored.

The Milestone 4 requirement is at least 50% coverage across
the applicable backend/API scope.

Coverage of one component is not equivalent to overall coverage.

## 7. Current Verified Data Processor Tests

The Data Processor monitoring module was locally verified with:

- 5 new unit tests
- 2 new integration tests
- 9 existing monitoring handoff tests
- 16 passing tests in total
- 79% coverage of monitoring_data.py

These results apply to the tested code revision and selected module.
They do not establish whole-backend coverage.

To reproduce the Data Processor-specific result:

    PYTHONPATH="$PWD/src:$PWD/src/agentic_model_monitor" \
    python -m pytest \
        tests/unit \
        tests/integration \
        src/data_processor/testing/test_monitoring_data_handoff.py \
        --cov=data_processor.monitoring_data \
        --cov-report=term-missing

The full team coverage report is generated separately with:

    just coverage

## 8. Understanding the Configuration Files

### pytest.ini

Defines where tests are discovered, naming conventions,
and recognized pytest markers.

The configured collection includes:

- tests/
- src/data_processor/testing/
- src/sales_ingestion/

A teammate adding tests under tests/ does not need to modify it.

If new tests stay in other directories, pytest.ini may need
updating to include those directories.

### tests/conftest.py

Provides shared Python import setup for the test suite.

It adds:

    src/
    src/agentic_model_monitor/

to Python's import path for the tests.

This allows imports from the Data Processor and monitoring agent
without using absolute paths from a particular developer's Mac.

### .coveragerc

Configures how Python coverage is calculated, including
branch coverage, source selection and file exclusions.

### ruff.toml

Defines the Python linting rules used by Ruff.

### justfile

Defines the standard commands developers run locally.

### .github/workflows/ci.yml

Defines what GitHub automatically does after a push or pull request.

## 9. GitHub Actions

The Milestone 4 CI workflow runs when someone:

- Pushes commits
- Opens or updates a pull request
- Starts the workflow manually from GitHub

The workflow currently contains:

1. Shared backend tests and coverage
2. Static frontend Docker build

The backend job installs Python dependencies and Just, then runs:

    just ci

It uploads test and coverage reports when those files exist.

The 50% minimum coverage enforcement was temporarily removed
while the team adds tests. Coverage reporting remains enabled.

Before final Milestone 4 submission, the team must verify that
the appropriate backend/API coverage is at least 50%.

The full GitHub Actions backend job must also be verified
successful on an actual workflow run.

## 10. Rules for Team Contributions

- Put tests in the appropriate test category.
- Name files test_*.py.
- Name test functions test_*.
- Use descriptive test names.
- Avoid real cloud calls in ordinary CI tests.
- Mock external services where appropriate.
- Do not commit passwords, API keys, or .env files.
- Add test dependencies to the shared CI environment.
- Run just test and just ci before opening a pull request.
- Do not change another teammate's application logic to make
  your test pass without coordinating with them.

## 11. Current Limitations

- The tests/system/ directory does not yet contain system tests.
- Other backend components require additional unit and integration tests.
- The current lint check targets tests/, not all application source.
- The static frontend Docker build does not validate the complete
  monitoring-agent or API container.
- The full backend coverage threshold has not been established as met.
- Live end-to-end cloud testing remains separate from the offline CI.

These are remaining project tasks, not reasons to remove the
existing testing infrastructure.

## 12. Troubleshooting

### ModuleNotFoundError

A Python dependency may be missing.

Check the traceback to identify the module.
Install the corresponding package in the active environment and
ensure it is included in the CI dependencies.

Examples:

    import yaml     -> PyYAML
    import sklearn  -> scikit-learn
    import dotenv   -> python-dotenv

### Import path errors

Run commands from the repository root.

For direct pytest commands:

    export PYTHONPATH="$PWD/src:$PWD/src/agentic_model_monitor"

### Ruff formatting check fails

Ruff is reporting formatting differences.

Component owners can format their test files with:

    ruff format path/to/test_file.py

The just format-check command itself does not modify files.

### Coverage below 50%

The team needs additional meaningful backend tests.

Do not remove backend modules from coverage simply to increase
the reported percentage.

### GitHub fails but local tests pass

Open the failed GitHub Actions job and read the first failed step.

Common causes include missing dependencies, OS differences,
import paths, and a test that expects files or credentials that
are available only on one developer's machine.
