# Milestone 4 — Automated testing

Run everything from the **repository root**, using Python 3.13, [uv](https://docs.astral.sh/uv/) and [`just`](https://github.com/casey/just).

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

The root `pyproject.toml` + `uv.lock` are the shared dependency source for both local Python checks and GitHub Actions. Service-specific lockfiles remain relevant to their respective deployment images. Avoid manual `pip install` commands for the shared suite.

## Test commands

| Command | Tests and checks |
|---|---|
| `uv run --locked just unit` | Unit tests in `tests/unit/` |
| `uv run --locked just integration` | Tests in `tests/integration/` |
| `uv run --locked just system` | FastAPI system tests in `src/frontend.M4/src/api/tests/` |
| `uv run --locked just test` | Shared unit, integration, data-processor tests; excludes API suite |
| `uv run --locked just coverage` | Shared tests + API system tests with backend/API coverage and 50% minimum |
| `uv run --locked just ci` | Compile, Ruff lint, and coverage gate |
| `uv run --locked just format-check` | Ruff format inspection (separate from CI) |

API and data-processor test files also live alongside their respective code. `pytest.ini` controls the default test discovery settings.

### Coverage: exactly what is measured

The `just coverage` / `just ci` commands measure the source under:

```text
src/frontend.M4/src/api/
src/data_processor/
src/agentic_model_monitor/agentic_monitoring/agent/
```

Reports are `coverage.xml` and `pytest-results.xml`, and the gate fails if aggregate coverage falls below **50%**. Some agent/training modules have 0% execution in the current offline suite. The aggregate passing threshold is not evidence that every cloud workflow is exercised. For an HTML diagnostic report:

```bash
PYTHONPATH=src:src/agentic_model_monitor:src/frontend.M4/src/api \
uv run --locked python -m pytest -q \
  tests/unit tests/integration src/data_processor/testing src/frontend.M4/src/api/tests \
  --cov=src/frontend.M4/src/api \
  --cov=src/data_processor \
  --cov=src/agentic_model_monitor/agentic_monitoring/agent \
  --cov-config=.coveragerc \
  --cov-report=html:htmlcov-all \
  --cov-report=term-missing \
  --cov-fail-under=50
```

### Frontend browser tests

```bash
cd src/frontend.M4/src/frontend
npm ci
npx playwright install chromium
npm test
```

The browser tests intercept API calls using a **fake API** and test UI state, errors, and user interactions. They do **not** run real cloud training or agent evaluation. The frontend uses nginx to proxy `/api/` to FastAPI in the Compose deployment.

### Local integration demo

With Docker, `secrets/turbo.env`, and host Google ADC already configured:

```bash
python3 scripts/ms4_product_doctor.py
bash scripts/ms4_demo_check.sh
```

The script brings up frontend + API, checks HTTP health/readiness and runs a read-only smoke test. `/ready` reports whether settings are populated, not whether IAM permissions are valid. Uploading a model can **replace a reference model**, so only use an explicitly approved test model and test storage if you decide to run a full live evaluation.

## Adding a test

Add a `test_*.py` file to the appropriate directory, mock paid/cloud dependencies, exercise both success and error paths, then run `uv run --locked just ci`. If your test needs another Python dependency, add it to the root `pyproject.toml`, run `uv lock`, commit **both** files, and rerun CI. Do not lower the coverage threshold or remove meaningful production modules merely to improve the number.

## CI and limitations

On every push/PR, GitHub Actions runs locked Python checks, Playwright tests and two Docker image builds. Results are uploaded as workflow artifacts. A passing Python check demonstrates offline API/backend coverage, not live GCS, W&B, OpenAI, Supabase or Cloud Run success. The integrated Compose file still requires local configuration and Google credentials, so zero-configuration startup remains unresolved.

## Credential-free simulated UI demo

For a containerized UI walkthrough that requires no secrets or Google credentials:

```bash
bash scripts/ms4_mock_demo.sh
```

This starts nginx and the project's **mock API** on <http://127.0.0.1:8081>. It demonstrates UI interactions and simulated results; it does **not** run the real FastAPI service, monitoring agent, Supabase, W&B, or Cloud Run. Use `bash scripts/ms4_demo_check.sh` (with configured private credentials) to check the real nginx-to-FastAPI connection. The mock demo is not evidence of successful real cloud integration.
