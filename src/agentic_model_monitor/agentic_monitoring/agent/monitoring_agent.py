import json
from pathlib import Path
from .training.utilities.llm_utility_tools.read_reference_model import load_pipeline_from_gcs
from agents import Agent, Runner,AgentOutputSchema
from .training.sample_preprocessor import CyclicalEncoder
from .schemas.agent_response_spec import AgentResponse
from .schemas.monitoring_context_spec import MonitoringContext
from .tools.raw_data import get_supabase_data
from .schemas.memory_spec import IncidentMemory
from agents.items import ToolCallItem, ToolCallOutputItem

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
            output_type= AgentOutputSchema(
        AgentResponse,
        strict_json_schema=False
    ),  # Changed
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
        #load reference model:
        baseline = load_pipeline_from_gcs()
        # print(list(baseline.feature_names_in_))
        runtime_context = MonitoringContext(data=data, incident=incident_id,reference_model=baseline,
                                            memory=IncidentMemory(
                                            incident_id=incident_id,
                                            model_version="production_latest",
                                        ))
        # Information visible to the LLM
        incident_context = {
            "incident_id": incident_id,
            "model_info": model_info
        }
 
        memory_snapshot = runtime_context.memory.model_dump_json(indent=2)
#         from ..agent.tools.run_experiment import run_experiment
#         print("run experiemnt param ==")
#         print(
#             json.dumps(
#                 run_experiment.params_json_schema,
#                 indent=2
#             )
# )
        result = Runner.run_sync(
            self.agent,
            (
                "Investigate this incident. Start with data_profile, "
                "then call other available tools as justified. "
                "Run and evaluate experiments when warranted. "
                "Return a structured AgentResponse.\n"
                + json.dumps(incident_context, default=str)
                + "\n\nMemory snapshot:\n" 
                + memory_snapshot
            ),
            context=runtime_context,
            max_turns=self.max_tool_rounds + 2,
        )


        #repport tool calls.
        for item in result.new_items:

            if isinstance(item, ToolCallItem):
                print("TOOL CALL:")
                print(item.raw_item)

            elif isinstance(item, ToolCallOutputItem):
                print("TOOL OUTPUT:")
                # print(item.output)


        response: AgentResponse = result.final_output #final_ouput is SDK field
        return response