
import os

from ..schemas.memory_spec import IncidentMemory
from .utilities import GSBucketSync




gcs = GSBucketSync(
        bucket_name=os.environ["GCS_BUCKET_NAME"],
        project_ID="apcpmp215"
            # ,secret_path='secrets',
            # key_file_name=os.environ.get("KEY_FILE_NAME")
    )


def save_memory(memory: IncidentMemory) -> str:
    """Persist incident memory to GCS."""

    bucket_path = (
        f"artifacts/{memory.incident_id}/memory.json"
    )

    gcs_uri = gcs.write_json_to_bucket(
        data=memory.model_dump(mode="json"),
        bucket_path=bucket_path,
        overwrite=True,
    )

    return gcs_uri


def load_memory(incident_id: str) -> IncidentMemory:
    """Load incident memory from GCS."""

    bucket_path = f"artifacts/{incident_id}/memory.json"

    data = gcs.read_json_from_bucket(bucket_path)

    return IncidentMemory.model_validate(data)
