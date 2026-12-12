# Data Processor

## Overview

The Data Processor prepares Supabase sales records for the
model-monitoring and training components.

The Milestone 4 monitoring integration connects directly to the existing
agent interface without modifying its investigation logic.

We currently support two separate workflows:

1. Monitoring integration: a lightweight 56-period lag
   DataFrame used by the monitoring tools.
2. Configurable preprocessing: our existing YAML-driven
   128-lag M5 pipeline with DVC, Parquet and trainer JSON.

The monitoring integration is the active Milestone 4 handoff.
The configurable workflow is retained for future training
integration and other supported customer formats.

## Milestone 4 — Monitoring Integration

### Architecture

Supabase sales_records
    |
    v
data_processor/monitoring_data.py
    |
    | Fetch recent records
    | Flatten sales and price lag periods 1–56
    | Validate records, numeric lags and timestamps
    | Sort records chronologically
    v
One pandas DataFrame
    |
    v
agentic_monitoring/agent/tools/raw_data.py
    |
    v
The existing MonitoringContext
    |
    v
Data profiling / drift detection / agent investigation

### Main Files

- monitoring_data.py
  Shared Supabase loader, lag flattening and quality checks.

- testing/test_monitoring_data_handoff.py
  Automated tests for data preparation and import compatibility.

- ../agentic_model_monitor/agentic_monitoring/agent/tools/raw_data.py
  Imports get_supabase_data() from our Data Processor.

### Functions

get_supabase_data(SUPABASE_URL, SUPABASE_KEY, p=56, date=None)

Retrieves up to 1,000 recent Supabase records and returns a
chronologically sorted pandas DataFrame.

The date argument is retained for call compatibility but
does not currently apply a date filter.

flatten_monitoring_records(records, lag_periods=56)

Flattens existing nested Sales_Quantity and sell_price
lags numbered 1 through 56.

validate_monitoring_data(df, current_size=30)

Reports basic readiness for drift detection, row count,
lag-column count and missing lag values.

It is a basic readiness check, not a guarantee that all
statistical monitoring tools will succeed.

### Expected Data

Original columns are preserved, including:
- id
- created_at
- wday
- month
- sell_price
- other current-day features

Flattened historical features include:
- Sales_Quantity_lag1 through Sales_Quantity_lag56
- sell_price_lag1 through sell_price_lag56

The current M5 dataset produces 112 lag columns.

This module does not train a model, generate predictions,
or create missing historical observations.

### Verified Integration Results

Our live Supabase integration test returned:

- 363 records
- 123 total columns
- 112 flattened lag columns
- 0 missing lag values
- 333 historical/reference records
- 30 recent/current records

All 9 monitoring-data unit tests passed.

These numbers describe the tested database snapshot.
Results can change when new records are inserted.

### Setup for Teammates

From the Git repository root:

    cd /path/to/Agentic-Model-Maintenance

Activate your Python environment containing pandas
and supabase.

Set the import paths:

    export PYTHONPATH="$PWD/src:$PWD/src/agentic_model_monitor"

Load your own authorized Supabase environment variables:

    SUPABASE_URL
    SUPABASE_KEY

Do not commit credentials or print secret values.

### Test the Shared Import

    python - <<'PY'
    from agentic_monitoring.agent.tools.raw_data import get_supabase_data
    from data_processor.monitoring_data import get_supabase_data as shared_loader

    assert get_supabase_data is shared_loader
    print("PASS: Monitoring agent imports the shared Data Processor")
    PY

### Run the Automated Tests

From the repository root:

    python -m unittest \
      src/data_processor/testing/test_monitoring_data_handoff.py -v

Expected result from our verified run:

    Ran 9 tests
    OK

### Test with Real Supabase Records

Run from the repository root with credentials loaded:

    python - <<'PY'
    import os

    from agentic_monitoring.agent.tools.raw_data import get_supabase_data
    from data_processor.monitoring_data import validate_monitoring_data

    df = get_supabase_data(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_KEY"],
    )

    report = validate_monitoring_data(df)

    print("Shape:", df.shape)
    print("Report:", report)

    assert report["ready_for_drift"], report["issues"]
    print("PASS: Supabase -> Data Processor -> monitoring loader")
    PY

### Monitoring agent compatibility

The monitoring agent calls:

    data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY)

The DataFrame is passed to MonitoringContext and shared
with the existing registered monitoring tools.

No changes to the agent's reasoning or prompts are needed
for this DataFrame handoff.

The complete agent investigation and statistical drift
execution require separate tests.

IMPORTANT: Docker must include the data_processor module
and configure the Python import path. Local Python import
success does not guarantee container compatibility.

## Existing YAML-Driven Processing

The original M3 preprocessing system is retained.

Location:

    src/data_processor/configs/customer_m5.yaml

This configuration defines:
- Supabase table and retrieval settings
- Processing mode: nested_lags
- 128 expected lag periods
- Current and historical features
- Numerical and categorical feature declarations
- Nonnegative feature checks
- Excluded metadata fields

The processor also supports configured flat and
raw_timeseries input modes.

The M5 workflow prepares 1,672 feature columns:

    8 current features + (13 historical features x 128 lags)

The YAML workflow is independent of the lightweight
56-lag monitoring view.

## Existing DVC Workflow

Location:

    src/data_processor/dvc.yaml

DVC defines two stages:

1. snapshot_m5
   Retrieves Supabase records into data/snapshots/m5.jsonl.

2. preprocess_m5
   Reads the snapshot, validates and processes features,
   and generates:
   - data/processed/m5.parquet
   - configs/generated/m5_trainer.json
   - data/reports/m5.json

DVC tracks declared dependencies and outputs so processing
can be repeated using the same saved snapshot.

To run the DVC pipeline, from the repository root:

    export PYTHONPATH="$PWD/src"

    cd src/data_processor

    uv run python -m dvc repro

    uv run python -m dvc status

Supabase credentials must be available for snapshot
retrieval.

DVC does not automatically detect new rows in a live
Supabase database. The snapshot must be refreshed to
incorporate newly inserted data.

The 56-lag monitoring function does not invoke DVC.

## Training Integration

The existing configurable processor can generate
a Parquet dataset and trainer preprocessing JSON.

These are intended for downstream model training.

The standalone trainer currently has a
different dataset/configuration interface, so an
additional integration step is required.

The 56-lag monitoring DataFrame does not generate
actual model predictions or target labels.

## What Remains

- Exercise the registered drift tool on the shared DataFrame.
- Verify Docker builds include data_processor/monitoring_data.py.
- Validate the Python import path and locked dependencies in CI.
- Align model predictions with actual targets for degradation checks.
- Align processed dataset/configuration formats with the standalone trainer.

## Summary

Milestone 4 adds a shared, tested Data Processor
integration for the monitoring agent.

The agent's existing logic remains unchanged, while
Supabase retrieval, 56-lag flattening, validation and
chronological ordering are owned by the Data Processor.

The original YAML/DVC workflow is preserved as a separate
reproducible and configurable preprocessing capability.
