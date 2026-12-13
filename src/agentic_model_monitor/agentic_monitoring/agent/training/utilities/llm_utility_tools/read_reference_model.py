import os
from google.cloud import storage
import joblib
import tempfile
from ....tools.impersonation import impersonate
import sys

from agentic_monitoring.agent.training.sample_preprocessor import (
    CyclicalEncoder
)

def _legacy_cyclical_encoder_compat():
    # Compatibility with legacy models serialized using __main__.CyclicalEncoder.
    from agentic_monitoring.agent.training import sample_preprocessor
    sys.modules.setdefault("sample_preprocessor", sample_preprocessor)
    main_module = sys.modules["__main__"]
    if not hasattr(main_module, "CyclicalEncoder"):
        main_module.CyclicalEncoder = CyclicalEncoder


def load_pipeline_from_gcs(gcs_uri=None):
    """
    Download and load a fitted ML pipeline from GCS (or a local file in offline runs).

    Only trusted models are loaded: the demo reference model or files uploaded by
    trusted presenters. The EverFit.ai backend itself never deserializes models.

    Args:
        gcs_uri: gs://bucket-name/path/to/model.joblib or a local path. Defaults to
            REFERENCE_MODEL_URI.

    Returns:
        The fitted pipeline object.
    """
    gcs_uri = gcs_uri or os.environ["REFERENCE_MODEL_URI"]
    if not gcs_uri.startswith('gs://') and os.path.isfile(gcs_uri):
        _legacy_cyclical_encoder_compat()
        return joblib.load(gcs_uri)
    if not gcs_uri.startswith('gs://') or '/' not in gcs_uri[5:]:
        raise ValueError('REFERENCE_MODEL_URI must be gs://bucket/object')
    # Parse GCS URI
    bucket_name, blob_name = gcs_uri.replace("gs://", "").split("/", 1)

    # Connect to GCS
    client, _ = impersonate(
        os.getenv("TRAINING_SERVICE_ACCOUNT", ""),
        os.environ["TRAINING_PROJECT"],
    )

    # Get bucket object
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_name)

    # Download and deserialize pipeline
    with tempfile.NamedTemporaryFile(suffix=".joblib") as temp_file:
        blob.download_to_filename(temp_file.name)
        _legacy_cyclical_encoder_compat()
        pipeline = joblib.load(temp_file.name)

    return pipeline 