# Data Processor — Section 3

## Purpose

The Data Processor sits between `sales_ingestion` (Section 2) and `agentic_model_monitor` (Section 4).

Franck's component generates the historical features and stores them in Supabase. Our component validates and organizes these prepared records into a pandas DataFrame for Yoseph's drift detector.

## Data Flow

```text
sales_ingestion
      |
      v
   Supabase
      |
      v
prepared_features.py
      |
      v
Pandas DataFrame (1,672 columns)
      |
      v
agentic_model_monitor
```

The complete live integration is still in progress.

## Project Structure

```text
data_processor/
├── prepared_features.py
├── integration_demo.py
├── testing/
│   └── test_prepared_features.py
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── README.md
├── .gitignore
└── .dockerignore
```

## Main Files

### prepared_features.py

This is our main processing file. It contains three functions:

- `expected_feature_columns()`: Defines the expected 1,672 feature columns.
- `flatten_supabase_record()`: Converts nested `lag_features` into ordinary dictionary fields.
- `prepare_feature_dataframe()`: Converts records into a pandas DataFrame, checks required columns and missing values, and standardizes column order.

The feature count is:

8 current-day features + (13 historical features × 128 lags) = 1,672 columns.

A lag represents a previous observation. For example, `Sales_Quantity_lag7` represents sales from seven previous daily observations.

### integration_demo.py

Creates three synthetic records that resemble Franck's prepared data and passes them through `prepare_feature_dataframe()`.

Expected output: 3 rows and 1,672 columns.

The demo does not retrieve actual Supabase records.

### testing/test_prepared_features.py

Contains three unit tests verifying:

1. The expected feature count is 1,672.
2. Two valid records produce a 2 × 1,672 DataFrame.
3. Missing historical features cause an error.

## Running Tests

From the repository root:

```bash
PYTHONPATH="$PWD/src" python -m unittest \
  data_processor.testing.test_prepared_features -v
```

Expected result: 3 tests passing.

## Running the Demo

```bash
PYTHONPATH="$PWD/src" python -m data_processor.integration_demo
```

Expected output includes:

```text
Section 2-style records: 3
Processed DataFrame rows: 3
Processed feature columns: 1672
```

## Docker

Build:

```bash
docker build -t data-processor \
  -f src/data_processor/Dockerfile \
  src/data_processor
```

Run:

```bash
docker run --rm data-processor
```

The container runs the synthetic integration demo.

## Current Limitations

- Actual Supabase records are not yet retrieved by this component.
- Reference and current data windows still need to be selected for drift detection.
- The connection to Yoseph's monitor has not been tested end to end.
- Current validation checks structure and missing values, not all business rules.

## Summary

Section 2 generates the features.

Section 3 validates, flattens, and organizes them.

Section 4 analyzes them for drift.

Our three Python files implement, demonstrate, and test the Section 3 processing logic.