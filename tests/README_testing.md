# Milestone 4 — Testing Guide

This guide explains how the project is tested, how to run the tests, how to add your own, and how GitHub runs them automatically.

Every teammate runs the same commands locally that GitHub runs after a push, so a test that passes on your machine should pass in CI.

## 1. Quick start

From the repository root (Python 3.13):

```bash
uv venv --python 3.13 .venv
source .venv/bin/activate

uv pip install pytest pytest-cov ruff \
    pandas numpy pydantic PyYAML scikit-learn \
    pyarrow supabase python-dotenv fastapi httpx python-multipart

brew install just          # macOS; other systems: https://github.com/casey/just
```

Check the install and run everything:

```bash
python -m pytest --version
just --version
just test
```

No Supabase credentials or cloud account are needed. External services (Supabase, OpenAI, GCS, the agent) are mocked or faked in the tests.

## 2. Test types

| Type | Folder | Marker | What it checks | Speed |
|---|---|---|---|---|
| **Unit** | `tests/unit/` | `@pytest.mark.unit` | One function or class in isolation | Fast |
| **Integration** | `tests/integration/` | `@pytest.mark.integration` | Several components working together (external services mocked) | Fast |
| **System** | `tests/system/` | `@pytest.mark.system` | Application-level behavior: HTTP requests to the API, the dashboard in a real browser | Slower |
| **Live** | any | `@pytest.mark.live` | Needs real credentials or network; **not** run in CI | — |

### Unit tests

Check small pieces of logic with no database, cloud or network.
Example: does the data processor reject invalid timestamps?

```bash
just unit
```

### Integration tests

Check that components work together. Example: a simulated Supabase response becomes a monitoring DataFrame with usable lag columns. Supabase is mocked, so no credentials are needed.

```bash
just integration
```

### System tests

Check the application the way a user or client would:

- **API tests:** health check, model upload validation (accepted and rejected file types), starting evaluations/experiments, polling jobs, recording decisions, and the agent hand-off (including error paths such as agent timeout or invalid output).
- **Frontend tests:** the dashboard's logic and a browser flow (Playwright) against a **fake API**, so the dashboard is tested without the real agent or cloud.

```bash
just system
```

If `tests/system/` has no tests, pytest exits with code 5 ("no tests collected"). That is not a failed assertion; it means system tests have not been added yet.

## 3. Directory structure

```text
tests/
├── README.md              # this guide
├── conftest.py            # shared import setup
├── unit/
├── integration/
└── system/
    ├── api/               # FastAPI bridge tests
    └── frontend/          # dashboard unit + browser tests
```

Some older component tests live next to their code and are still collected through `pytest.ini`:

```text
src/data_processor/testing/
src/sales_ingestion/
```

> If your system tests are in another folder, make sure that folder is listed under `testpaths` in `pytest.ini`.

## 4. Adding a test

1. **Pick the folder:** `tests/unit/`, `tests/integration/` or `tests/system/`.
2. **Create a file** named `test_<behavior>.py`, for example `test_drift_detection.py`.
3. **Write the test:**

   ```python
   """Tests for <module>."""

   import pytest


   @pytest.fixture
   def sample_records():
       """Small, valid input shared by several tests."""
       return [{"date": "2026-01-01", "sales": 10}]


   @pytest.mark.unit
   def test_something(sample_records):
       """It should <expected behavior>."""
       assert len(sample_records) == 1
   ```

4. **Run it:** `python -m pytest tests/unit/test_drift_detection.py -v`
5. **Check coverage:** `just coverage`
6. **Run the full CI checks before pushing:** `just ci`

Pytest discovers any function starting with `test_`. You do not need to edit the `justfile`. If your test needs a new package, add it to the dependency list in `.github/workflows/ci.yml` so GitHub can install it.

Guidelines:

- A test should exercise real project behavior and assert something specific, not just call a function.
- Cover valid input, invalid input, missing data, boundary values and error handling.
- Do not call real external services from a unit, integration or system test. Mock them, or use a fake.
- Never put keys or credentials in a test file.

## 5. Command reference

| Command | What it does |
|---|---|
| `just --list` | Show all commands |
| `just unit` | Run `tests/unit/` |
| `just integration` | Run `tests/integration/` |
| `just system` | Run `tests/system/` |
| `just test` | Run everything `pytest.ini` collects, including older component tests |
| `just coverage` | Run the tests and write `coverage.xml` and `pytest-results.xml` |
| `just lint` | Ruff lint check of `tests/` |
| `just format-check` | Check formatting without changing files |
| `just build-check` | Check syntax of every file in `tests/` |
| `just ci` | `build-check` + `lint` + `coverage` (what GitHub runs) |

These commands do not modify application source code. Python and coverage may create cache and report files, which are Git-ignored.

## 6. Code coverage

Coverage measures how much of the application code runs while the tests run. A test that calls a function may cover the normal case but not its error handling, so coverage shows what is still untested.

```bash
just coverage
```

The terminal lists the lines that were not executed. Branch coverage is on. The measured code is configured in `.coveragerc`:

```text
src/data_processor
src/agentic_model_monitor/agentic_monitoring
src/training
src/frontend.M4/src/api
```

Test files themselves are excluded from the measurement.

**Requirement:** at least **50 %** backend coverage. The latest result is in the workflow run's `ms4-backend-coverage-and-tests` artifact (`coverage.xml`).

**Measured coverage:** Not yet measured in this snapshot. Add the actual number from a successful CI run. The 50% gate is enforced automatically.

## 7. Configuration files

| File | Purpose |
|---|---|
| `pytest.ini` | Where pytest looks for tests, file naming, and the registered markers (`unit`, `integration`, `system`, `live`) |
| `tests/conftest.py` | Adds `src/` and `src/agentic_model_monitor/` to the import path so tests can import project code on any machine |
| `.coveragerc` | What coverage measures and what it ignores |
| `ruff.toml` | Lint rules (line length 120) |
| `justfile` | The standard developer commands |
| `.github/workflows/ci.yml` | What GitHub runs after a push or pull request |

## 8. GitHub Actions (CI)

The workflow **Milestone 4 CI** runs on every push, pull request and manual trigger. It has two jobs:

1. **Shared backend tests and coverage:** sets up Python 3.13 and `just`, installs the test dependencies, runs `just ci`, and uploads `coverage.xml` and `pytest-results.xml` as the `backend-test-reports` artifact.
2. **Playwright Chromium tests:** runs JavaScript unit and real-browser E2E tests against the fake API.
3. **Docker builds:** builds the actual MS4 API and frontend images.

Where to see results: GitHub repository → **Actions** tab → open the latest run → expand the failed step.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | Activate the virtual environment and reinstall the dependencies from section 1. |
| `just: command not found` | Install `just` (section 1). |
| pytest exits with code 5 | No tests were collected in that folder; check the path and that the file name starts with `test_`. |
| Ruff or format failure | Run `ruff check --config ruff.toml tests` and `ruff format --config ruff.toml tests`, then re-run `just ci`. |
| Browser tests fail to start | Install the browser once: `python -m playwright install chromium`. |
| Passes locally, fails in CI | Compare Python version (3.13) and dependencies with `.github/workflows/ci.yml`. |

## 10. Contribution rules

- Put each test in the correct category folder.
- Commit a test only when `just ci` passes locally.
- Keep tests independent: no shared state, no required order.
- Do not commit generated files (`coverage.xml`, `__pycache__`, `.pytest_cache`).
