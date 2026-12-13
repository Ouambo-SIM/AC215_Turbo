import joblib
import tempfile
from pathlib import Path
from .utilities import GSBucketSync
import os

def save_result(experiment_id, incident_id, result):
    gcs = GSBucketSync(
            bucket_name=os.environ["GCS_BUCKET_NAME"],
            project_ID=os.environ["ARTIFACTS_PROJECT"]
                # ,secret_path='secrets',
                # key_file_name=os.environ.get("KEY_FILE_NAME")
        )

    bucket_path = (
        f"artifacts/{incident_id}/{experiment_id}/"
        "training_result.joblib"
    )

    # Temporary local storage (automatically cleaned up)
    with tempfile.TemporaryDirectory() as tmp:
        local_path = Path(tmp) / "training_result.joblib"

        # Serialize result
        joblib.dump(result, local_path)

        # Upload to GCS
        gcs_uri = gcs.write_text_to_bucket(
            local_file_path=str(local_path),
            bucket_path=bucket_path,
        )

    return gcs_uri