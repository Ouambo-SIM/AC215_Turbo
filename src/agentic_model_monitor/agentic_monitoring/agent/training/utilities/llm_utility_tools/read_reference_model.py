from google.cloud import storage
import joblib
import tempfile
from ....tools.impersonation import impersonate
from sklearn.pipeline import Pipeline
def load_pipeline_from_gcs()->Pipeline:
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
        pipeline = joblib.load(temp_file.name)

    return pipeline 