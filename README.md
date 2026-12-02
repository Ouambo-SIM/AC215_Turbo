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
├── tests/                        # shared tests: unit/, integration/, system/
│   └── README.md                 # testing guide
└── src/
    ├── sales_ingestion/          # Supabase scenarios and utilities
    ├── data_processor/           # validated features, Parquet outputs, trainer config
    ├── agentic_model_monitor/    # OpenAI Agents SDK monitoring agent (+ Cloud Run app.py)
    ├── training/                 # configuration-driven Cloud Run training job (W&B)
    └── frontend/                 # Turbo dashboard + FastAPI bridge + Docker/Compose
```

| Component | Role | Details |
|---|---|---|
| **Sales ingestion** | Prepared Good / Drift scenarios and Supabase utilities | [README](src/sales_ingestion/README.md) |
| **Data processor** | Supabase snapshots, validated features, Parquet outputs, trainer configurations, DVC reproducibility | [README](src/data_processor/README.md) |
| **Monitoring agent** | Investigates drift and model error, runs candidate experiments, writes a structured recommendation to GCS | [README](src/agentic_model_monitor/README.md) |
| **Training** | Cloud Run job: time-series CV, hyperparameter tuning, W&B tracking, model storage in GCS | [README](src/training/README.md) |
| **Frontend + API** | Dashboard and FastAPI bridge for evaluations, experiments and human decisions | [README](src/frontend/README.md) |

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

Create a secrets file **outside the repository** at `../secrets/turbo.env` (relative to the repo root) with:

```text
SUPABASE_URL=...
SUPABASE_KEY=...
OPENAI_API_KEY=...
WANDB_API_KEY=...      # only if the agent uses W&B
```

Then, from the repository root:

```bash
cd src/frontend
docker compose up --build
```

Open <http://localhost:8080>.

> Never commit keys or service-account files. Use a test bucket instead of the shared one when experimenting.

### 2. Run the tests

One-time setup (Python 3.13):

```bash
uv venv --python 3.13 .venv
source .venv/bin/activate
uv pip install pytest pytest-cov ruff \
    pandas numpy pydantic PyYAML scikit-learn \
    pyarrow supabase python-dotenv fastapi httpx python-multipart
brew install just        # macOS; see https://github.com/casey/just for other systems
```

Then, from the repository root:

```bash
just unit           # tests/unit
just integration    # tests/integration
just system         # tests/system
just test           # everything pytest.ini collects
just coverage       # tests + coverage report (coverage.xml)
just ci             # build-check + lint + format-check + coverage (same as GitHub)
```

The full guide (test types, how to add a test, configuration files, troubleshooting) is in **[tests/README.md](tests/README.md)**.

## Continuous integration

`.github/workflows/ci.yml` runs on every push, pull request and manual trigger:

1. **Shared backend tests and coverage:** installs Python 3.13, the test dependencies and `just`, runs `just ci`, and uploads `coverage.xml` and `pytest-results.xml` as workflow artifacts.
2. **Frontend Docker build:** builds the dashboard image to confirm it still builds.

Any failing test fails the workflow.

## Testing and coverage

The project uses three kinds of automated tests:

| Type | Folder | What it checks |
|---|---|---|
| **Unit** | `tests/unit/` | Individual functions in isolation (no network, no cloud) |
| **Integration** | `tests/integration/` | Several components working together, with external services mocked |
| **System** | `tests/system/` | Application-level behavior: API requests, upload validation, a user flow in the dashboard |

The course requires **at least 50 % backend coverage**. Coverage is reported on every CI run (`just coverage`). <!-- TODO before submission: replace with the real number from the latest passing CI run, e.g. "Latest CI run: NN % (link)". -->

## Current status and known limitations

- **Data preparation:** a test run over the M5 sample produced 363 records × 1,672 features with no missing values (see the data processor README).
- **Training:** Cloud Run training and W&B logging have been demonstrated; screenshots are in the training README.
- **Monitoring and decisions:** the agent investigates, evaluates candidates and recommends an action; promotion requires human approval through the dashboard.
- **Integration boundary:** the data processor writes Parquet features and a trainer configuration, whereas the standalone Cloud Run trainer expects a CSV and a JSON run specification. These handoffs still need aligning for a fully automated pipeline.
- **Job state:** the API keeps job status in memory, so jobs are lost if the API restarts. Artifacts and decisions are persisted to the artifacts folder / GCS.

## Security

Keep API keys, tokens and service-account credentials out of source control. Use environment variables or a secrets file outside the repository, and rotate any key that has been shared in chat, screenshots or commits.

## Team

Course AC215 — Team Turbo.
