import json
from pathlib import Path

from agents import Agent, Runner

from .schemas.agent_response_spec import AgentResponse
from .schemas.monitoring_context_spec import MonitoringContext
from .tools.raw_data import get_supabase_data

ROOT = Path(__file__).parent


class MonitoringAgent:

    def __init__(
        self,
        tools,
        model: str = "gpt-4.1-mini",
        max_tool_rounds: int = 6,
    ):
        self.model = model
        self.max_tool_rounds = max_tool_rounds

        instructions = (ROOT / "prompts/system_prompt.md").read_text()

        skills = "\n\n".join(
            p.read_text()
            for p in sorted((ROOT / "skills").glob("*.md"))
        )

        self.agent = Agent[MonitoringContext](
            name="Retail Forecast Monitoring Agent",
            model=model,
            instructions=instructions + "\n\n" + skills,
            tools=tools,
            output_type=AgentResponse,  # Changed
        )

    def investigate(
        self,
        incident_id: str,
        model_info: dict,
        SUPABASE_URL,
        SUPABASE_KEY
    ) -> AgentResponse:

        # Load data once
        data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY)

        # Shared context for agent tools
        runtime_context = MonitoringContext(data=data)

        # Information visible to the LLM
        incident_context = {
            "incident_id": incident_id,
            "model_info": model_info
        }

        result = Runner.run_sync(
            self.agent,
            (
                "Investigate this incident. Start with data_profile, "
                "then call other available tools as justified. "
                "Run and evaluate experiments when warranted. "
                "Return a structured AgentResponse.\n"
                + json.dumps(incident_context, default=str)
            ),
            context=runtime_context,  # Changed
            max_turns=self.max_tool_rounds + 2,
        )

        response: AgentResponse = result.final_output #final_ouput is SDK field
        return response