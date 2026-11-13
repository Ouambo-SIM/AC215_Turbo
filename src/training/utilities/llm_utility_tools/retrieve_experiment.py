import os
import json
import tempfile
from pathlib import Path
import joblib
from google.cloud import storage


import pandas as pd
import wandb

from agents import function_tool


WANDB_PROJECT = "forecasting-monitoring"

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

    # 2. Retrieve experiment using its run ID
    run = api.run(
        f"{WANDB_PROJECT}/{experiment_id}"
    )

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

    if not isinstance(table_info, dict):
        raise ValueError(
            f"No cross_validation table found for {experiment_id}"
        )

    table_path = table_info.get("path")

    if not table_path:
        raise ValueError(
            "Cross-validation table has no file path."
        )

    # 5. Download table
    with tempfile.TemporaryDirectory() as temp_dir:

        downloaded_file = run.file(table_path).download(
            root=temp_dir,
            replace=True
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


@function_tool
def retrieve_experiment_results(
    experiment_id: str
) -> dict:
    """
    Retrieve experiment metrics, hyperparameters,
    and cross-validation results from W&B.

    Args:
        experiment_id: Unique W&B experiment run ID.

    Returns:
        JSON-compatible dictionary containing experiment
        information and cross-validation results.
    """

    results, cv_results_df = get_experiment_results(
        experiment_id=experiment_id
    )

    # Convert DataFrame into JSON-compatible records
    results["cross_validation"] = json.loads(
        cv_results_df.to_json(orient="records")
    )

    return results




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
    api = wandb.Api()
    run = api.run(f"{WANDB_PROJECT}/{experiment_id}")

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

        client = storage.Client()
        blob = client.bucket(bucket_name).blob(blob_name)

        blob.download_to_filename(str(local_model_path))

        # Deserialize the fitted pipeline
        fitted_pipeline = joblib.load(local_model_path)

    # 5. Return the fitted pipeline
    return fitted_pipeline


#results, cv_df = get_experiment_results(
#    experiment_id="0b09c8cc2c85496186b16c496ac9eac3"
#)

#print(results["metrics"])
#print(cv_df.head())
#print(type(cv_df))