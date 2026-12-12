"""The context of one agent run, loaded from the application database by job id.

The backend never passes database credentials on a command line, in a request body or
through Cloud Run execution overrides: the agent process receives only EVERFIT_JOB_ID and
loads (and decrypts) its own workspace's connection here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .security import decrypt_secret
from .store import Store, get_store


class RunContextError(RuntimeError):
    pass


@dataclass(frozen=True)
class RunContext:
    job_id: str
    workspace_id: str
    mode: str
    source_incident_id: str | None
    supabase_url: str
    table: str
    reference_model_uri: str
    model_version_id: str
    supabase_key: str = field(repr=False)


def load_run_context(job_id: str, store: Store | None = None,
                     encryption_key: str | None = None) -> RunContext:
    store = store or get_store()
    job = store.get_job_unscoped(job_id)
    if job is None:
        raise RunContextError("Unknown job.")
    workspace = store.get_workspace(job["workspace_id"])
    if not workspace or not workspace.get("db_key_ciphertext"):
        raise RunContextError("The workspace has no database connection.")
    model_id = job.get("model_version_id") or workspace.get("production_model_id")
    model = store.get_model_version(workspace["id"], model_id)
    if model is None:
        raise RunContextError("The workspace has no reference model.")
    key = decrypt_secret(workspace["db_key_ciphertext"],
                         encryption_key or os.getenv("EVERFIT_ENCRYPTION_KEY", ""))
    return RunContext(
        job_id=job["id"],
        workspace_id=workspace["id"],
        mode=job["kind"],
        source_incident_id=job.get("source_incident_id"),
        supabase_url=workspace["db_url"],
        table=workspace["db_table"],
        reference_model_uri=model["uri"],
        model_version_id=model["id"],
        supabase_key=key,
    )
