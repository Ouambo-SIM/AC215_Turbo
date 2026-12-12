# Forecasting Model Training — Cloud Run Jobs

Containerized, configuration-driven training for time-series regression. This component reads a CSV dataset and a JSON run specification from Google Cloud Storage (GCS), trains and evaluates a scikit-learn-compatible pipeline, tracks experiments with Weights & Biases (W&B), and persists the fitted pipeline to GCS.

**Deployment model:** a **Cloud Run Job**, not an HTTP-serving Cloud Run service. Each execution starts the training container, completes one experiment, and exits. Agent integration utilities exist in the project, but are not required to run the training job.

## Architecture and execution flow

```mermaid
flowchart TD
    A[Training dataset CSV] --> B[(GCS: data/)]
    C[Training config JSON] --> D[(GCS: training-configs/)]
    D --> E[Cloud Run Job execution]
    B --> E
    E --> F[trainer/task.py: load and validate RunConfig]
    F --> G[Load CSV; sort by time; split features and target]
    G --> H[Build preprocessing and estimator]
    H --> I[Chronological 80/20 train/test split]
    I --> J[TimeSeriesSplit + hyperparameter search on training set]
    J --> K[Fit selected pipeline; evaluate train and holdout RMSE]
    K --> L[(Weights & Biases: config, RMSE, CV table)]
    K --> M[(GCS: training-runs/experiment_id/model.joblib)]
    M --> N[Record model_gcs_uri in W&B run summary]
    L --> O[Retrieve experiment metrics and CV results]
    N --> O
```

The run's `experiment_id` links its W&B run ID to the GCS model artifact path. Cloud Run execution names are separate operational identifiers used for job status and logs.


## Evidence of successful training runs

The screenshots below show completed training runs in Weights & Biases, a saved cross-validation table/metrics view in W&B, and successful Cloud Run Job logs including model persistence to GCS.

### W&B runs overview

![W&B runs overview](docs/images/wandb_runs_overview.png)

This view shows multiple completed runs in the `forecasting-monitoring` project, confirming that experiments were successfully logged to Weights & Biases.

### W&B cross-validation table and logged metrics

![W&B cross-validation table](docs/images/wandb_cv_table.png)

This workspace view shows the `cross_validation` table saved from training runs. It provides evidence that cross-validation results were logged and can be inspected in W&B after execution.

### Cloud Run Job execution logs

![Cloud Run Job logs](docs/images/cloud_run_job_logs.png)

These Cloud Run logs show a successful training execution, including the model save path in GCS, the final printed RMSE, and the successful job completion message.

## What the training job does

The container entry point is `python -m trainer.task`, configured by the repository `Dockerfile`.

1. Read `TRAINING_CONFIG_URI` from the environment and download the JSON configuration from GCS.
2. Validate the config with `RunConfig` (Pydantic).
3. Read `data_uri` as CSV from GCS, optionally parse and sort by `time_column`, and exclude the target and time column from predictors.
4. Construct the preprocessing `ColumnTransformer` using `preprocessor_builder(**preprocessor_config)` and instantiate the configured model.
5. Validate the model's hyperparameter grid, then split data chronologically: **80% train / 20% holdout test**, with no shuffling.
6. On the training partition, search hyperparameters with `TimeSeriesSplit` and **RMSE** as the optimization metric. Standard models use scikit-learn `GridSearchCV`; XGBoost uses the custom early-stopping search.
7. Fit the selected pipeline and report training, cross-validation, and holdout RMSE. Save the fitted **preprocessor + model** as one `model.joblib` file in GCS.
8. Log parameters, metrics and the CV results table to W&B; record the model's `model_gcs_uri` in the W&B run summary.

### Supported model families

| `model_name` | Estimator | Grid key convention |
|---|---|---|
| `lasso` | `sklearn.linear_model.Lasso` | `model__alpha`, `model__max_iter`, etc. |
| `ridge` | `sklearn.linear_model.Ridge` | `model__alpha`, etc. |
| `random_forest` | `sklearn.ensemble.RandomForestRegressor` | `model__n_estimators`, etc. |
| `xgboost` | `xgboost.XGBRegressor` | **Bare parameter names** (`max_depth`, `learning_rate`, etc.) for the custom XGBoost search |

In the current `task.py`, XGBoost uses early stopping during cross-validation and then fits the selected pipeline on the training partition with early stopping disabled. Its custom grid must use bare estimator parameter names; sklearn models require the `model__` prefix.

### Experiment outputs

| Output | Where to find it |
|---|---|
| `train_rmse` | W&B run summary |
| `best_cv_rmse` | W&B run summary |
| `best_test_rmse` | W&B run summary |
| Selected parameters and search settings | W&B run config (`best_params`, `param_grid`, `cv_splits`) |
| Cross-validation results | W&B table named `cross_validation` |
| Fitted preprocessing + model pipeline | `gs://training_request_bucket/training-runs/<experiment_id>/model.joblib` |
| Model artifact location | W&B run summary: `model_gcs_uri` |
| Execution diagnostics | Cloud Run Job execution logs |

**Metric definitions:** RMSE is lower-is-better. `best_cv_rmse` is the best mean validation RMSE from time-series cross-validation. `best_test_rmse` is computed on the final chronological holdout. The reported `train_rmse` is evaluated on the training partition with the selected fitted pipeline.

## Repository components

The following paths reflect the imports and Dockerfile supplied with this training component. Place the files in their expected package structure before running the commands below.

```text
<build-context>/
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── sample_preprocessor.py
├── sample_training_config.json
├── docker-shell-training.sh
├── trainer/
│   └── task.py
├── orchestration/
│   └── training_request.py
└── utilities/
    └── llm_utility_tools/
        ├── upload_config.py
        ├── upload_data.py
        ├── retrieve_experiment.py
        ├── training_integration.py
        └── ...
```

The Dockerfile copies `pyproject.toml`, `uv.lock`, `sample_preprocessor.py` and the **`trainer/`** directory into the image. It does **not** copy the `orchestration/` or `utilities/` directories; these are client-side helpers, not necessary for a direct Cloud Run Job execution. The local integration test imports `utilities.llm_utility_tools.training_integration`. Verify the actual source tree follows that package layout.

> **Preprocessing note:** `sample_preprocessor.py` is a placeholder builder. It supports cyclical month/weekday encoding, one-hot categorical encoding, and ordinal encoding. Although it accepts `lags` and `target_ftr_tolag`, it does **not** currently generate lags. Lag features must already exist in the input data or be supported by a future builder. The custom `CyclicalEncoder` class must remain importable when loading saved `.joblib` pipelines.

## Prerequisites

- Google Cloud CLI (`gcloud`) with permission to build images, deploy/execute Cloud Run Jobs, and access the project's storage resources.
- Docker for optional local testing; Python environment containing the dependencies for W&B retrieval.
- GCP project **`ac215-507918`**, Cloud Run region **`us-central1`**, and GCS bucket **`training_request_bucket`**.
- Google Cloud APIs for Cloud Run, Cloud Build, Artifact Registry, Cloud Storage and Secret Manager enabled as applicable.
- A Cloud Run **runtime service account** with permissions to **read** the configuration/data GCS objects, **create** model objects in the output bucket, and **access** the W&B secret. Grant least-privilege IAM permissions at the appropriate bucket/secret scope. The user/deployer separately needs permission to deploy/execute the job (including execution overrides if overriding env vars).
- A W&B account and API key with access to the `forecasting-monitoring` project. The W&B **entity** (account/team namespace) must match the project used for retrieval.

For a new machine, authenticate your CLI and local application-default credentials (ADC) if running the container locally:

```bash
gcloud auth login
gcloud config set project ac215-507918
gcloud auth application-default login
```

Cloud Run uses its **assigned runtime service account**, not your local ADC file.

## Training configuration

The training job takes one configuration URI from `TRAINING_CONFIG_URI`. Your JSON file must contain at least the required fields from the `RunConfig` Pydantic schema in `trainer/task.py`:

| Field | Purpose |
|---|---|
| `data_uri` | `gs://` URI to input CSV |
| `experiment_id` | W&B run ID and GCS model folder ID; required in the current code even though its type allows `None` |
| `target_column` | Prediction target in CSV |
| `time_column` | Optional column used to sort observations chronologically |
| `preprocessor_config` | Keyword args passed to `sample_preprocessor.preprocessor_builder`; must be nonempty |
| `model_name` | One of `lasso`, `ridge`, `random_forest`, `xgboost` |
| `model_params` | Estimator constructor arguments; defaults to `{}` |
| `param_grid` | Nonempty dictionary of nonempty hyperparameter lists |
| `cv_splits` | Number of `TimeSeriesSplit` folds (default 4; minimum 2) |
| `output_prefix` | Declared in config (default `training-runs`) |
| `wandb_project` | Declared in config (normally `forecasting-monitoring`) |

**Current-code limitation:** `main()` currently hardcodes the output bucket `training_request_bucket`, output prefix `training-runs`, and W&B project `forecasting-monitoring` when invoking `run_training()`. Changing `output_prefix` or `wandb_project` in the JSON **does not change** those destinations without updating `task.py`.

An example for a Lasso run (modify feature names and GCS data path for your dataset):

```json
{
  "data_uri": "gs://training_request_bucket/data/sales_records_for_test.csv",
  "experiment_id": "lasso_demo_001",
  "target_column": "sell_price",
  "time_column": null,
  "preprocessor_config": {
    "lags": [],
    "cat_ftrs": ["event_name_1", "event_type_1", "event_name_2", "event_type_2"],
    "ordinal_ftrs": [],
    "ordinal_cats": [],
    "target_ftr_tolag": [],
    "month_ftrs": ["month"],
    "wday_ftrs": ["wday"]
  },
  "model_name": "lasso",
  "model_params": {"fit_intercept": true, "random_state": 90},
  "param_grid": {"model__alpha": [0.001, 0.01, 0.1, 1.0], "model__max_iter": [10000]},
  "cv_splits": 4,
  "output_prefix": "training-runs",
  "wandb_project": "forecasting-monitoring"
}
```

**Important:** This illustration is not a guarantee that a particular CSV works with these categories or transformations. Check that your actual input columns and preprocessor settings match. The uploaded `sample_training_config.json` has `ordinal_ftrs: []` but a nonempty `ordinal_cats` value containing feature names, which is not an ordinal-category specification; review it before reproducing a run.

Use a **new** `experiment_id` for each run, with conservative characters (`A-Z`, `a-z`, `0-9`, `_`, `-`). The model upload uses `if_generation_match=0`, so rerunning with the same ID can fail if its model artifact already exists.

## Deploy the Cloud Run training job

The commands below use **Bash / Google Cloud Shell**. Run them from the **Docker build context** shown above, not from an arbitrary subfolder. The exact Artifact Registry repository/image URI and job runtime service-account email were not provided in the uploaded files; supply the values from your GCP environment.

### 1. Set deployment variables

```bash
export PROJECT_ID="ac215-507918"
export REGION="us-central1"
export JOB_NAME="forecasting-training-job"
export REPOSITORY="YOUR_ARTIFACT_REGISTRY_REPOSITORY"
export IMAGE_NAME="forecasting-trainer"
export IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPOSITORY}/${IMAGE_NAME}:latest"
export RUN_SERVICE_ACCOUNT="YOUR_RUNTIME_SERVICE_ACCOUNT@${PROJECT_ID}.iam.gserviceaccount.com"
```

The Artifact Registry repository must already exist. To inspect repositories:

```bash
gcloud artifacts repositories list --project="$PROJECT_ID" --location="$REGION"
```

If you're updating an existing job, you can use its current image URI instead of defining a new repository:

```bash
gcloud run jobs describe "$JOB_NAME" --project="$PROJECT_ID" \
  --region="$REGION" --format="yaml"
```

Read the `image:` value and set `IMAGE_URI` accordingly; if it is a fixed digest, choose a new writable **tag** in the same repository for the next build.

### 2. Build and push the container

```bash
gcloud builds submit --tag "$IMAGE_URI" --project="$PROJECT_ID" .
```

The Dockerfile uses `python:3.11-slim`, installs dependencies with `uv sync --frozen --no-dev`, and runs `/.venv/bin/python -m trainer.task`. Ensure `pyproject.toml` and `uv.lock` exist in the build context. Rebuild whenever `task.py`, the preprocessor, the Dockerfile, or image dependencies change.

### 3. Configure the W&B secret

The container calls `wandb.init()` and requires access to the W&B API key. The recommended pattern is to store the key in **Secret Manager** and expose it as the environment variable `WANDB_API_KEY`.

For example, **if a Secret Manager secret named `wandb-api-key` already exists**, set it on the job as:

```bash
--set-secrets="WANDB_API_KEY=wandb-api-key:latest"
```

The Cloud Run runtime service account must have **Secret Manager Secret Accessor** for that secret. Do **not** commit the key to JSON, the Dockerfile, or Git. Confirm the secret's actual name in your environment before using the command below.

### 4. Create or update the Cloud Run Job

For **first deployment**:

```bash
gcloud run jobs create "$JOB_NAME" \
  --image="$IMAGE_URI" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --service-account="$RUN_SERVICE_ACCOUNT" \
  --tasks=1 \
  --set-secrets="WANDB_API_KEY=wandb-api-key:latest" \
  --set-env-vars="TRAINING_CONFIG_URI=gs://training_request_bucket/training-configs/test-run.json"
```

For a job that **already exists**, rebuild and then update its image:

```bash
gcloud run jobs update "$JOB_NAME" \
  --image="$IMAGE_URI" \
  --project="$PROJECT_ID" \
  --region="$REGION"
```

An image-only update normally preserves the job's existing runtime configuration. If its service account or secret wiring has not been configured, add those flags explicitly when updating it. Inspect current settings with:

```bash
gcloud run jobs describe "$JOB_NAME" \
  --project="$PROJECT_ID" --region="$REGION" --format=yaml
```

These commands deploy a **job**; there is no service URL and no need to set a listening port. See [Google Cloud's Cloud Run Jobs documentation](https://docs.cloud.google.com/run/docs/create-jobs).

## Execute a training run

### 1. Put the input data in GCS

```bash
gcloud storage cp path/to/your-data.csv \
  gs://training_request_bucket/data/sales_records_for_test.csv
```

The CSV must include the configured `target_column` and all columns required by `preprocessor_config`. If `time_column` is set, that column must be parseable as dates.

### 2. Create a unique configuration and upload it

Copy `sample_training_config.json` to a new local file, adjust its `experiment_id`, data path, model, param grid and preprocessing fields, then upload:

```bash
gcloud storage cp my-training-run.json \
  gs://training_request_bucket/training-configs/my-training-run.json
```

The **JSON's `experiment_id`**, not the filename, determines the W&B run ID and GCS model output folder.

### 3. Execute and wait for completion

```bash
gcloud run jobs execute "$JOB_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars="TRAINING_CONFIG_URI=gs://training_request_bucket/training-configs/my-training-run.json" \
  --wait
```

Or use `--async` instead of `--wait` to submit without waiting. The `training_request.py` helper uses `--async`; the integration module can poll the resulting Cloud Run execution separately.

### 4. Inspect execution status and logs

```bash
gcloud run jobs executions list \
  --job="$JOB_NAME" --project="$PROJECT_ID" --region="$REGION"
```

Inspect a particular execution (replace the name reported by the command above):

```bash
gcloud run jobs executions describe EXECUTION_NAME \
  --project="$PROJECT_ID" --region="$REGION" --format=yaml
```

Read logs in the Cloud Run console or using the CLI:

```bash
gcloud run jobs logs read "$JOB_NAME" \
  --project="$PROJECT_ID" --region="$REGION" --limit=100
```

A successful execution prints the loaded data shape, final holdout RMSE, and GCS model path. The job's process exit status indicates whether the container completed; it does not print the entire experiment record to the caller.

## Reproduce a run and retrieve results from W&B

### Reproduce a training run

To reproduce a previous setup, retain the same **input dataset**, **configuration/model hyperparameters**, **preprocessor implementation**, and **container/dependency version**. Create a **fresh experiment ID** and corresponding config file to avoid collisions with existing GCS model objects.

A repeated experiment with the same settings is not guaranteed to produce bitwise-identical results, particularly if an estimator uses randomness or the execution environment/dependencies change. Fix any relevant random seeds in `model_params` and record the deployed image version for reproducibility.

After uploading the new config, use the `gcloud run jobs execute ... --wait` command above. The new run will produce a separate W&B run and model folder.

### Inspect W&B in the browser

Open your W&B entity's **`forecasting-monitoring`** project and locate the run whose **run ID** matches `experiment_id`. Examine the run configuration, summary metrics and `cross_validation` table.

### Retrieve results programmatically

The repository provides `get_experiment_results(experiment_id)` in `retrieve_experiment.py`. It returns an experiment summary dictionary and (when available) a pandas DataFrame of CV results.

```python
from utilities.llm_utility_tools.retrieve_experiment import get_experiment_results

experiment_id = "lasso_demo_001"  # use an actual completed W&B run ID
summary, cv_df = get_experiment_results(experiment_id)

print("Run state:", summary["state"])
print("Metrics:", summary["metrics"])
print("Model URI:", summary["model_gcs_uri"])
if cv_df is not None:
    print(cv_df.head())
```

Before this works locally, install the relevant Python dependencies, authenticate to W&B (for example `wandb login` or `WANDB_API_KEY`), and authenticate to GCP if downloading the model. The source currently uses `wandb.Api().run("forecasting-monitoring/<experiment_id>")`. If W&B does not resolve the expected entity automatically, update that path to **`<WANDB_ENTITY>/forecasting-monitoring/<experiment_id>`**.

The fitted model can be retrieved separately (only load trusted `.joblib` artifacts):

```python
from utilities.llm_utility_tools.retrieve_experiment import load_experiment_model

pipeline = load_experiment_model("lasso_demo_001")
# pipeline contains the fitted preprocessor and regressor
```

> **Security:** `joblib.load` uses Python pickle deserialization and should be used only for trusted model artifacts. Importable custom preprocessing classes and compatible library versions are required to load the fitted pipeline.

### Inspect the artifact directly in GCS

```bash
gcloud storage ls \
  gs://training_request_bucket/training-runs/EXPERIMENT_ID/
```

The expected object is `model.joblib`. `model_gcs_uri` in W&B is the canonical URI to use when available.

## Optional local Docker smoke test

The provided `docker-shell-training.sh` builds and runs the container locally using:

- a mounted local ADC JSON file at `/app/adc.json`;
- `WANDB_API_KEY` passed from your shell;
- a mounted `sample_preprocessor.py`;
- a hard-coded `TRAINING_CONFIG_URI=gs://training_request_bucket/training-configs/test-run.json`.

Example:

```bash
export WANDB_API_KEY="<your-key>"  # supply via your shell/secret manager; never commit
bash docker-shell-training.sh
```

This script requires Docker and a valid `$HOME/.config/gcloud/application_default_credentials.json`. Its config path must exist in GCS. The local script is a **smoke test**; building with `docker build` does **not** deploy to Cloud Run. Avoid placing credentials in the image itself.

For a programmatic end-to-end check of upload → submit → poll → W&B retrieval, the supplied `test_training_integration.py` accepts `--data`, `--config` and `--timeout` arguments (run from the Python project root with the package imports available):

```bash
python test_training_integration.py \
  --data path/to/your-data.csv \
  --config sample_training_config.json \
  --timeout 1800
```

This test **creates and submits a new experiment**. It generates a fresh experiment ID, uploads dataset/config to GCS, submits the Cloud Run Job, and waits for its metrics/model URI; it is not an offline unit test.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `RunConfig` validation error | Required JSON fields; note `experiment_id: str \| None` is still **required** without `= None` |
| Container cannot read GCS CSV/config | Object URI, existence, runtime service-account storage permissions |
| W&B `CommError` / invalid run ID | Use a conservative alphanumeric/underscore/hyphen experiment ID; check W&B key and entity/project |
| Model upload fails with precondition error | An object already exists at `training-runs/<experiment_id>/model.joblib`; use a new experiment ID |
| Preprocessing error | Confirm input columns, categorical/ordinal config, and that requested lag features already exist |
| `TRAINING_CONFIG_URI` missing | Provide `--update-env-vars="TRAINING_CONFIG_URI=gs://...json"` at execution or configure it on the job |
| Cloud Run reports success but results lookup fails | Confirm correct W&B entity/run ID and that summary metrics/table are available |
| `ModuleNotFoundError: sample_preprocessor` | Verify `sample_preprocessor.py` is in Docker build context and copied to `/app` |

## References

- [Google Cloud — Create and update Cloud Run Jobs](https://docs.cloud.google.com/run/docs/create-jobs)
- [Google Cloud — Execute Cloud Run Jobs](https://docs.cloud.google.com/run/docs/execute/jobs)
- [Google Cloud CLI — `gcloud run jobs deploy`](https://docs.cloud.google.com/sdk/gcloud/reference/run/jobs/deploy)
- [Weights & Biases documentation](https://docs.wandb.ai/)
