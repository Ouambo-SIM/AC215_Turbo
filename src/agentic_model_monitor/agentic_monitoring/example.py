"""Run from project root: python example.py"""
import os
import pandas as pd
from agent import MonitoringAgent, make_monitoring_tools, latest_model_artifact

# Replace with your Supabase-transformed DataFrame and reference snapshot.
current_df = pd.DataFrame({
    "lag_1": [120, 115, 140],
    "lag_7": [110, 112, 125],
    "price": [10.0, 10.5, 9.5],
    "promotion": [0, 1, 1],
})
reference_df = pd.DataFrame({
    "lag_1": [105, 110, 108],
    "lag_7": [100, 102, 101],
    "price": [10.0, 10.0, 10.0],
    "promotion": [0, 0, 1],
})

# Replace with your existing statistical drift detection function.
def existing_drift_detector(reference, current):
    return {"status": "placeholder", "message": "Connect existing drift detector here"}

model_info = latest_model_artifact(os.environ["WANDB_MODEL_ARTIFACT"])
tools = make_monitoring_tools(current_df, reference_df, existing_drift_detector)
agent = MonitoringAgent(tools)
decision = agent.investigate(
    incident_id="INC-001",
    model_info=model_info,
    approved_feature_sets=["baseline_v1", "lags_rolling_promo_v2"],
    approved_model_families=["linear_regression", "ridge"],
)
print(decision.model_dump_json(indent=2))
