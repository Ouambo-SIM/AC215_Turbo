import os
import json
from google.cloud import storage
from ....tools.impersonation import impersonate


def upload_training_config(experiment_id: str, config: dict) -> str:
    """
    Upload a training configuration to Google Cloud Storage.

    Args:
        experiment_id: Unique identifier for the training experiment.
        config: Dictionary containing the training configuration.

    Returns:
        GCS URI of the uploaded JSON configuration.
    """

    if config.get("experiment_id") != experiment_id:
        raise ValueError(
        "Configuration experiment_id does not match the requested experiment"
            )

    bucket_name = os.environ["TRAINING_BUCKET"]
    blob_name = f"training-configs/{experiment_id}.json"

    # Initialize GCS client
    client, _ = impersonate(os.getenv("TRAINING_SERVICE_ACCOUNT", ""),os.environ["TRAINING_PROJECT"])

    # Reference the bucket and destination object
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_name)

    # Convert configuration dictionary to JSON
    config_json = json.dumps(config, indent=2)

    # Upload configuration
    blob.upload_from_string(
        config_json,
        content_type="application/json"
    )

    return f"gs://{bucket_name}/{blob_name}"