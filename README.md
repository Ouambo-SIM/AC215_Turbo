# Turbo — Agentic Model Maintenance

Turbo is a local, containerized interface for investigating retail forecasting-model drift. It connects a dashboard to a FastAPI service and monitoring agent, with Supabase data access, experiment tracking, model artifacts, and a human approval step for model replacement.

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
| Application | `src/frontend.M4/src/api/` and `src/frontend.M4/src/frontend/` | FastAPI backend, dashboard, nginx reverse proxy |

The monitoring and standalone-training integrations have distinct data contracts; the entire pipeline is not a single automated transaction. See [application design](design.md) for the data flow, sequence diagram, UI screens and API contract.

## Run the application

**Requirements:** Docker Desktop with Compose, Google Cloud Application Default Credentials and a private environment file for connected services. Initial credential setup is required; subsequent startup is a single command.

```bash
cp secrets/turbo.env.example secrets/turbo.env
# Populate secrets/turbo.env with authorized credentials and resource identifiers.
gcloud auth application-default login
```

From the **repository root**, start the actual nginx frontend and FastAPI application:

```bash
docker compose -f src/frontend.M4/src/docker-compose.integration.yml up -d --build --wait
```

Open <http://127.0.0.1:8080>. API health is exposed through nginx at <http://127.0.0.1:8080/api/health>.

To inspect and stop services:

```bash
docker compose -f src/frontend.M4/src/docker-compose.integration.yml ps
docker compose -f src/frontend.M4/src/docker-compose.integration.yml logs --tail=80 turbo-api
docker compose -f src/frontend.M4/src/docker-compose.integration.yml down
```

`secrets/turbo.env` is private and git-ignored. The public [environment template](secrets/turbo.env.example) documents supported options without containing real project identifiers. Only upload trusted model artifacts (`.pkl` / `.joblib`); deserializing untrusted Python models is unsafe. The local app is not configured for untrusted public access.

## Development and testing

**Prerequisites:** Python 3.13, [uv](https://docs.astral.sh/uv/), [just](https://github.com/casey/just), Node.js/npm and Chromium for Playwright.

Run **all automated local checks** (Python tests, coverage, lint and Playwright) from the repository root:

```bash
bash scripts/ms4_verify_local.sh
```

For the backend checks only:

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

The root `pyproject.toml` and `uv.lock` define the shared development/test environment. CI enforces **at least 50% aggregate coverage** over the configured API, data processor and agent source directories; this does not mean every cloud operation has been exercised. Browser E2E tests use a stubbed API.

For a **read-only check of the integrated application** (starts the real Compose services, then checks health and connectivity):

```bash
bash scripts/ms4_demo_check.sh
```

For a **simulated frontend development environment** without cloud credentials:

```bash
bash scripts/ms4_mock_demo.sh
```

This serves a mock API on <http://127.0.0.1:8081> and does not execute live model processing. Detailed testing commands and coverage scope are in [tests/README.md](tests/README.md).

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on pushes and pull requests. It checks Python lint/tests/coverage, Playwright browser tests, and both Docker image builds. The workflow uploads test and coverage artifacts.

## API overview

nginx forwards `/api/*` to the FastAPI container. Major routes include:

| Method | Path through nginx | Function |
|---|---|---|
| `GET` | `/api/health` | API health |
| `GET` | `/api/ready` | Local configuration checks |
| `POST` | `/api/models/upload` | Upload a trusted model |
| `POST` | `/api/evaluations` | Start an evaluation |
| `POST` | `/api/experiments` | Start an experiment |
| `GET` | `/api/jobs/{job_id}` | Poll background work |
| `POST` | `/api/decisions` | Record approval or rejection |

See [design.md](design.md) for request/response shapes and diagrams.

## Operational boundaries

- Local health/readiness checks confirm service connectivity and settings, **not** remote permissions or the outcome of a cloud-backed evaluation.
- Model approval is an explicit action. The current API does not independently enforce a verified-metric-improvement policy, and its job state is in memory. Restrict use to trusted local environments and isolated test artifacts.
- Training, Supabase, OpenAI, W&B and GCS require their own credentials and service permissions.

## Component documentation

[Monitoring agent](src/agentic_model_monitor/README.md) · [Data processor](src/data_processor/README.md) · [Training](src/training/README.md) · [Ingestion](src/sales_ingestion/README.md) · [Frontend](src/frontend.M4/src/frontend/README.md)

## Milestone 4 Verification Results

| Verification | Result |
|---|---|
| Automated backend tests | 130 passed |
| Aggregate backend coverage | 52.02% |
| Minimum required coverage | 50% |
| Ruff lint violations | 0 |
| Test warnings | 0 |
| Python compilation | Passed |
| Coverage and JUnit XML reports | Generated |
| Integrated Docker builds | Passed |
| Frontend and API container health | Passed |
| nginx-to-FastAPI connectivity | Passed |
| Configuration readiness | Passed |

Ruff linting covers the API implementation, data processor,
monitoring agent, and automated tests.

GitHub Actions executes the backend verification through
the existing just ci recipe and enforces 50% minimum coverage.

The httpx2 development dependency resolves the Starlette
TestClient deprecation warning.

### Reproducing the Results

Run the following commands from the repository root:

    uv sync --locked --python 3.13
    uv run --locked just ci

To verify the integrated Docker application:

    bash scripts/ms4_demo_check.sh

The frontend is available at http://127.0.0.1:8080.

### Testing Limitations

Cloud-dependent agent operations are not fully exercised
by the automated offline tests. Docker smoke testing verifies
container health, API connectivity, and configuration readiness,
but does not independently verify remote IAM permissions
or execute paid cloud training and LLM operations.
