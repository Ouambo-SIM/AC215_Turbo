
import os

from ..schemas.memory_spec import IncidentMemory
from .utilities import GSBucketSync




gcs = GSBucketSync(
        bucket_name=os.environ["GCS_BUCKET_NAME"],
        project_ID=os.environ["ARTIFACTS_PROJECT"]
            # ,secret_path='secrets',
            # key_file_name=os.environ.get("KEY_FILE_NAME")
    )


def _scope() -> str:
    """workspaces/<id>/ for EverFit.ai runs (one process per job), empty for CLI runs."""
    workspace = os.getenv("EVERFIT_WORKSPACE_ID", "").strip()
    if workspace and all(c.isalnum() or c in "-_" for c in workspace):
        return f"workspaces/{workspace}/"
    return ""


def save_memory(memory: IncidentMemory) -> str:
    """Persist incident memory to GCS."""

    bucket_path = (
        f"artifacts/{_scope()}{memory.incident_id}/memory.json"
    )

    gcs_uri = gcs.write_json_to_bucket(
        data=memory.model_dump(mode="json"),
        bucket_path=bucket_path,
        overwrite=True,
    )

    return gcs_uri


def load_memory(incident_id: str) -> IncidentMemory:
    """Load incident memory from GCS."""

    bucket_path = f"artifacts/{_scope()}{incident_id}/memory.json"

    data = gcs.read_json_from_bucket(bucket_path)

    return IncidentMemory.model_validate(data)
