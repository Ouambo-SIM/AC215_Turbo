import os
import json
import tempfile
import time
from pathlib import Path
from .read_reference_model import load_pipeline_from_gcs
from google.cloud import storage
from ....tools.impersonation import impersonate

import pandas as pd
import wandb

from agents import function_tool


def _download_wandb_file_with_retry(run, table_path, **kwargs):
    """Retry transient W&B communication failures during file retrieval."""
    delays = (1, 2)

    for attempt in range(len(delays) + 1):
        try:
            return run.file(table_path).download(**kwargs)
        except wandb.errors.CommError as exc:
            message = str(exc).lower()
            transient = any(
                phrase in message
                for phrase in (
                    "busy",
                    "timed out",
                    "timeout",
                    "temporarily unavailable",
                )
            )

            if not transient or attempt == len(delays):
                raise

            time.sleep(delays[attempt])


def get_experiment_results(experiment_id: str) -> tuple[dict, pd.DataFrame]:
    """
    Retrieve experiment metrics and cross-validation
    results from Weights & Biases.

    Returns:
        results: Dictionary of experiment information.
        cv_results_df: Cross-validation results DataFrame.
    """

    # 1. Connect to W&B
    api = wandb.Api()   ##### will need to use my wandb api key by puting in Google Cloud Secret Manager
    WANDB_PROJECT = os.getenv("WANDB_PROJECT", "forecasting-monitoring")


    # 2. Retrieve experiment using its run ID
    WANDB_ENTITY = os.environ["WANDB_ENTITY"]
    run = api.run(f"{WANDB_ENTITY}/{WANDB_PROJECT}/{experiment_id}")

    # 3. Retrieve experiment information
    results = {
        "experiment_id": experiment_id,
        "state": run.state,

        "hyperparameters": dict(run.config),

        "metrics": {
            "train_rmse": run.summary.get("train_rmse"),
            "best_cv_rmse": run.summary.get("best_cv_rmse"),
            "best_test_rmse": run.summary.get("best_test_rmse")
        },

        "model_gcs_uri": run.summary.get("model_gcs_uri")
    }

    # 4. Retrieve cross-validation table metadata
    table_info = run.summary.get("cross_validation")

    if table_info is None:
        return results, None

    table_info = dict(table_info)

    table_path = table_info.get("path")

    if not table_path:
        return results, None

    # 5. Download table
    with tempfile.TemporaryDirectory() as temp_dir:

        downloaded_file = _download_wandb_file_with_retry(
            run,
            table_path,
            root=temp_dir,
            replace=True,
        )

        table_data = json.loads(
            Path(downloaded_file.name).read_text()
        )

    # 6. Reconstruct DataFrame
    cv_results_df = pd.DataFrame(
        table_data["data"],
        columns=table_data["columns"]
    )

    return results, cv_results_df




def load_experiment_model(experiment_id: str):
    """
    Retrieve a fitted ML pipeline from GCS using its experiment ID.

    The pipeline contains both the fitted preprocessor and
    the trained regression model.

    Args:
        experiment_id: Unique W&B experiment run ID.

    Returns:
        Fitted scikit-learn pipeline object.
    """

    # 1. Retrieve the experiment from W&B
    WANDB_PROJECT = os.getenv("WANDB_PROJECT", "forecasting-monitoring")
    api = wandb.Api()
    WANDB_ENTITY = os.environ["WANDB_ENTITY"]
    run = api.run(f"{WANDB_ENTITY}/{WANDB_PROJECT}/{experiment_id}")

    # 2. Retrieve the model's GCS URI
    model_uri = run.summary.get("model_gcs_uri")

    if not model_uri:
        raise ValueError(
            f"No model_gcs_uri found for experiment {experiment_id}"
        )

    # 3. Extract bucket name and object path
    if not model_uri.startswith("gs://"):
        raise ValueError(f"Invalid GCS URI: {model_uri}")

    bucket_name, blob_name = model_uri[5:].split("/", 1)

    # 4. Download and load model
    with tempfile.TemporaryDirectory() as temp_dir:

        local_model_path = Path(temp_dir) / "model.joblib"

        client, _ = impersonate(os.getenv("TRAINING_SERVICE_ACCOUNT", ""),os.environ["TRAINING_PROJECT"])
        blob = client.bucket(bucket_name).blob(blob_name)

        blob.download_to_filename(str(local_model_path))

        # Deserialize the fitted pipeline
        fitted_pipeline = load_pipeline_from_gcs(str(local_model_path))

    # 5. Return the fitted pipeline
    return fitted_pipeline