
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
    project_id = "ac215-507918"
    region = "us-central1"
    job_name = "forecasting-training-job"
    allowed_prefix = "gs://training_request_bucket/training-configs/"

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
        check=False,
        capture_output=True,
        text=True,
        timeout=120
    )
    print("STDOUT:", result.stdout)
    print("STDERR:", result.stderr)
    print("Return code:", result.returncode)

    if result.returncode != 0:
        raise RuntimeError(
            f"Cloud Run Job execution failed: {result.stderr}"
        )

    # The exact output shape depends on the gcloud response.
    try:
            execution = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
            raise RuntimeError(
                "Cloud Run returned an unexpected response. "
             "Check whether the execution was created before retrying."
                ) from exc

    execution_name = (
            execution.get("metadata", {}).get("name")
            or execution.get("name")
                )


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

    project_id = "ac215-507918"
    region = "us-central1"

    command = [
        "gcloud",
        "run",
        "jobs",
        "executions",
        "describe",
        execution_name,
        f"--project={project_id}",
        f"--region={region}",
        "--format=json"
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
        timeout=120  ### check maybe
    )

    execution = json.loads(result.stdout)

    # Cloud Run execution completion condition
    conditions = execution.get("status", {}).get(
        "conditions",
        execution.get("conditions", [])
    )

    for condition in conditions:
        if condition.get("type") == "Completed":

            state = condition.get("state")
            legacy_status = condition.get("status")

            if state == "CONDITION_SUCCEEDED" or legacy_status == "True":
                status = "COMPLETED"
            elif state == "CONDITION_FAILED" or legacy_status == "False":
                status = "FAILED"
            else:
                status = "RUNNING"

            return {
                "status": status,
                "execution_name": execution_name,
                "message": condition.get("message")
            }

    return {
        "status": "RUNNING",
        "execution_name": execution_name,
        "message": "Execution has not reported completion."
    }
