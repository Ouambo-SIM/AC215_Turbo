"""OpenAI Agents SDK monitoring agent; no manual Responses tool loop."""
import json
from pathlib import Path
from agents import Agent, Runner
from .schemas import AgentDecision

ROOT = Path(__file__).parent


class MonitoringAgent:
    def __init__(self, tools, model: str = "gpt-4.1-mini", max_tool_rounds: int = 6):
        self.model = model
        self.max_tool_rounds = max_tool_rounds
        instructions = (ROOT / "prompts/system_prompt.md").read_text()
        skills = "\n\n".join(p.read_text() for p in sorted((ROOT / "skills").glob("*.md")))
        self.agent = Agent(
            name="Retail Forecast Monitoring Agent",
            model=model,
            instructions=instructions + "\n\n" + skills,
            tools=tools,
            output_type=AgentDecision,
        )

    def investigate(self, incident_id: str, model_info: dict,
                    approved_feature_sets: list[str],
                    approved_model_families: list[str]) -> AgentDecision:
        context = {
            "incident_id": incident_id,
            "model_info": model_info,
            "approved_feature_sets": approved_feature_sets,
            "approved_model_families": approved_model_families,
        }
        result = Runner.run_sync(
            self.agent,
            "Investigate this incident. Start with data_profile, then call other "
            "available tools as justified. Return a structured AgentDecision.\n"
            + json.dumps(context, default=str),
            max_turns=self.max_tool_rounds + 2,
        )
        decision = result.final_output
        if decision.decision == "RUN_EXPERIMENT" and decision.experiment is None:
            raise ValueError("RUN_EXPERIMENT requires an experiment specification")
        return decision
