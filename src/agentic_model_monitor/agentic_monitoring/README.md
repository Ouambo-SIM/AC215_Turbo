# Retail forecasting monitoring agent — OpenAI Agents SDK

This replaces the manual Responses API tool loop with `Agent`, `Runner.run_sync`,
`@function_tool`, and `output_type=AgentDecision`.

## Install and run

```bash
pip install -r requirements.txt
export OPENAI_API_KEY="..."
export WANDB_API_KEY="..."
export WANDB_MODEL_ARTIFACT="entity/project/model-name:latest"
python example.py
```

## Interfaces

- `agent/monitoring_agent.py`: creates the SDK Agent and runs investigation.
- `agent/monitoring_tools.py`: creates SDK function tools bound to pandas DataFrames.
- `agent/model_registry.py`: looks up the latest W&B model artifact metadata.
- `agent/schemas/agent_decision.py`: structured output for the future Harness.
- `agent/prompts/` and `agent/skills/`: instructions retained from the original project.

`detect_data_drift` is registered only if both reference data and your existing
`drift_fn` are supplied. `evaluate_performance` is registered only if you supply
`performance_fn`, which must use aligned actuals/predictions. `search_incidents`
is optional. The example's drift function is a placeholder, not a working detector.

The SDK manages tool calling and output parsing. The Harness must independently
validate evidence, experiment settings, and approval policy. No training or
production deployment occurs in this package.
