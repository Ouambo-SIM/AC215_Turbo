import os

from google.cloud import run_v2
from ...tools.impersonation import impersonate


def execute_training_job(config_uri: str) -> dict:
    """
    Submit a Cloud Run training job using a configuration in GCS.

    This function submits the job but does not wait for
    model training to finish.
    """

    # Required: configure the
    # environment variables and grant the agent service account
    # roles/run.jobsExecutorWithOverrides on the training job.

    project_id = os.environ["TRAINING_PROJECT"]
    region = os.getenv("TRAINING_REGION", "us-central1")
    job_name = os.getenv("TRAINING_JOB", "forecasting-training-job")
    allowed_prefix = f"gs://{os.environ['TRAINING_BUCKET']}/training-configs/"

    # Only allow configurations from our approved GCS location
    if not config_uri.startswith(allowed_prefix):
        raise ValueError(
            "Configuration URI is outside the allowed GCS prefix"
        )

    if not config_uri.endswith(".json"):
        raise ValueError("Training configuration must be JSON")

    _,credentials = impersonate(
        os.getenv("TRAINING_SERVICE_ACCOUNT", ""),project_id
    )

    client = run_v2.JobsClient(credentials=credentials)

    full_job_name = (
        f"projects/{project_id}/locations/{region}/jobs/{job_name}"
    )

    request = run_v2.RunJobRequest(
        name=full_job_name,
        overrides=run_v2.RunJobRequest.Overrides(
            container_overrides=[
                run_v2.RunJobRequest.Overrides.ContainerOverride(
                    env=[
                        run_v2.EnvVar(
                            name="TRAINING_CONFIG_URI",
                            value=config_uri
                        )
                    ]
                )
            ]
        )
    )

    # Submit asynchronously; do not wait for training completion.
    operation = client.run_job(request=request, timeout=120)

    # Cloud Run provides execution information in operation metadata.
    metadata = operation.metadata
    execution = (
        run_v2.Execution.to_dict(metadata)
        if metadata is not None
        else {}
    )

    execution_name = execution.get("name")

    if not execution_name:
        raise RuntimeError(
            "Cloud Run did not return an execution name. "
            "Check existing executions before resubmitting."
        )

    execution_name = execution_name.rsplit("/", 1)[-1]

    return {
        "status": "submitted",
        "config_uri": config_uri,
        "job_name": job_name,
        "execution": execution,
        "execution_name": execution_name
    }


def get_training_job_status(execution_name: str) -> dict:
    """
    Check the status of a specific Cloud Run execution.

    Returns:
        status: RUNNING, COMPLETED, or FAILED
        execution_name: Cloud Run execution identifier
        message: Optional status information
    """

    project_id = os.environ["TRAINING_PROJECT"]
    region = os.getenv("TRAINING_REGION", "us-central1")
    job_name = os.getenv("TRAINING_JOB", "forecasting-training-job")

    _,credentials = impersonate(
        os.getenv("TRAINING_SERVICE_ACCOUNT", ""),project_id
    )

    client = run_v2.ExecutionsClient(
        credentials=credentials,
        transport="rest"
    )

    full_execution_name = (
        f"projects/{project_id}/locations/{region}/jobs/"
        f"{job_name}/executions/{execution_name}"
    )

    execution = client.get_execution(
        name=full_execution_name,
        timeout=120
    )

    # Check Cloud Run execution completion condition
    for condition in execution.conditions:
        if condition.type_ == "Completed":

            if condition.state == run_v2.Condition.State.CONDITION_SUCCEEDED:
                status = "COMPLETED"

            elif condition.state == run_v2.Condition.State.CONDITION_FAILED:
                status = "FAILED"

            else:
                status = "RUNNING"

            return {
                "status": status,
                "execution_name": execution_name,
                "message": condition.message or None
            }

    return {
        "status": "RUNNING",
        "execution_name": execution_name,
        "message": "Execution has not reported completion."
    }