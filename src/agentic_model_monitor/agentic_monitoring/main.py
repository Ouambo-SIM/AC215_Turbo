"""Entry point for the real retail monitoring agent.

EverFit.ai runs: the backend sets EVERFIT_JOB_ID only. The agent loads that job's
workspace context (database connection, table, reference model) from the application
database, so credentials never travel through command lines or request bodies.

Without EVERFIT_JOB_ID (developer CLI use) the legacy SUPABASE_URL / SUPABASE_KEY /
REFERENCE_MODEL_URI environment variables are used.
"""
import os
import uuid
from datetime import datetime

from .agent.monitoring_agent import MonitoringAgent
from .agent.tools.tool_registry import MONITORING_TOOLS
from .agent.tools.utilities import GSBucketSync
from .agent.training.sample_preprocessor import CyclicalEncoder  # noqa: F401  needed for trusted serialized model compatibility

DEFAULT_TABLE = "Drift_Dataset"


def _legacy_settings(run_mode, source_incident_id):
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY/SUPABASE_KEY are required")
    return {
        "workspace_id": None,
        "supabase_url": supabase_url,
        "supabase_key": supabase_key,
        "table": os.getenv("EVERFIT_MONITORING_TABLE", DEFAULT_TABLE),
        "reference_model_uri": os.getenv("REFERENCE_MODEL_URI"),
        "model_version": "production_latest",
        "run_mode": run_mode or os.getenv("TURBO_RUN_MODE", "evaluation"),
        "source_incident_id": source_incident_id or os.getenv("TURBO_SOURCE_INCIDENT_ID"),
    }


def _job_settings(job_id):
    from everfit.run_context import load_run_context

    ctx = load_run_context(job_id)
    # This process runs exactly one job, so pointing the process-local variable at the
    # workspace's model is safe and keeps legacy tool fallbacks on the right model.
    os.environ["REFERENCE_MODEL_URI"] = ctx.reference_model_uri
    os.environ["EVERFIT_WORKSPACE_ID"] = ctx.workspace_id      # workspace-scoped agent memory
    return {
        "workspace_id": ctx.workspace_id,
        "supabase_url": ctx.supabase_url,
        "supabase_key": ctx.supabase_key,
        "table": ctx.table,
        "reference_model_uri": ctx.reference_model_uri,
        "model_version": ctx.model_version_id,
        "run_mode": ctx.mode,
        "source_incident_id": ctx.source_incident_id,
    }


def main(run_mode: str | None = None, source_incident_id: str | None = None,
         job_id: str | None = None):
    job_id = job_id or os.getenv("EVERFIT_JOB_ID", "").strip() or None
    settings = _job_settings(job_id) if job_id else _legacy_settings(run_mode, source_incident_id)

    run_mode = settings["run_mode"]
    if run_mode not in ("evaluation", "experiment"):
        raise ValueError("Unknown monitoring run_mode")
    agent = MonitoringAgent(tools=MONITORING_TOOLS, model=os.getenv("MONITORING_MODEL", "gpt-4.1-mini"), max_tool_rounds=int(os.getenv("MONITORING_MAX_TOOL_ROUNDS", "10")))
    # Timestamp + random suffix: unique even when several users start runs together.
    incident_id = datetime.now().strftime("%Y%m%d%H%M%S%f") + uuid.uuid4().hex[:6]
    decision = agent.investigate(
        incident_id=incident_id,
        model_info={"model_name": "retail_forecasting", "model_version": settings["model_version"], "model_family": "lasso"},
        SUPABASE_URL=settings["supabase_url"],
        SUPABASE_KEY=settings["supabase_key"],
        run_mode=run_mode,
        source_incident_id=settings["source_incident_id"],
        table=settings["table"],
        reference_model_uri=settings["reference_model_uri"],
    )
    response = decision.model_dump(mode="json")

    bucket = os.getenv("GCS_BUCKET_NAME") or os.getenv("GS_BUCKET")
    if bucket:
        gcs = GSBucketSync(
            bucket_name=bucket,
            project_ID=os.getenv("ARTIFACTS_PROJECT", os.getenv("GOOGLE_CLOUD_PROJECT", "ac215-507918")),
        )
        prefix = os.getenv("GCS_PREFIX", "agentic_model_monitor/artifacts").strip("/")
        scope = f"workspaces/{settings['workspace_id']}/" if settings["workspace_id"] else ""
        gcs.write_json_to_bucket(response, f"{prefix}/{scope}{incident_id}/agent_decision.json", overwrite=True)

    print(decision.model_dump_json(indent=2), flush=True)
    return response


if __name__ == "__main__":
    main()
