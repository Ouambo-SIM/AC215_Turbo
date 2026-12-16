# Automated testing

All commands below run from the repository root unless otherwise noted. Python tests use Python 3.13 and the committed root `uv.lock`.

## Full local suite

```bash
bash scripts/verify_local.sh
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
| `uv run --locked just system` | `src/app/api/tests/` |
| `uv run --locked just coverage` | Python tests plus aggregate backend coverage |
| `uv run --locked just lint` | Ruff code-quality checks |
| `uv run --locked just format-check` | Ruff formatting inspection (not currently part of `just ci`) |

`just ci` combines compile checks, lint and the full coverage run, including tests under `src/data_processor/testing/` and `src/app/api/tests/`. The 70% threshold applies to measured files under:

```text
src/app/api/
src/data_processor/
src/agentic_model_monitor/agentic_monitoring/agent/
```

JUnit and coverage XML reports are saved as `pytest-results.xml` and `coverage.xml`; the files are generated locally and are not committed. A passing aggregate score does not mean every agent module or cloud workflow is exercised.

To inspect uncovered lines with HTML reporting:

```bash
PYTHONPATH=src:src/agentic_model_monitor:src/app/api \
uv run --locked python -m pytest -q \
  tests/unit tests/integration src/data_processor/testing src/app/api/tests \
  --cov=src/app/api \
  --cov=src/data_processor \
  --cov=src/agentic_model_monitor/agentic_monitoring/agent \
  --cov-config=.coveragerc --cov-report=html:htmlcov-all \
  --cov-report=term-missing --cov-fail-under=70
```

## EverFit.ai multi-user and security tests

| File | Scope |
|---|---|
| `tests/unit/test_everfit_security.py` | Argon2id hashing, signed/expiring sessions, key encryption, key classification |
| `tests/unit/test_everfit_auth.py` | Sign-in, lockout, IP throttling, allowlist, CSRF header, every endpoint requires a session |
| `tests/unit/test_everfit_connections.py` | Supabase URL / SSRF validation, keys, tables, schema checks, connect/switch/disconnect |
| `tests/integration/test_everfit_multiuser.py` | Isolation between users, concurrent uploads and evaluations, global run limit, shared job state, dead-worker detection |
| `tests/unit/test_everfit_store_and_tools.py` | Application store, versioned model storage, run context, setup scripts |
| `tests/unit/test_everfit_agent_context.py` | The agent uses only the job's workspace connection, table and model |
| `tests/integration/test_everfit_phase5.py` | Cloud Run agent runs (request shape, launch failures), runs that outlive the API replica, dead-execution detection, global limit, simulated runner, workspace-scoped agent memory |
| `tests/unit/test_everfit_deploy_tools.py` | `kubernetes/configure-env.py` (least-privilege split, Secret Manager sync via stdin) and load-test statistics |
| `infrastructure/tests/test_stack.py` | Pulumi program with mocks: node autoscaling, protected registry, APIs, cost guardrails (`cd infrastructure && uv run --with pytest pytest -q tests`) |
| `tests/integration/test_everfit_postgres.py` | The SQL migration and the store on real PostgreSQL (skipped unless `EVERFIT_TEST_DATABASE_URL` is set) |

They use a temporary SQLite database, a fake Supabase and local model storage. Never set
`EVERFIT_TEST_DATABASE_URL` to the real Supabase project: point it at a disposable
Postgres (CI starts one as a service container).

## Load tests

- Local (no cloud, no LLM): `EVERFIT_LOAD_DATABASE_URL=<disposable postgres> bash scripts/load_test_local.sh 3 30 60 4`
  runs 3 API replicas on one database with the simulated agent runner.
- Cluster: `bash kubernetes/validate.sh --load 40 300 --pod-restart --wait-scale-down`
  (see [docs/EVERFIT_DEPLOYMENT.md](../docs/EVERFIT_DEPLOYMENT.md)).

## Browser tests

```bash
cd src/app/frontend
npm ci
npx playwright install chromium
npm test
```

The browser tests use a stubbed API to exercise sign-in, the database connection window, loading states, user flows and errors. They do not verify real model training.

## Container integration

With Docker Desktop running, `secrets/turbo.env` configured, and Google ADC credentials present:

```bash
bash scripts/demo_check.sh
```

This starts the real frontend/API and checks read-only HTTP health through nginx. Remote model processing and service permissions are beyond that check. CI runs Python tests, Playwright and Docker image builds on each push or pull request.

## Milestone 5 verified local test results (December 15, 2026)

| Verification | Observed result |
|---|---|
| Backend tests | **501 passed, 5 skipped** |
| Aggregate backend coverage | **75.96%** |
| Minimum required coverage | **70%** (`--cov-fail-under=70`) |
| Ruff lint and Python compilation | Passed |
| XML coverage and JUnit reports | Generated |
| Frontend Playwright tests | **25 passed** in previous local verification |
| Integrated Docker images and container health | Passed |
| nginx-to-FastAPI health endpoint | Passed |

Ruff covers the FastAPI implementation, data processor, monitoring agent and test code. GitHub Actions runs backend Python checks, browser tests, and Docker builds on pushes and pull requests. **The current workflow automatically deploys passing main-branch commits to the configured GKE cluster.**

### Modules with missing or partial test coverage

The aggregate passing threshold should not be interpreted as full component or cloud-workflow coverage. In the latest offline coverage report:

| Module | Approximate coverage | Gap |
|---|---:|---|
| `agent/monitoring_agent.py` | 0% | Cloud-backed orchestration not exercised offline |
| `agent/tools/trainer.py` | 0% | Training tool not exercised offline |
| `agent/tools/model_registry.py` | 0% | Registry operations not exercised offline |
| `agent/tools/inference.py` | 29% | Prediction paths largely untested |
| `agent/tools/read_training_result.py` | 38% | Training-result retrieval needs broader coverage |
| `agent/training/utilities/llm_utility_tools/retrieve_experiment.py` | 39% | Live experiment retrieval; W&B retry helper tested separately |
| `data_processor/pipeline_cli.py` | 0% | CLI execution not exercised in offline suite |
| `data_processor/tracking.py` | 0% | Tracking implementation not exercised offline |

Paths for agent modules above are relative to `src/agentic_model_monitor/agentic_monitoring/`.

### Remaining verification boundaries

- Browser tests use a stubbed API and do not launch live training.
- Python integration/API tests use mocks for cloud-dependent behavior. They do not validate live cloud credentials, complete agent orchestration or model-promotion safeguards.
- Docker smoke tests check local service health and connectivity; they do not demonstrate public Kubernetes deployment, scaling or automatic cluster updates.
- Live cloud experiments and model approval require separate supervised end-to-end checks and verified performance thresholds.
