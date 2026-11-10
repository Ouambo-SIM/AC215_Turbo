from uuid import uuid4

from ..schemas.monitoring_context_spec import MonitoringContext
from agents import function_tool,RunContextWrapper
from pathlib import Path
import joblib
from ..schemas.experiment_spec import ExperimentSpec, HyperparameterSearch
import pandas as pd
from .trainer import train_regression
from datetime import datetime
def save_result(experiment_id, result):
    ROOT = Path(__file__).parent
    path = ROOT / "artifacts" / experiment_id
    path.mkdir(parents=True, exist_ok=True)

    joblib.dump(result, path / "training_result.joblib")

    return str(path)

# @function_tool
# def run_experiment(config: ExperimentConfig) -> dict:
#     """Launch an approved model training experiment."""

#     validated_config = validate_experiment_config(config)

#     return submit_cloud_run_job(
#         validated_config.model_dump()
#     )


def run_experiment(
    ctx: RunContextWrapper[MonitoringContext],
    spec: ExperimentSpec
) -> dict:
    """Execute a controlled regression experiment using an approved ExperimentSpec.

Use this tool when model degradation or drift analysis provides sufficient
evidence to justify retraining, feature engineering, or regularization.

The tool performs time-series cross-validation, evaluates model performance
using MAE, WAPE, and bias, and selects the best hyperparameters.

The complete TrainingResult, including the fitted model pipeline, preprocessing
components, validation results, and feature configuration, is retained by the
harness for persistence and further evaluation.

Returns only the experiment ID, validation metrics, selected hyperparameters,
and artifact reference to the agent.

Do not interpret experiment execution as successful model improvement.
Compare the measured results against the production baseline before
recommending deployment.
"""
    # validated_config = validate_experiment_config(spec)
   
    timestamp = datetime.now().strftime("%Y%m%d%H%M")
    print(timestamp)
    # Generate a unique ID for this experiment
    experiment_id = f"{timestamp}_{uuid4().hex[:12]}"

    # Execute training
    result = train_regression(spec, ctx.context.data)

    # Persist to disk
    print(f"Saving experiment result to artifacts/{experiment_id}/training_result.joblib")
    artifact_path = save_result(experiment_id, result)

    # Also keep in memory for this run
    ctx.context.training_results[experiment_id] = result

    # Return only summary to LLM
    return {
        "experiment_id": experiment_id,
        "artifact_path": artifact_path,
        "metrics": result.metrics
    }

import sys
if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            spec = ExperimentSpec(
                experiment_type="same_model_retraining",
                hypothesis=(
                    "Retraining the production linear regression model using "
                    "recent sales data will reduce MAE and WAPE."
                ),
                baseline_model="production_v1",
                model_family="linear_regression",
                features=[
                    'wday', 'month', 'event_name_1', 'event_type_1', 'event_name_2',
                    'event_type_2', 'sell_price', 'day_of_month', 
                    'sell_price_lag1', 'Sales_Quantity_lag1', 'sell_price_lag2',
                    'Sales_Quantity_lag2'
                ],
                removed_features=[],
                added_lags=[],
                transformations=[],
                training_window_days=365,
                validation_strategy="rolling_origin",
                forecast_horizon_days=1,
                hyperparameter_search=HyperparameterSearch(alpha=[]),
                max_trials=1,
                evidence_refs=["model_degradation_001"]
            )
            ctx = RunContextWrapper(
                context=MonitoringContext(data=pd.DataFrame())
            )
            result = run_experiment(ctx, spec)
            print("Experiment result:", result)

run_experiment = function_tool(run_experiment)