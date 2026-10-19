# Agentic Model Monitor

Minimal tabular drift monitor in [main.py](main.py), [tools.py](tools.py), and [utilities.py](utilities.py). It compares a reference DataFrame to a current DataFrame and reports feature-level drift.

## Overview
- Reads `GS_BUCKET` from the environment and creates synthetic `reference`/`current` datasets.
- Computes drift for shared columns using numeric and categorical tests.
- Returns a pandas DataFrame and prints it to stdout; bucket upload is intended via GCS helper.

## Architecture and data flow
```mermaid
flowchart LR
A[reference DataFrame] --> B[main.py]
C[current DataFrame] --> B
B --> D[detect_data_drift]
D --> E[KS + Wasserstein]
D --> F[Chi-square]
E --> G[results DataFrame]
F --> G
G --> H[stdout]
G --> I[GCS bucket]
```

## Core logic
`detect_data_drift` in [tools.py](tools.py) intersects shared columns, drops null/non-finite values, and tests each feature:
- numeric: `ks_2samp` + `wasserstein_distance`; `drift_detected = p_value < 0.05`
- categorical: `value_counts` + `chi2_contingency`; same decision rule
- constant categorical features are skipped

`gs_bucket_sync` in [utilities.py](utilities.py) authenticates with a service account JSON and uploads CSV content to GCS using `blob.upload_from_string(...)`.

## Execution workflow
1. `main.py` reads `GS_BUCKET`.
2. Synthetic reference/current data are generated. In practical case, we would be reading features from a GCS bucket.
3. `detect_data_drift(reference, current)` is called.
4. A summary DataFrame is returned and printed.
5. The script writes  results to GCS.

## Docker / testing examples
```bash
cd "/agentic_model_monitor"
chmod +x docker-shell.sh
./docker-shell.sh
```
This script builds the `drift_detector` image, exports `GS_BUCKET="ac215-final-project"`, and runs the container with `-v "$BASE_DIR/../../secrets:/app/secrets"`.

```bash
cd "/agentic_model_monitor"
python3 main.py
```
