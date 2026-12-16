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

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on pushes and pull requests. It checks Python lint/tests/coverage (with a disposable PostgreSQL service), the Pulumi program with offline mocks, Playwright browser tests, and both Docker image builds. The workflow uploads test and coverage artifacts. Its `deploy-gke` job **deploys a passing `main` commit only if seven required GitHub Actions deployment variables and an existing authorized GKE cluster are configured**. If they are missing, the job is skipped; a skipped job is *not* a public deployment. See [deployment finish checklist](docs/MS5_DEPLOYMENT_FINISH.md).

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

## Milestone 5 verification and submission status

Last reported local run on **December 15, 2026**, before any subsequent changes:

| Check | Last observed local result |
|---|---|
| Backend tests | 501 passed, 5 skipped |
| Aggregate coverage | 75.96% (70% minimum enforced) |
| Ruff and Python compilation | Passed |
| Playwright | 55 passed |
| Local Docker API/frontend | Both healthy; `/api/health` returned `status: ok` |

These are historical local results, **not a guarantee for the current commit**. Re-run:

```bash
bash scripts/verify_local.sh
python3 scripts/check_gke_readiness.py
```

The prediction-monitoring implementation compares **actual production `.predict()`
outputs** with aligned observed sales, reports MAE/WAPE/RMSE/bias and residual
drift, and keeps monitoring read-only. [Configure windows and drift exclusions](docs/MS5_MONITORING_CONFIGURATION.md).

The application supports two verified human approval pathways:

- Standard promotion requires a strictly lower measured candidate RMSE
  compared with the production model and a saved model artifact.
- Inference recovery handles incompatible production models using independently
  verified held-out candidate performance and an aligned persistence benchmark.

Recovery approval verifies artifact identity and the active reference model.
Atomic database promotion protects against concurrent production-model updates.
No automatic promotion occurs.

**Cloud deployment is not established by local tests.** To complete the showcase:
verify `deploy-gke` ran successfully on `main` (not skipped), confirm a real public
HTTPS URL works from another device, demonstrate autoscaling and restore service,
and capture screenshots / video / blog submission evidence. Use
[the final deployment runbook](docs/MS5_DEPLOYMENT_FINISH.md). Never commit
`secrets/turbo.env` or promote an unverified uploaded model.


## Final deployment and demonstration

- Live application: https://everfit-showcase.duckdns.org/
- Project blog: https://harvard-iacs.github.io/AC215-Projects/projects/ac215-fall-2026/everfit-ai/
- Presentation: https://www.youtube.com/watch?v=Z-Qx9bAaoZg
- Deployment: Google Kubernetes Engine with automated GitHub Actions releases.
- Verified deployment workflow: https://github.com/Ouambo-SIM/AC215_Turbo/actions/runs/49641968347

The deployed application requires authenticated access.

### Current ML workflow limitations

Evaluation and retraining are initiated by the user through the dashboard.
Once initiated, the agent orchestrates data preparation, investigation,
training and candidate evaluation. Scheduled retraining triggered by new
data is not currently implemented. Production model replacement requires
explicit human approval.

The CI/CD workflow automatically releases application updates, but does
not automatically retrain models on every code change.

General-purpose LLM token comparisons are preliminary and do not establish
equivalent-workload performance or total operating cost savings.

## Milestone 5: Final Deployment and Project Delivery

### Project Deliverables

- **Application:** https://everfit-showcase.duckdns.org/
- **Blog:** https://harvard-iacs.github.io/AC215-Projects/projects/ac215-fall-2026/everfit-ai/
- **Video:** https://www.youtube.com/watch?v=Z-Qx9bAaoZg
- **Submission branch:** main
- **Cloud provider:** Google Cloud Platform
- **Deployment:** Google Kubernetes Engine (GKE)

### Production Deployment

- Public HTTPS access with authentication.
- Containerized frontend and FastAPI backend.
- Independent Cloud Run monitoring and training jobs.
- Kubernetes Horizontal Pod Autoscaling.
- Node pool autoscaling and pod disruption budgets.
- Persistent application state and model version management.
- Google Secret Manager integration.
- Encrypted workspace database credentials.
- Automated GitHub Actions testing, builds and deployment.

### Kubernetes Scaling Validation

| Parameter | Configuration |
|---|---|
| Minimum backend replicas | 2 |
| Maximum backend replicas | 4 |
| CPU utilization target | 60% |
| Worker nodes during validation | 2 |
| Frontend replicas | 2 |

The December 15, 2026 load test was initiated using:

    bash kubernetes/validate.sh --load 40 300 --pod-restart --wait-scale-down

Kubernetes recorded a SuccessfulRescale event increasing the
desired backend replica count to four because CPU utilization
exceeded the configured target.

Three backend replicas became available at the captured
observation. Both frontend replicas and both worker nodes
remained ready.

The validation also initiated a backend pod deletion to exercise
resilience. Successful recovery is not asserted without the
completed validation output.

CPU utilization subsequently fell to approximately 1-2%.
The HPA subsequently reduced the desired replica count from four to three and then two as CPU utilization fell below the target. Both backend and frontend deployments returned to 2/2 ready replicas, confirming successful automatic scale-up and scale-down.

Evidence: [Deployment validation logs](docs/evidence/ms5/).

### CI/CD and Testing

| Metric | Result |
|---|---|
| Backend tests passed | 501 |
| Tests skipped | 5 |
| Tests failed | 0 |
| Reported backend coverage | 75.96% |
| Required coverage | 70% |
| Ruff linting | Passed |

GitHub Actions runs backend tests, API integration tests,
Playwright frontend tests, infrastructure tests using offline
mocks, and Docker image builds.

Passing main-branch commits are automatically deployed to GKE.

Verified deployment workflow:
https://github.com/Ouambo-SIM/AC215_Turbo/actions/runs/49641968347

Testing gaps are documented in [tests/README.md](tests/README.md).

Standalone training and ingestion test suites are not
comprehensively exercised by the current CI workflow.

### Machine Learning Workflow

The application integrates data preparation, model evaluation,
drift detection, candidate training, performance verification
and human-approved production model replacement.

Demonstrated recovery experiment:

| Metric | Result |
|---|---|
| Available observations | 199 |
| Training observations | 159 |
| Held-out observations | 40 |
| Candidate RMSE | 3.9247 |
| Persistence benchmark RMSE | 5.4406 |
| RMSE reduction vs benchmark | 27.9% |

The original production model could not generate valid predictions
on the evaluated dataset. No numerical improvement over the
original model is claimed.

Production model replacement requires verified evaluation
evidence, artifact validation and explicit human approval.

### Challenges and Solutions

- Long-running investigations: independent Cloud Run jobs.
- Changing workloads: Kubernetes autoscaling.
- Invalid database credentials: authentication preflight checks.
- Credential exposure: revocation, source cleanup and local
  Gitleaks secret scanning.
- Inconsistent W&B credentials: shared Secret Manager credential
  across monitoring and training jobs.
- Unsafe model replacement: verified metrics and human approval.

### Known Limitations

- Evaluation and retraining are currently user-triggered.
- Scheduled retraining triggered by new data is not implemented.
- CI/CD deploys application code but does not automatically
  retrain models after every code change.
- External service outages can interrupt experiments.
- Automatic recovery of completed training after a subsequent
  retrieval failure is not implemented.
- Mandatory CI secret scanning remains future work.
- Broader model compatibility and production security hardening
  remain future work.
- Token efficiency results are exploratory. Workloads and models
  differed, and complete Turbo token attribution was not
  established. No definitive total cost savings are claimed.

### Post-Submission Infrastructure

Following course staff guidance, dedicated cloud resources may
be decommissioned after final submission to avoid ongoing costs.
The public application URL may become unavailable afterward.

Source code, deployment instructions, experiment evidence,
screenshots and CI/CD records are retained for reproducibility.
