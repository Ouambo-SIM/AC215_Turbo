# Agentic Model Maintenance — Milestone 4

## Overview

Small and medium-sized retailers rely on demand-forecasting models, but changing prices, promotions, seasonality and customer behavior make those models decay after deployment. Detecting the change is only the first step: someone still has to investigate data quality, understand the forecast errors, evaluate retraining options and decide whether to replace the production model.

This project supports that maintenance loop. It connects data preparation, drift and performance diagnostics, controlled model experiments, and a **human-reviewed decision** about whether to replace a production model.

**Milestone 4 (MS4)** builds on the Milestone 3 prototype and adds:

- An application layer: the **Turbo dashboard** (frontend) and a **FastAPI bridge** (backend API) that lets a person upload a model, request evaluations/experiments, follow job progress and record an approve/reject decision.
- **Automated tests** (unit, integration and system) with a shared `just` workflow.
- **Continuous integration** with GitHub Actions on every push and pull request.
- **Containerized startup** of the dashboard and API with Docker Compose.

## System at a glance

```mermaid
flowchart LR
    A[(Supabase sales data)] --> B[Data processor]
    B --> C[Validated features + trainer config]
    C -. training handoff .-> D[Cloud Run training job]
    D --> E[(W&B results + GCS models)]
    A --> F[Monitoring agent]
    F --> G[Drift checks + candidate evaluation]
    G --> H[(GCS artifacts / decision JSON)]
    H --> I[Turbo API - FastAPI]
    I <--> J[Turbo dashboard]
    J --> K{Human decision}
    K -->|Approve| L[Promote candidate model]
    K -->|Reject| M[Keep current model]
```

The arrows show the intended overall workflow; **not every cross-component handoff is fully automated**. In particular, the agent has its own candidate-training path, and the Cloud Run trainer can also be run independently.

## Code organization

```text
.
├── README.md                     # this file
├── justfile                      # shared developer commands (test, coverage, lint, ci)
├── pytest.ini  .coveragerc  ruff.toml
├── .github/workflows/ci.yml      # GitHub Actions (Milestone 4 CI)
├── tests/                        # shared tests: unit/, integration/
│   └── README.md                 # testing guide
└── src/
    ├── sales_ingestion/          # Supabase scenarios and utilities
    ├── data_processor/           # validated features, Parquet outputs, trainer config
    ├── agentic_model_monitor/    # OpenAI Agents SDK monitoring agent (+ Cloud Run app.py)
    ├── training/                 # configuration-driven Cloud Run training job (W&B)
    └── frontend.M4/src/          # Turbo dashboard + FastAPI bridge + Docker/Compose
```

| Component | Role | Details |
|---|---|---|
| **Sales ingestion** | Prepared Good / Drift scenarios and Supabase utilities | [README](src/sales_ingestion/README.md) |
| **Data processor** | Supabase snapshots, validated features, Parquet outputs, trainer configurations, DVC reproducibility | [README](src/data_processor/README.md) |
| **Monitoring agent** | Investigates drift and model error, runs candidate experiments, writes a structured recommendation to GCS | [README](src/agentic_model_monitor/README.md) |
| **Training** | Cloud Run job: time-series CV, hyperparameter tuning, W&B tracking, model storage in GCS | [README](src/training/README.md) |
| **Frontend + API** | Dashboard and FastAPI bridge for evaluations, experiments and human decisions | [README](src/frontend.M4/src/frontend/README.md) |

## The application: frontend and API

The **Turbo dashboard** is a static web page served by nginx. nginx forwards every request under `/api/` to the **Turbo API**, so the browser only talks to one origin.

Long-running work (evaluations, experiments) is asynchronous: the API returns a job id and the dashboard polls it until the job finishes.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check |
| `POST` | `/models/upload` | Upload a model file for evaluation |
| `POST` | `/evaluations` | Start an evaluation job |
| `POST` | `/experiments` | Start a candidate-model experiment job |
| `GET` | `/jobs/{job_id}` | Poll a job's status and result |
| `POST` | `/decisions` | Record the human approve / reject decision |

The monitoring agent is also deployable on its own (`src/agentic_model_monitor/agentic_monitoring/app.py`) with `GET /health` and `POST /run`.

## Getting started

### 1. Run the application (dashboard + API)

Prerequisites: Docker with Docker Compose, and a Google login for the shared bucket (`gcloud auth application-default login`).

Create a git-ignored secrets file at `secrets/turbo.env` (relative to the repo root) with:

```text
SUPABASE_URL=...
SUPABASE_KEY=...
OPENAI_API_KEY=...
WANDB_API_KEY=...      # only if the agent uses W&B
```

Then, from the repository root:

```bash
docker compose -f src/frontend.M4/src/docker-compose.integration.yml up --build
```

Open <http://localhost:8080>.

> Only upload trusted model files: `.pkl` and `.joblib` are executable deserialization formats. Never commit keys or service-account files. Use a test bucket instead of the shared one when experimenting.

### 2. Run Python tests (shared root UV lockfile)

Prerequisites: Python 3.13, [uv](https://docs.astral.sh/uv/), and [`just`](https://github.com/casey/just). Run these from the repository root. The committed `uv.lock` is the authoritative shared development/test environment; do **not** manually assemble dependencies with `pip`.

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

To run checks separately:

```bash
uv run --locked just unit           # tests/unit
uv run --locked just integration    # tests/integration
uv run --locked just system         # FastAPI tests in src/frontend.M4/src/api/tests
uv run --locked just coverage       # expanded API + data processor + agent coverage
```

`just ci` runs syntax compilation, Ruff lint and the full Python coverage gate. `just format-check` is available separately; it is not part of the current CI recipe. The measured source scope is `src/frontend.M4/src/api`, `src/data_processor` and `src/agentic_model_monitor/agentic_monitoring/agent`. Some agent modules are presently unexecuted by offline tests; a passing aggregate percentage does not prove every agent workflow.

### 3. Run frontend browser tests

```bash
cd src/frontend.M4/src/frontend
npm ci
npx playwright install chromium
npm test
```

Playwright uses a **fake API** for UI-flow tests. Its success is not proof that a live agent/training run succeeded.

### 4. Demo/connection verification

With Docker Desktop running and your private `secrets/turbo.env` and Google ADC already configured:

```bash
python3 scripts/ms4_product_doctor.py
bash scripts/ms4_demo_check.sh
```

The demo check starts the Compose services, verifies the API via nginx, and runs a **read-only connectivity smoke test**. It does not upload or approve a model, invoke paid training, or verify cloud IAM permissions. For a genuine agent evaluation, use `scripts/ms4_smoke_test.py` with its explicit model replacement acknowledgement, an approved test model and test storage configuration.

**Startup limitation:** This Compose file is **not yet zero-configuration**. It requires local secrets and host Google ADC, so discuss a TF-approved offline demo or provide a dedicated safe local-only mode if the no-manual-setup requirement is interpreted literally.

The detailed testing guide is [tests/README.md](tests/README.md).

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request, with optional manual invocation. It contains three jobs:

1. **Python:** installs dependencies from root `uv.lock`, runs `just ci`, enforces at least 50% of the expanded API/backend measurement, and uploads test and coverage reports.
2. **Playwright:** installs Node dependencies and Chromium, runs the frontend fake-API browser tests, and uploads test artifacts.
3. **Docker:** builds the integrated FastAPI image and nginx frontend image.

All three jobs must pass on the **`milestone4`** branch. Local results previously reported 128 tests and 51.99% broad coverage, but verify the current GitHub run; numbers may change after modifications.

## Testing and coverage

Unit tests live in `tests/unit/`; integration tests in `tests/integration/`; API system tests in `src/frontend.M4/src/api/tests/`. Browser tests live in the frontend package. There is **no** root `tests/system/` directory. The CI coverage threshold measures a configured API/backend source scope, not every file in the entire repository, and mocks do not demonstrate real cloud behavior.

## Current status and known limitations

- **Data preparation:** a test run over the M5 sample produced 363 records × 1,672 features with no missing values (see the data processor README).
- **Training:** Cloud Run training and W&B logging have been demonstrated; screenshots are in the training README.
- **Monitoring and decisions:** the agent investigates, evaluates candidates and recommends an action; promotion requires an explicit approval request, but the API does not yet independently enforce a verified-metrics policy; use trusted test artifacts only.
- **Integration boundary:** the data processor writes Parquet features and a trainer configuration, whereas the standalone Cloud Run trainer expects a CSV and a JSON run specification. These handoffs still need aligning for a fully automated pipeline.
- **Job state:** the API keeps job status in memory, so jobs are lost if the API restarts. Artifacts and decisions are persisted to the artifacts folder / GCS.

## Security

Keep API keys, tokens and service-account credentials out of source control. Use environment variables or a secrets file outside the repository, and rotate any key that has been shared in chat, screenshots or commits.

## Team

Course AC215 — Team Turbo.

## Credential-free simulated UI demo

For a containerized UI walkthrough that requires no secrets or Google credentials:

```bash
bash scripts/ms4_mock_demo.sh
```

This starts nginx and the project's **mock API** on <http://127.0.0.1:8081>. It demonstrates UI interactions and simulated results; it does **not** run the real FastAPI service, monitoring agent, Supabase, W&B, or Cloud Run. Use `bash scripts/ms4_demo_check.sh` (with configured private credentials) to check the real nginx-to-FastAPI connection. The mock demo is not evidence of successful real cloud integration.
