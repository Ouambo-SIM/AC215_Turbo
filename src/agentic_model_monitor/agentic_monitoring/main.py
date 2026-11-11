import os
import sys
from datetime import datetime
from pathlib import Path

from .agent.monitoring_agent import MonitoringAgent
from .agent.tools.tool_registry import MONITORING_TOOLS as tools


def main():

    SUPABASE_URL= os.environ.get("SUPABASE_URL")
    SUPABASE_KEY= os.environ.get("SUPABASE_KEY")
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
        "model_family": "linear_regression",
    }

    # 3. Trigger agent investigation
    decision = agent.investigate(
        incident_id=incident_id,
        model_info=model_info,
        SUPABASE_URL=SUPABASE_URL,
        SUPABASE_KEY=SUPABASE_KEY
    )

    # 4. Save final AgentDecision
    output_dir = Path("artifacts") / incident_id
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "agent_decision.json"

    output_path.write_text(
        decision.model_dump_json(indent=2),
        encoding="utf-8",
    )

    # 5. Print result
    print(decision.model_dump_json(indent=2))

    return decision


if __name__ == "__main__":
    main()