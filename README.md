# EverFit.ai (Turbo) — Agentic Model Maintenance

EverFit.ai (formerly Turbo) is a containerized, multi-user interface for investigating retail forecasting-model drift. It connects a dashboard to a FastAPI service and monitoring agent, with Supabase data access, experiment tracking, model artifacts, and a human approval step for model replacement.

Each invited presenter signs in with an email and password and works in a private workspace: their own Supabase database connection (default table `Drift_Dataset`), reference model versions, evaluation and experiment jobs, results and approvals. Shared state lives in the `everfit_app` schema of the existing Supabase Postgres database. **One-time setup: [docs/EVERFIT_SETUP.md](docs/EVERFIT_SETUP.md).** **Cluster deployment, autoscaling, load testing and shutdown: [docs/EVERFIT_DEPLOYMENT.md](docs/EVERFIT_DEPLOYMENT.md).**

## Architecture

```mermaid
flowchart LR
    DB[(Supabase sales records)] --> DP[Data processor]
    DP --> AG[Monitoring agent]
    AG --> EX[Evaluation and experiments]
    EX --> ST[(GCS / local artifacts)]
    ST --> API[FastAPI]
    API <--> UI[nginx dashboard]
    UI --> DEC[Human decision]
```

| Component | Location | Responsibility |
|---|---|---|
| Data ingestion | `src/sales_ingestion/` | Sales ingestion and scenario data |
| Data processor | `src/data_processor/` | Validation, feature preparation and monitoring inputs |
| Monitoring agent | `src/agentic_model_monitor/` | Drift investigation, experiment orchestration and recommendations |
| Training | `src/training/` | Standalone Cloud Run training workflow and W&B logging |
| Application | `src/app/api/` and `src/app/frontend/` | FastAPI backend, dashboard, nginx reverse proxy |

The monitoring and standalone-training integrations have distinct data contracts; the entire pipeline is not a single automated transaction. See [application design](design.md) for the data flow, sequence diagram, UI screens and API contract.

## Run the application

**Requirements:** Docker Desktop with Compose, Google Cloud Application Default Credentials and a private environment file for connected services. Initial credential setup is required; subsequent startup is a single command.

```bash
cp secrets/turbo.env.example secrets/turbo.env
# Populate secrets/turbo.env with authorized credentials and resource identifiers.
gcloud auth application-default login
```

Then follow [docs/EVERFIT_SETUP.md](docs/EVERFIT_SETUP.md) once: add `EVERFIT_DATABASE_URL`, run `db/everfit_app_schema.sql` in the Supabase SQL Editor, generate the session/encryption secrets and set the presenters' passwords.

From the **repository root**, start the actual nginx frontend and FastAPI application:

```bash
docker compose -f src/app/docker-compose.integration.yml up -d --build --wait
```

Open <http://127.0.0.1:8080>, sign in, connect your database, then choose the demo model or upload a trusted model. API health is exposed through nginx at <http://127.0.0.1:8080/api/health>.

To inspect and stop services:

```bash
docker compose -f src/app/docker-compose.integration.yml ps
docker compose -f src/app/docker-compose.integration.yml logs --tail=80 turbo-api
docker compose -f src/app/docker-compose.integration.yml down
```

`secrets/turbo.env` is private and git-ignored. The public [environment template](secrets/turbo.env.example) documents supported options without containing real project identifiers. Only upload trusted model artifacts (`.pkl` / `.joblib`); deserializing untrusted Python models is unsafe. The local app is not configured for untrusted public access.

## Development and testing

**Prerequisites:** Python 3.13, [uv](https://docs.astral.sh/uv/), [just](https://github.com/casey/just), Node.js/npm and Chromium for Playwright.

Run **all automated local checks** (Python tests, coverage, lint and Playwright) from the repository root:

```bash
bash scripts/verify_local.sh
```

For the backend checks only:

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

The root `pyproject.toml` and `uv.lock` define the shared development/test environment. CI enforces **at least 70% aggregate coverage** over the configured API, data processor and agent source directories; this does not mean every cloud operation has been exercised. Browser E2E tests use a stubbed API.

For a **read-only check of the integrated application** (starts the real Compose services, then checks health and connectivity):

```bash
bash scripts/demo_check.sh
```

For a **simulated frontend development environment** without cloud credentials:

```bash
bash scripts/mock_demo.sh
```

This serves a mock API on <http://127.0.0.1:8081> and does not execute live model processing. Detailed testing commands and coverage scope are in [tests/README.md](tests/README.md).

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on pushes and pull requests. It checks Python lint/tests/coverage (with a disposable PostgreSQL service), the Pulumi program with offline mocks, Playwright browser tests, and both Docker image builds. The workflow uploads test and coverage artifacts. **It does not currently deploy to Kubernetes after a merge**; see [Kubernetes deployment instructions](kubernetes/README.md).

## API overview

nginx forwards `/api/*` to the FastAPI container. Major routes include:

| Method | Path through nginx | Function |
|---|---|---|
| `GET` | `/api/health` | API health (no sign-in) |
| `GET` | `/api/ready` | Local configuration checks (no sign-in) |
| `POST` | `/api/auth/login`, `/api/auth/logout` | Sign in / out (session cookie) |
| `GET` | `/api/auth/me` | User and workspace status |
| `GET` `POST` `DELETE` | `/api/connection` | Workspace database connection (validated; key never returned) |
| `POST` | `/api/models/demo` | Copy the pre-approved demo reference model into the workspace |
| `POST` | `/api/models/upload` | Upload a trusted model (trusted presenters only) |
| `GET` | `/api/models` | Workspace model versions |
| `POST` | `/api/evaluations` | Start an evaluation |
| `POST` | `/api/experiments` | Start an experiment |
| `GET` | `/api/jobs/{job_id}` | Poll background work |
| `POST` | `/api/decisions` | Record approval or rejection |

See [design.md](design.md) for request/response shapes and diagrams.

## Operational boundaries

- Local health/readiness checks confirm service connectivity and settings, **not** remote permissions or the outcome of a cloud-backed evaluation.
- Model approval is an explicit action and requires a recorded baseline–candidate RMSE comparison. Every promotion creates a new model version; earlier versions, including the original reference model, are kept.
- Job state is in the application database with a heartbeat, so any backend replica can report it and a run whose worker stopped is marked as failed instead of being lost silently.
- Every workspace endpoint requires sign-in; one evaluation or experiment can run per workspace, and `MAX_CONCURRENT_AGENT_RUNS` (default 3) limits runs across all users.
- Training, Supabase, OpenAI, W&B and GCS require their own credentials and service permissions.

## Component documentation

[Monitoring agent](src/agentic_model_monitor/README.md) · [Data processor](src/data_processor/README.md) · [Training](src/training/README.md) · [Ingestion](src/sales_ingestion/README.md) · [Frontend](src/app/frontend/README.md)

## Milestone 5 verification (local, December 12, 2026)

| Verification | Observed result |
|---|---|
| Backend Python tests | **193 passed** |
| Aggregate API/backend/agent coverage | **70.56%** (70% minimum enforced) |
| Ruff lint and Python compilation | Passed |
| Frontend Playwright tests | **25 passed** in previous local verification |
| Integrated frontend and API Docker images | Built successfully |
| Frontend and API container health | Both healthy |
| nginx-to-FastAPI health | `GET /api/health` returned `{"status":"ok", ...}` |
| Latest verified `milestone5` commit | `43e3418` (W&B transient-download retries) |

Reproduce the backend results from the repository root:

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

To check frontend tests and Docker independently:

```bash
bash scripts/verify_local.sh
bash scripts/demo_check.sh
```

### Coverage gaps and known limitations

The **70.56% is aggregate coverage**, not a claim that every module is covered. In the last local report, examples of under-tested modules included:

- `monitoring_agent.py`, `tools/trainer.py`, `tools/model_registry.py`, and `tools/save_memory.py` (0% in the offline suite).
- `tools/inference.py` (~29%) and `tools/read_training_result.py` (~38%).
- `training/utilities/llm_utility_tools/retrieve_experiment.py` (~39%); its transient W&B download retry behavior has dedicated unit tests, but live service behavior is not covered.
- `data_processor/pipeline_cli.py` and `data_processor/tracking.py` (0%).

These percentages describe the **offline test report** and do not establish whether the functions work in an authenticated cloud environment. The local Docker smoke test checks containers and HTTP connectivity, but does not prove public cloud access, Kubernetes scaling, IAM permissions, or cloud-triggered retraining.

The repository includes Kubernetes manifests and deployment tooling under `kubernetes/` and `infrastructure/`; **actual public hosting, scaling evidence, and automatic deployment on merge must be verified separately**. The current approval API records explicit human decisions but does not independently enforce a verified improvement threshold; apply a separate validation gate before claiming fully automated safe promotion. The application is intended for trusted use, and job state is held in memory.
