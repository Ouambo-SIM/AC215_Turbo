
import asyncio
import json
import os
import subprocess

from agents import function_tool


def execute_training_job(config_uri: str) -> dict:
    """
    Submit a Cloud Run training job using a configuration in GCS.

    This function submits the job but does not wait for
    model training to finish.
    """
                                                ##########remind yoseph and carlita to set these environment variables
                                                #    when running the training tool , and the agent's service account will need the 
                                                #          following permission set in the job on my account :  roles/run.jobsExecutorWithOverrides
    project_id = os.environ["GCP_PROJECT_ID"]  #ac215-507918
    region = os.environ["GCP_REGION"]  # "us-central1"
    job_name = os.environ["TRAINING_JOB_NAME"]  # "forecasting-training-job"
    allowed_prefix = os.environ["TRAINING_CONFIG_PREFIX"]  #gs://training_request_bucket

    # Only allow configurations from our approved GCS location
    if not config_uri.startswith(allowed_prefix):
        raise ValueError(
            "Configuration URI is outside the allowed GCS prefix"
        )

    if not config_uri.endswith(".json"):
        raise ValueError("Training configuration must be JSON")

    command = [
        "gcloud",
        "run",
        "jobs",
        "execute",
        job_name,
        f"--project={project_id}",
        f"--region={region}",
        f"--update-env-vars=TRAINING_CONFIG_URI={config_uri}",
        "--async",
        "--format=json"
    ]

    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=120
    )

    # The exact output shape depends on the gcloud response.
    try:
        execution = json.loads(result.stdout)
    except json.JSONDecodeError:
        execution = {"cli_output": result.stdout.strip()}

    return {
        "status": "submitted",
        "config_uri": config_uri,
        "job_name": job_name,
        "execution": execution
    }


@function_tool
async def submit_training_job(config_uri: str) -> dict:
    """
    Submit a configured forecasting training job to Cloud Run.

    Args:
        config_uri: GCS URI of an approved training
                    configuration JSON file.
    """

    return await asyncio.to_thread(
        execute_training_job,
        config_uri
    )



