# Automated testing

All commands below run from the repository root unless otherwise noted. Python tests use Python 3.13 and the committed root `uv.lock`.

## Full local suite

```bash
bash scripts/ms4_verify_local.sh
```

The script installs locked dependencies, runs compilation, Ruff, Python tests with coverage, and the Chromium Playwright tests. It does not call external cloud services.

## Python tests

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

| Command | Scope |
|---|---|
| `uv run --locked just unit` | `tests/unit/` |
| `uv run --locked just integration` | `tests/integration/` |
| `uv run --locked just system` | `src/frontend.M4/src/api/tests/` |
| `uv run --locked just coverage` | Python tests plus aggregate backend coverage |
| `uv run --locked just lint` | Ruff code-quality checks |
| `uv run --locked just format-check` | Ruff formatting inspection (not currently part of `just ci`) |

`just ci` combines compile checks, lint and the full coverage run, including tests under `src/data_processor/testing/` and `src/frontend.M4/src/api/tests/`. The 50% threshold applies to measured files under:

```text
src/frontend.M4/src/api/
src/data_processor/
src/agentic_model_monitor/agentic_monitoring/agent/
```

JUnit and coverage XML reports are saved as `pytest-results.xml` and `coverage.xml`; the files are generated locally and are not committed. A passing aggregate score does not mean every agent module or cloud workflow is exercised.

To inspect uncovered lines with HTML reporting:

```bash
PYTHONPATH=src:src/agentic_model_monitor:src/frontend.M4/src/api \
uv run --locked python -m pytest -q \
  tests/unit tests/integration src/data_processor/testing src/frontend.M4/src/api/tests \
  --cov=src/frontend.M4/src/api \
  --cov=src/data_processor \
  --cov=src/agentic_model_monitor/agentic_monitoring/agent \
  --cov-config=.coveragerc --cov-report=html:htmlcov-all \
  --cov-report=term-missing --cov-fail-under=50
```

## Browser tests

```bash
cd src/frontend.M4/src/frontend
npm ci
npx playwright install chromium
npm test
```

The browser tests use a stubbed API to exercise loading states, user flows and errors. They do not verify real model training.

## Container integration

With Docker Desktop running, `secrets/turbo.env` configured, and Google ADC credentials present:

```bash
bash scripts/ms4_demo_check.sh
```

This starts the real frontend/API and checks read-only HTTP health through nginx. Remote model processing and service permissions are beyond that check. CI runs Python tests, Playwright and Docker image builds on each push or pull request.

## Final Milestone 4 Verification Results

The backend CI verification suite was successfully executed
locally using Python 3.13.7.

| Verification | Result |
|---|---|
| Automated backend tests | 130 passed |
| Aggregate backend code coverage | 52.02% |
| Minimum required coverage | 50% |
| Ruff linting | All checks passed |
| Python compilation | Passed |
| Coverage XML report | Generated |
| JUnit XML report | Generated |
| Integrated Docker image builds | Passed |
| Frontend container health | Passed |
| API container health | Passed |
| nginx-to-FastAPI connectivity | Passed |
| Configuration readiness | Passed |

### Code Quality and Continuous Integration

Ruff linting covers the application source code and automated
tests, including:

- FastAPI backend
- Data processor
- Monitoring agent
- Unit and integration tests
- API tests

The GitHub Actions workflow executes these checks through the
existing `just ci` recipe and enforces a minimum aggregate
backend code coverage of 50%.

The httpx2 development dependency addresses the Starlette
TestClient deprecation warning.

### Testing Limitations

The automated offline test suite does not fully exercise
cloud-dependent agent operations. The Docker smoke test
verifies container health, API connectivity, and configuration
readiness, but does not independently verify remote cloud
permissions or execute paid training and LLM operations.
