from google.cloud import storage
import joblib
import tempfile
from ....tools.impersonation import impersonate
import sys

from agentic_monitoring.agent.training.sample_preprocessor import (
    CyclicalEncoder
)

def load_pipeline_from_gcs():
    """
    Download and load a fitted ML pipeline from GCS.

    Args:
        gcs_uri: GCS URI (gs://bucket-name/path/to/model.joblib)

    Returns:
        The fitted pipeline object.
    """
    gcs_uri= 'gs://training_request_bucket/reference_model/model.pkl'
    # Parse GCS URI
    bucket_name, blob_name = gcs_uri.replace("gs://", "").split("/", 1)

    # Connect to GCS
    client, _ = impersonate("training-runner@ac215-507918.iam.gserviceaccount.com",'ac215-507918')

    # Get bucket object
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_name)

    # Download and deserialize pipeline
    with tempfile.NamedTemporaryFile(suffix=".joblib") as temp_file:
        blob.download_to_filename(temp_file.name)
        # Compatibility with legacy models serialized using
        # __main__.CyclicalEncoder.

        main_module = sys.modules["__main__"]

        if not hasattr(main_module, "CyclicalEncoder"):
            main_module.CyclicalEncoder = CyclicalEncoder

        pipeline = joblib.load(temp_file.name)

    return pipeline 