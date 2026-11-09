# Data Processor — Milestone 3

## What does it do?

The Data Processor prepares customer data for model training and monitoring.

It:
1. Reads sales records from Supabase.
2. Saves a reproducible snapshot.
3. Validates and processes the features.
4. Produces a Parquet dataset and trainer configuration.

Our M5 test processed 363 records with 1,672 features each and no missing values.

Flow:
Supabase → Snapshot → Preprocessing → Parquet + Trainer JSON → Training / Monitoring

## Project Files

All Python files are in `src/data_processor/`.

| File | Purpose |
|---|---|
| `config.py` | Reads and validates customer settings |
| `supabase_source.py` | Retrieves Supabase records in batches |
| `prepared_features.py` | Handles original M5 lag features |
| `preprocessing.py` | Validates and processes the dataset |
| `config_builder.py` | Generates trainer configuration |
| `preprocessor_builder.py` | Builds the sklearn preprocessing transformer |
| `agent_tools.py` | Tools for creating and inspecting configurations |
| `pipeline_cli.py` | Runs snapshot and preprocessing commands |
| `tracking.py` | W&B tracking support |
| `gcs_store.py` | GCS configuration storage support |
| `integration_demo.py` | Docker demo with sample records |
| `testing/` | Unit tests |
| `Dockerfile` | Container setup |

Files at the repository root:

- `configs/customer_m5.yaml` — M5 source and feature settings
- `configs/customer_raw_example.yaml` — Example for another data format
- `configs/trainer_m5.json` — Generated trainer preprocessing configuration
- `dvc.yaml` / `dvc.lock` — Reproducible pipeline
- `docker-compose.dev.yml` — Docker development service
- `.env` — Local credentials (never commit)

## Setup

Run commands from the repository root (`Agentic-Model-Maintenance`).

Requirements:
- Python 3.13
- uv
- Docker Desktop (for container demo)
- Supabase access
- Optional: W&B account and GCP access

Install uv on macOS if needed:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Install Python dependencies:

```bash
uv sync --project src/data_processor
```

Create a root `.env` file:

```dotenv
SUPABASE_URL=https://YOUR-PROJECT-ID.supabase.co
SUPABASE_KEY=YOUR_AUTHORIZED_API_KEY
```

Use a backend secret only in a trusted backend environment.
Never commit `.env`, expose credentials in screenshots, or put backend keys in frontend code.

Load the environment:

```bash
set -a
source .env
set +a
export PYTHONPATH="$PWD/src"
```

## Run the Real Data Pipeline

1. Retrieve Supabase data:

```bash
mkdir -p data/snapshots data/processed data/reports

uv run --project src/data_processor \
  python -m data_processor.pipeline_cli snapshot \
  --config configs/customer_m5.yaml \
  --output data/snapshots/customer_m5.jsonl
```

2. Preprocess the snapshot:

```bash
uv run --project src/data_processor \
  python -m data_processor.pipeline_cli preprocess \
  --config configs/customer_m5.yaml \
  --snapshot data/snapshots/customer_m5.jsonl \
  --output data/processed/customer_m5.parquet \
  --report data/reports/customer_m5.json \
  --trainer-config configs/trainer_m5.json
```

Outputs:
- `data/snapshots/customer_m5.jsonl` — Retrieved records
- `data/processed/customer_m5.parquet` — Processed features
- `data/reports/customer_m5.json` — Processing report
- `configs/trainer_m5.json` — Trainer preprocessing configuration

3. Verify the dataset:

```bash
uv run --project src/data_processor python -c '
import pandas as pd
df = pd.read_parquet("data/processed/customer_m5.parquet")
print("Rows:", len(df))
print("Features:", len(df.columns))
print("Missing:", int(df.isna().sum().sum()))
'
```

Our verified result:
- 363 rows
- 1,672 features
- 0 missing values

The row count may change if Supabase data changes.

## Tests

Run all unit tests:

```bash
export PYTHONPATH="$PWD/src"
uv run --project src/data_processor \
  python -m unittest discover \
  -s src/data_processor/testing -p "test_*.py" -v
```

Last tested result: 10/10 passed.

## Reproducibility with DVC

DVC tracks the snapshot and preprocessing stages.

```bash
export PYTHONPATH="$PWD/src"
uv run --project src/data_processor dvc repro
uv run --project src/data_processor dvc status
```

For a fresh clone, initialize DVC once if `.dvc/` is not present:

```bash
uv run --project src/data_processor dvc init
```

The current project has already been initialized.

Note: DVC confirms the pipeline is reproducible from its declared inputs; querying a live Supabase table can produce different snapshots if its contents change.

## Docker Demo

Start Docker Desktop, then run:

```bash
docker compose -f docker-compose.dev.yml build
docker compose -f docker-compose.dev.yml run --rm data-processor
```

The Docker demo processes three sample records into 1,672 features. It is not the live Supabase workflow.

## Optional W&B Tracking

Log into W&B, then rerun the preprocessing step with `--wandb`:

```bash
uv run --project src/data_processor wandb login
```

```bash
uv run --project src/data_processor \
  python -m data_processor.pipeline_cli preprocess \
  --config configs/customer_m5.yaml \
  --snapshot data/snapshots/customer_m5.jsonl \
  --output data/processed/customer_m5.parquet \
  --report data/reports/customer_m5.json \
  --trainer-config configs/trainer_m5.json \
  --wandb
```

Check the W&B project for the logged preprocessing run. Do not upload raw customer data unless approved.

## GCS and Training Handoff

The two main outputs needed by model training are:

- `data/processed/customer_m5.parquet`
- `configs/trainer_m5.json`

`gcs_store.py` provides a GCS storage helper. GCS access needs valid Google Cloud credentials and a bucket with appropriate permissions.

The trainer should use `preprocessor_builder.py` to build a transformer from the JSON config, fit it only on training data, and save the fitted transformer with the model.

The processed M5 feature dataset does not by itself contain target labels for supervised training. The training team must supply aligned labels.

## What Has Been Tested?

- Supabase retrieval: passed
- Data validation and preprocessing: passed
- Unit tests: 10/10 passed
- Parquet output: 363 × 1,672, no missing values
- Trainer config generation: passed
- DVC: passed
- Docker integration demo: passed

W&B logging, GCS handoff, and Vertex AI integration require their own integration checks.

## Summary

The Data Processor converts customer records into validated model features and creates a consistent preprocessing configuration. This makes the data easier to reuse for model monitoring and training without changing the original Supabase records.
