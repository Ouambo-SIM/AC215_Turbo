import time
import pandas as pd

from .upload_config import upload_training_config
from .upload_data import upload_training_data
from .retrieve_experiment import get_experiment_results
from ...orchestration.training_request import get_training_job_status, execute_training_job
from ....schemas.training_config import TrainingJobConfig


def submit_experiment(
    experiment_id: str,
    data: pd.DataFrame,
    training_config: dict
) -> dict:
    """
    Upload data and configuration, then submit Cloud Run training.

    Returns submission details without waiting for training.
    """

    # 1. Upload training dataset
    data_uri = upload_training_data(
        experiment_id=experiment_id,
        dataframe=data
    )

    # 2. Complete the configuration
    # RunConfig already has experiment_id. Expanding it alongside an explicit
    # experiment_id raised TypeError: multiple values for keyword argument.
    payload = training_config.model_dump() if hasattr(training_config, "model_dump") else dict(training_config)
    payload.update(experiment_id=experiment_id, data_uri=data_uri)
    config = TrainingJobConfig(**payload).model_dump()

    # 3. Upload the configuration
    config_uri = upload_training_config(
        experiment_id=experiment_id,
        config=config
    )

    # 4. Submit the Cloud Run Job
    execution = execute_training_job(config_uri)

    return {
        "experiment_id": experiment_id,
        "status": "SUBMITTED",
        "data_uri": data_uri,
        "config_uri": config_uri,
        "execution": execution
    }



def check_experiment(
    experiment_id: str,
    execution_name: str
) -> dict:
    """
    Check remote training and retrieve results when complete.

    Does not block while training is running.
    """

    job = get_training_job_status(execution_name)

    if job["status"] == "RUNNING":
        return {
            "experiment_id": experiment_id,
            "status": "IN_PROGRESS"
        }

    if job["status"] == "FAILED":
        return {
            "experiment_id": experiment_id,
            "status": "FAILED",
            "message": job.get("message")
        }

    if job["status"] != "COMPLETED":
        raise RuntimeError(
            f"Unexpected Cloud Run status: {job['status']}"
        )


    # Cloud Run has completed successfully.
    results, cv_df = get_experiment_results(experiment_id)

    if results["state"] != "finished":
        return {
            "experiment_id": experiment_id,
            "status": "RESULTS_PENDING"
        }

    model_uri = results.get("model_gcs_uri")

    metrics = results.get("metrics", {})

    required_metrics = (
        "train_rmse",
        "best_cv_rmse",
        "best_test_rmse"
    )

    if (
        not model_uri
        or cv_df is None
        or any(metrics.get(k) is None for k in required_metrics)
    ):
        return {
            "experiment_id": experiment_id,
            "status": "RESULTS_PENDING",
            "message": "W&B results are not yet complete."
        }

    if not model_uri:
        return {
            "experiment_id": experiment_id,
            "status": "RESULTS_PENDING",
            "message": "Model URI not yet available in W&B"
        }

    return {
        "experiment_id": experiment_id,
        "status": "COMPLETED",
        "metrics": results["metrics"],
        "hyperparameters": results["hyperparameters"],
        "cv_results": cv_df,
        "model_gcs_uri": model_uri
    }



def wait_for_experiment(
    experiment_id: str,
    execution_name: str,
    poll_interval: int = 15,
    timeout: int = 1800
) -> dict:
    """
    Wait for Cloud Run training to finish.

    Polls periodically rather than continuously.
    Raises TimeoutError if training takes too long.
    """

    start_time = time.monotonic()

    while True:

        result = check_experiment(
            experiment_id=experiment_id,
            execution_name=execution_name
        )

        status = result["status"]

        print(
                f"[{experiment_id}] Cloud Run/W&B status: {status}",
                        flush=True
                        )

        if status == "COMPLETED":
            return result

        if status == "FAILED":
            raise RuntimeError(
                f"Training failed: {result.get('message')}"
            )

        elapsed = time.monotonic() - start_time

        if elapsed >= timeout:
            raise TimeoutError(
                f"Training {experiment_id} did not "
                f"finish within {timeout} seconds"
            )

        time.sleep(
            min(poll_interval, timeout - elapsed)
        )




