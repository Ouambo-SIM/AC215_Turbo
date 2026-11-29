import os
import sys
from datetime import datetime
from pathlib import Path

from .agent.tools.utilities import GSBucketSync

from .agent.monitoring_agent import MonitoringAgent
from .agent.tools.tool_registry import MONITORING_TOOLS as tools
from .agent.training.sample_preprocessor import CyclicalEncoder


def main():

    SUPABASE_URL= os.environ.get("SUPABASE_URL")
    SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

    if not SUPABASE_URL or not SUPABASE_KEY:
        print("Please provide SUPABASE_URL and SUPABASE_KEY as environment variables.")
        sys.exit(1)
    # 1. Initialize the agent with registered tools
    agent = MonitoringAgent(
        tools=tools,
        model="gpt-4.1-mini",
        max_tool_rounds=10,
    )

    # 2. Define monitoring incident
    incident_id = datetime.now().strftime("%Y%m%d%H%M")

    model_info = {
        "model_name": "retail_forecasting",
        "model_version": "production_latest",
        "model_family": "Give model",
    }

    # 3. Trigger agent investigation
    decision = agent.investigate(
        incident_id=incident_id,
        model_info=model_info,
        SUPABASE_URL=SUPABASE_URL,
        SUPABASE_KEY=SUPABASE_KEY
    )

    # 4. Save final AgentDecision
    
    gcs = GSBucketSync(
        bucket_name=os.environ["GCS_BUCKET_NAME"],
        project_ID="apcpmp215"
            # ,secret_path='secrets',
            # key_file_name=os.environ.get("KEY_FILE_NAME")
    )

    bucket_path = f"artifacts/{incident_id}/decisions/agent_decision.json"

    gcs.write_json_to_bucket(
        data=decision.model_dump(mode="json"),
        bucket_path=bucket_path,
        overwrite=True,
    )
    # 5. Print result
    print(decision.model_dump_json(indent=2))

    return decision.model_dump(mode="json")


if __name__ == "__main__":
    main()