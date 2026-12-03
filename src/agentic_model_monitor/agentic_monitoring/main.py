"""Entry point for the real retail monitoring agent."""
import os
import sys
from datetime import datetime

from .agent.monitoring_agent import MonitoringAgent
from .agent.tools.tool_registry import MONITORING_TOOLS
from .agent.tools.utilities import GSBucketSync
from .agent.training.sample_preprocessor import CyclicalEncoder  # needed for trusted serialized model compatibility


def main(run_mode: str | None = None, source_incident_id: str | None = None):
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY/SUPABASE_KEY are required")

    run_mode = run_mode or os.getenv("TURBO_RUN_MODE", "evaluation")
    if run_mode not in ("evaluation", "experiment"):
        raise ValueError("Unknown monitoring run_mode")
    source_incident_id = source_incident_id or os.getenv("TURBO_SOURCE_INCIDENT_ID")
    agent = MonitoringAgent(tools=MONITORING_TOOLS, model=os.getenv("MONITORING_MODEL", "gpt-4.1-mini"), max_tool_rounds=int(os.getenv("MONITORING_MAX_TOOL_ROUNDS", "10")))
    incident_id = datetime.now().strftime("%Y%m%d%H%M%S%f")
    decision = agent.investigate(
        incident_id=incident_id,
        model_info={"model_name": "retail_forecasting", "model_version": "production_latest", "model_family": "lasso"},
        SUPABASE_URL=supabase_url,
        SUPABASE_KEY=supabase_key,
        run_mode=run_mode,
        source_incident_id=source_incident_id,
    )
    response = decision.model_dump(mode="json")

    bucket = os.getenv("GCS_BUCKET_NAME") or os.getenv("GS_BUCKET")
    if bucket:
        gcs = GSBucketSync(
            bucket_name=bucket,
            project_ID=os.getenv("ARTIFACTS_PROJECT", os.getenv("GOOGLE_CLOUD_PROJECT", "ac215-507918")),
        )
        prefix = os.getenv("GCS_PREFIX", "agentic_model_monitor/artifacts").strip("/")
        gcs.write_json_to_bucket(response, f"{prefix}/{incident_id}/agent_decision.json", overwrite=True)

    print(decision.model_dump_json(indent=2), flush=True)
    return response


if __name__ == "__main__":
    main()
