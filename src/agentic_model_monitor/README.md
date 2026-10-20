# Agentic Model Monitor

## Description

The Agentic Model Monitor checks whether incoming tabular data has shifted from a reference dataset. It compares features shared by the reference and current DataFrames, using statistical tests appropriate for numeric and categorical data, and reports feature-level statistics and drift decisions.

The current example generates synthetic datasets with deliberate distribution changes so the monitoring workflow can be demonstrated without a connected production data source. Results are uploaded as CSV metrics to Google Cloud Storage using a service-account credential file. The design will be connected to real feature data and extended with additional drift analyses.

## Python files

- [main.py](main.py): Runs the sample monitoring workflow, generates synthetic reference/current data, invokes drift detection, and uploads the results to Google Cloud Storage.
- [tools.py](tools.py): Implements feature-level drift checks, using a Kolmogorov–Smirnov test and Wasserstein distance for numeric features and a chi-square test for categorical features.
- [utilities.py](utilities.py): Provides a Google Cloud Storage helper for uploading local files, downloading bucket objects, and uploading metrics as CSV.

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
`detect_data_drift` in [tools.py](tools.py) first selects columns present in both datasets, excluding any columns the caller asked it to ignore. It removes missing values before analysis and also removes non-finite values from numeric features. Features with too few valid observations are skipped.

- For numeric features, the function applies the two-sample Kolmogorov–Smirnov test to evaluate whether the reference and current distributions differ. It also calculates the Wasserstein distance to describe the size of the distribution shift. Drift is flagged when the test's p-value is below the configured significance threshold, which defaults to `0.05`.
- For categorical features, the function counts the occurrences of each category in both datasets and arranges those counts into a contingency table. A chi-square test evaluates whether the category proportions differ, and the same p-value threshold determines whether drift is flagged. Features with only one category across both datasets are skipped because they cannot be compared meaningfully.

The function returns one result row per analyzed feature, including the feature type, test statistic, p-value, numeric Wasserstein distance where applicable, and drift decision. `gs_bucket_sync` in [utilities.py](utilities.py) initializes a Google Cloud Storage client from a service-account JSON file and can upload the results as CSV content.

## Execution workflow
1. `main.py` reads `GS_BUCKET`.
2. Synthetic reference/current data are generated. In practical case, we would be reading features from a GCS bucket.
3. `detect_data_drift(reference, current)` is called.
4. A summary DataFrame is returned and printed.
5. The script writes  results to GCS.

## Current limitations
- Drift detection needs broader statistical analysis, including additional tests and approaches for different data characteristics.
- Model drift is not currently monitored by comparing model predictions with actual (ground-truth) outcomes.
- The workflow still uses synthetic data; it needs integration with real data output from the `data_processor` unit.

## Docker / testing examples
```bash
cd "/agentic_model_monitor"
chmod +x docker-shell.sh
./docker-shell.sh
```
This script builds the `drift_detector` image, exports `GS_BUCKET="ac215-final-project"`, and runs the container with `-v "$BASE_DIR/../../secrets:/app/secrets"`.

```bash
python3 main.py
```
