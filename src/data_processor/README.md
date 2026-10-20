# Data Processor

## Purpose

The Data Processor sits between `sales_ingestion` and `agentic_model_monitor`.
It validates the prepared feature records produced by ingestion, flattens the nested
`lag_features` object used in Supabase, and returns a consistent pandas DataFrame for
downstream model monitoring.

## Milestone 2 Flow

```text
sales_ingestion
      |
      | prepared feature records
      v
   Supabase
      |
      | current fields + lag_features
      v
data_processor
      |
      | validated pandas DataFrame
      v
agentic_model_monitor
      |
      | drift metrics / monitoring output
      v
  GCS / frontend
```

## Section 2 Input Contract

The current ingestion workflow performs the 128-lag feature engineering before records
are inserted into Supabase. Each prepared record is expected to contain these eight
current-day fields:

- `wday`
- `month`
- `event_name_1`
- `event_type_1`
- `event_name_2`
- `event_type_2`
- `sell_price`
- `day_of_month`

Historical features are stored inside the nested `lag_features` dictionary.

The Data Processor expands those values into normal DataFrame columns. With 128 lags,
the expected prepared schema contains:

```text
8 current-day features
+ 13 historical features x 128 lags
= 1,672 feature columns
```

## Section 4 Output Contract

The downstream drift monitor is designed to receive pandas DataFrames, for example:

```python
detect_data_drift(reference: pd.DataFrame, current: pd.DataFrame)
```

The Data Processor therefore returns a pandas DataFrame with a consistent 1,672-column
schema. The team still needs to define how reference and current record windows are
selected from storage.

## Project Structure

```text
data_processor/
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── README.md
├── prepared_features.py
├── integration_demo.py
├── validation.py
├── cleaning.py
├── m5_context.py
├── features.py
├── pipeline.py
└── testing/
```

`prepared_features.py` is the primary adapter for the current Supabase-based handoff.
The earlier raw-data preprocessing modules are retained because they are tested and can
still be used for raw M5 preprocessing experiments.

## Local Setup

From the repository root, activate a local virtual environment if desired:

```bash
source ~/section3-venv/bin/activate
```

With the folder placed at `src/data_processor`, run all tests using:

```bash
PYTHONPATH="$PWD/src" python -m unittest discover \
  -s src/data_processor/testing \
  -t src \
  -p 'test_*.py' \
  -v
```

Expected result:

```text
Ran 25 tests
OK
```

Run the integration demo:

```bash
PYTHONPATH="$PWD/src" python -m data_processor.integration_demo
```

Expected output includes:

```text
Processed feature columns: 1672
Ready for agentic_model_monitor.detect_data_drift()
```

## Docker

The service can be built and tested independently.

From the repository root:

```bash
docker build \
  -t data-processor \
  -f src/data_processor/Dockerfile \
  src/data_processor
```

Run the container:

```bash
docker run --rm data-processor
```

The container runs the Section 2-format integration demo by default.

Expected output includes:

```text
Section 2-style records: 3
Processed DataFrame rows: 3
Processed feature columns: 1672
Ready for agentic_model_monitor.detect_data_drift()
```

Run all tests inside Docker:

```bash
docker run --rm data-processor \
  uv run \
  --project /app/data_processor \
  --locked \
  python -m unittest discover \
  -s data_processor/testing \
  -p 'test_*.py' \
  -v
```

Expected result:

```text
Ran 25 tests
OK
```

## Current Integration Limits

- `sales_ingestion` currently needs to provide multiple records, not only the latest row,
  for meaningful drift detection.
- The team must define how reference and current windows are labeled or selected.
- The root `docker-compose.yml` still needs to orchestrate all services end to end.
- Supabase and GCS credentials must be provided through environment variables or mounted
  secrets and must not be committed to Git.
