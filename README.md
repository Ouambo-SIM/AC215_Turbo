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
