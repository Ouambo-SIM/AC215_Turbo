# Agentic Model Maintenance — Milestone 3

## Overview

This project explores how to maintain retail demand-forecasting models after deployment. Small and medium-sized retailers need reliable forecasts to plan inventory and promotions, but changing prices, promotions, seasonal patterns, and customer behavior can cause model performance to decline. Detecting a change is only the first step: investigating data quality, understanding forecast errors, evaluating retraining options, and recording findings can be time-consuming for teams without dedicated MLOps support.

This project supports the maintenance of retail demand-forecasting models as sales patterns, prices, promotions, and other inputs change. It connects data preparation, drift and performance diagnostics, controlled model experiments, and human-reviewed decisions about whether to replace a production model.

**Milestone 3 (MS3)** extends the Milestone 2 (MS2) monitoring prototype with a reproducible data pipeline, an agent-driven investigation workflow, a cloud-based training component, and a dashboard/API for human review.

## System at a glance

```mermaid
flowchart LR
    A[(Supabase sales data)] --> B[Data processor]
    B --> C[Validated features + trainer config]
    C -. Training handoff .-> D[Cloud Run training job]
    D --> E[(W&B results + GCS models)]
    A --> F[Monitoring agent]
    F --> G[Drift checks + candidate evaluation]
    G --> H[Turbo dashboard + API]
    H --> I{Human decision}
    I -->|Approve| J[Promote candidate model]
    I -->|Reject| K[Keep current model]
```

The arrows show the intended overall workflow; **not every cross-component handoff is fully integrated**. In particular, the agent documents its own candidate-training path, while the Cloud Run trainer can also be run independently.

## What changed since Milestone 2?

| Component | Milestone 3 additions or modifications | Details |
|---|---|---|
| **Sales ingestion** | **Carried over from MS2:** prepared Good, Drift, and removed-pattern scenarios and Supabase utilities; no MS3-specific changes documented here. | [Sales ingestion](src/sales_ingestion/README.md) |
| **Data processor** | **Expanded:** Supabase snapshots, validated feature generation, Parquet outputs, generated trainer configurations, and DVC reproducibility. | [Data processor](src/data_processor/README.md) |
| **Agentic model monitor** | **Expanded:** OpenAI Agents SDK investigation, Supabase-backed diagnostics, feature drift and model-error checks (when actuals/predictions exist), candidate experiments, structured recommendations, and GCS artifacts. | [Monitoring agent](src/agentic_model_monitor/README.md) |
| **Training** | **NEW in MS3:** a configuration-driven **Cloud Run Job** for time-series regression, time-series cross-validation, hyperparameter tuning, **Weights & Biases (W&B)** experiment tracking, and fitted-pipeline storage in GCS. | [Training](src/training/README.md) |
| **Frontend** | **Expanded:** interactive Turbo dashboard and FastAPI bridge to run evaluations/experiments and record human approval or rejection; replaces the MS2 static-dashboard-only scope. | [Frontend and API](src/frontend/README.md) |

## Current status and evidence

- **Data preparation:** the MS3 data-processor README reports a successful M5 test of **363 records × 1,672 features**, with **zero missing values**, plus **10/10 passing unit tests**.
- **Model training:** cloud training runs and W&B logging have been demonstrated. **Screenshots proving successful training runs, saved W&B metrics/cross-validation results, and Cloud Run execution logs are in [`src/training/README.md`](src/training/README.md)** (with images in the training component's `docs/images/` folder).
- **Monitoring and decisions:** the agent can investigate, evaluate candidate models, and recommend actions; deployment/promotion requires human approval through the frontend workflow.
- **Integration boundary:** the data processor writes Parquet features and a trainer configuration, whereas the standalone Cloud Run trainer expects a CSV and JSON run specification. The processor also notes that aligned target labels must be supplied for supervised training. These handoffs need to be aligned for a fully automated end-to-end pipeline.

## Getting started

Each component README contains its own prerequisites, configuration, commands, tests, and deployment instructions. In general, the stack uses **Supabase** for sales records, **GCS** for artifacts, **W&B** for experiment tracking, **Cloud Run** for deployed services/jobs, and **Docker** for containerized execution. Keep API keys and service-account credentials out of source control.

---

## Milestone 4 — Automated Testing and CI

Milestone 4 adds shared automated testing and GitHub Actions
continuous integration to the existing project.

### Quick Start for Developers

Clone the repository and enter its root directory.

Create a Python 3.13 virtual environment:

```bash
uv venv --python 3.13 .venv
source .venv/bin/activate
```

Install the initial CI testing dependencies:

```bash
uv pip install pytest pytest-cov ruff \
    pandas numpy pydantic PyYAML scikit-learn \
    pyarrow supabase python-dotenv fastapi httpx \
    python-multipart
```

Install Just:

```bash
brew install just
```

The command above uses Homebrew on macOS. Linux users should
install Just using an appropriate supported method.

### Run the Tests

From the repository root:

```bash
just test
```

Run the full locally configured CI checks:

```bash
just ci
```

Generate the backend coverage report:

```bash
just coverage
```

### Available Developer Commands

| Command | Purpose |
|---|---|
| `just --list` | Show all available commands |
| `just unit` | Run tests in `tests/unit/` |
| `just integration` | Run tests in `tests/integration/` |
| `just system` | Run tests in `tests/system/` |
| `just test` | Run all configured pytest tests |
| `just coverage` | Generate backend coverage and test reports |
| `just lint` | Check shared test code with Ruff |
| `just format-check` | Verify test formatting without editing files |
| `just build-check` | Check test-file Python syntax |
| `just ci` | Run shared syntax, lint, formatting and coverage checks |

If no system tests have been contributed yet, `just system`
may report that no tests were collected.

### How Teammates Add Tests

Tests are organized into three categories:

```text
tests/
├── unit/
├── integration/
└── system/
```

Choose the appropriate directory and create a Python file
whose name begins with `test_`.

For example:

```text
tests/unit/test_drift_detection.py
```

Pytest will automatically discover the test under the existing
configuration. No separate Justfile is required.

For the detailed explanation of the framework, naming rules,
fixtures, dependency installation, coverage, and troubleshooting,
see **[Testing Guide](tests/README.md)**.

### Automated GitHub Actions

The workflow lives at:

```text
.github/workflows/ci.yml
```

It automatically runs after pushes and pull requests.

The workflow currently:
- Installs Python and shared test dependencies
- Runs the Justfile CI checks
- Generates test and coverage reports
- Uploads available reports as GitHub Actions artifacts
- Builds the static frontend Docker image

Test failures still cause CI failures.

The 50% coverage threshold is temporarily not enforced while
the team develops additional tests. The final Milestone 4
submission must satisfy the course's overall backend/API
coverage requirement.

### Component Documentation

Each component maintains its own README:

- [Data Processor](src/data_processor/README.md)
- [Monitoring Agent](src/agentic_model_monitor/README.md)
- [Training](src/training/README.md)
- [Frontend and API](src/frontend/README.md)

The shared test framework does not replace those
component-specific setup instructions.
