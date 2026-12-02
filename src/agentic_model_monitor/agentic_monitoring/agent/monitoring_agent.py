import json
from pathlib import Path
from .training.utilities.llm_utility_tools.read_reference_model import load_pipeline_from_gcs

from agents import Agent, Runner,AgentOutputSchema

from .schemas.agent_response_spec import (
    AgentResponse,
    AgentNarrative,
)

from .response_builder import build_agent_response
from .schemas.monitoring_context_spec import MonitoringContext
from .tools.raw_data import get_supabase_data
from .schemas.memory_spec import IncidentMemory

from pydantic import ValidationError
from agents.exceptions import ModelBehaviorError



ROOT = Path(__file__).parent

class DebugAgentOutputSchema(AgentOutputSchema):

        def validate_json(self, json_str: str):

            try:
                return super().validate_json(json_str)

            except ModelBehaviorError:

                print("RAW FINAL RESPONSE:", flush=True)
                print(json_str, flush=True)

                print(
                    "\n===== FINAL OUTPUT VALIDATION FAILED =====",
                    flush=True
                )

                try:
                    AgentNarrative.model_validate_json(json_str)

                except ValidationError as e:
                    for error in e.errors(include_input=False):
                        print(
                            error["loc"],
                            error["msg"],
                            flush=True
                        )

                print("==========================================\n")

                raise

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
            output_type= AgentNarrative,
        )

    def investigate(
        self,
        incident_id: str,
        model_info: dict,
        SUPABASE_URL,
        SUPABASE_KEY,
        run_mode: str = "evaluation",
        source_incident_id: str | None = None,
    ) -> AgentResponse:

        # Load data once
        data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY, p=128, include_all_lags=True)
        # Shared context for agent tools
        baseline = load_pipeline_from_gcs()
        if baseline is None:
            raise RuntimeError("Production reference model could not be loaded")
        runtime_context = MonitoringContext(data=data, incident=incident_id,
                                            reference_model=baseline,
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
        if run_mode == "experiment":
            stage_prompt = (
                "The user explicitly requested an experiment after an earlier evaluation "
                f"(incident {source_incident_id or 'not supplied'}). "
                "Investigate the available data, then plan and call run_experiment "
                "and evaluate_experiment if a safe valid experiment is possible. "
                "Report any unavailable training service or failed run truthfully. "
                "Never invent metrics, artifacts, or a successful training result. "
            )
        else:
            stage_prompt = (
                "This is the initial evaluation stage. Profile the data and evaluate drift; "
                "recommend an experiment if warranted, but do not start training yet. "
            )

        result = Runner.run_sync(
            self.agent,
            (
                stage_prompt + "Investigate this incident. Start with data_profile, "
                "then call other available tools as justified. "
                "Follow the stage-specific instructions above. "
                "Return a structured AgentNarrative. "
                "Python will assemble the experiment results.\n"
                + json.dumps(incident_context, default=str)
                + "\n\nMemory snapshot:\n" 
                + memory_snapshot
            ),
            context=runtime_context,
            max_turns=self.max_tool_rounds + 2,
        )

        narrative: AgentNarrative = result.final_output

        print("LLM narrative generated successfully", flush=True)

        print(
            "Training results:",
            list(runtime_context.training_results.keys()),
            flush=True
        )

        print(
            "Experiment specifications:",
            list(runtime_context.experiment_specs.keys()),
            flush=True
        )

        print(
            "Evaluation results:",
            list(runtime_context.evaluation_results.keys()),
            flush=True
        )

        response = build_agent_response(
            narrative=narrative,
            context=runtime_context,
        )

        print("Hybrid AgentResponse constructed successfully", flush=True)

        return response