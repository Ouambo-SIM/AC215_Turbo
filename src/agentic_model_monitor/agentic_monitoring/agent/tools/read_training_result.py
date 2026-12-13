
import os
import joblib
import tempfile
from pathlib import Path
from google.api_core.exceptions import NotFound

from ..schemas.training_result_spec import TrainingResult
from .utilities import GSBucketSync


def _get_gcs_client():
    """Initialize GCS only when an artifact is requested."""
    bucket_name = os.environ["GCS_BUCKET_NAME"]
    return GSBucketSync(
        bucket_name=bucket_name,
        project_ID=os.environ["ARTIFACTS_PROJECT"],
    )


def load_experiment_results(
    experiment_id: str,
    incident_id: str = None,
) -> TrainingResult | None:
    """Load experiment results from Google Cloud Storage."""

    folder = f"{incident_id}/" if incident_id else ""

    bucket_path = (
        f"artifacts/{folder}{experiment_id}/"
        "training_result.joblib"
    )

    print(f"Loading experiment results from: {bucket_path}")

    try:
        gcs = _get_gcs_client()
        with tempfile.TemporaryDirectory() as tmp:
            local_path = Path(tmp) / "training_result.joblib"

            # Download artifact from GCS
            gcs.read_from_bucket(
                bucket_path=bucket_path,
                local_file_path=str(local_path),
            )

            # Deserialize before temporary file is deleted
            result = joblib.load(local_path)

        return result

    except NotFound:
        print(
            f"Experiment results not found for ID: {experiment_id}"
        )
        return None
