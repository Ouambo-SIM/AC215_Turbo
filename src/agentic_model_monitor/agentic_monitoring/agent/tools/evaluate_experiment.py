from ..schemas.monitoring_context_spec import MonitoringContext
from .raw_data import get_supabase_data
from agents import function_tool,RunContextWrapper
import joblib
from pathlib import Path
from ..schemas.training_result_spec import TrainingResult
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error,mean_squared_error
from .inference import predict_regression
from .read_training_result import load_experiment_results
from ..training.utilities.llm_utility_tools.retrieve_experiment import load_experiment_model
from ..training.utilities.llm_utility_tools.read_reference_model import load_pipeline_from_gcs
from ..schemas.memory_spec import IncidentMemory  
      ####################################################commented out to facilitate integration
# def compare_models(
#     baseline: TrainingResult,
#     candidate: TrainingResult,
#     data: pd.DataFrame,
# ) -> dict:
#     """Compare baseline and candidate on identical evaluation data."""

#     actual = data["sales_quantity"].to_numpy()

#     # Use each model's own feature configuration
#     baseline_predictions = predict_regression(baseline, data)["prediction"].to_numpy()
#     candidate_predictions = predict_regression(candidate, data)["prediction"].to_numpy()

#     def evaluate(predictions):
#         error = actual - predictions

#         return {
#             "mae": float(mean_absolute_error(actual, predictions)),
#             "wape": float(
#                 np.sum(np.abs(error)) / np.sum(np.abs(actual))
#             ) if np.sum(np.abs(actual)) else np.nan,
#             "bias": float(np.mean(error)),
#         }

#     baseline_metrics = evaluate(baseline_predictions)
#     candidate_metrics = evaluate(candidate_predictions)
    
#     improvement = {
#         metric: (
#             (baseline_metrics[metric] - candidate_metrics[metric])
#             / baseline_metrics[metric] * 100
#             if baseline_metrics[metric] != 0
#             else np.nan
#         )
#         for metric in ("mae", "wape")
#     }

#     return {
#         "baseline": baseline_metrics,
#         "candidate": candidate_metrics,
#         "improvement_pct": improvement
#         # "candidate_better": (
#         #     candidate_metrics["mae"] < baseline_metrics["mae"]
#         #     and candidate_metrics["wape"] < baseline_metrics["wape"]
#         # ),
#     }



############################################### These work well with the training integration
def compare_models(
    baseline_model,
    candidate_model,
    data: pd.DataFrame,
    target_column: str,
) -> dict:
    """Compare two fitted pipelines on identical evaluation data."""

    if target_column not in data.columns:
        raise ValueError(
            f"Target column '{target_column}' not found"
        )

    if data.empty:
        raise ValueError("Evaluation dataset is empty")

    actual = data[target_column].to_numpy()

    # Keep all available features except the target
    X = data.drop(columns=[target_column])

    def predict(model):
        # Use the feature names and order from fitting
        if hasattr(model, "feature_names_in_"):
            required = list(model.feature_names_in_)
            missing = set(required) - set(X.columns)

            if missing:
                raise ValueError(
                    f"Missing model features: {sorted(missing)}"
                )

            return model.predict(X[required])

        return model.predict(X)

    baseline_predictions = np.asarray(
        predict(baseline_model)
    ).reshape(-1)

    candidate_predictions = np.asarray(
        predict(candidate_model)
    ).reshape(-1)

    def evaluate(predictions):
        error = actual - predictions

        return {
            "rmse": float(
                np.sqrt(mean_squared_error(actual, predictions))
            ),
            "bias": float(np.mean(error)),
        }

    baseline_metrics = evaluate(baseline_predictions)
    candidate_metrics = evaluate(candidate_predictions)

    baseline_rmse = baseline_metrics["rmse"]
    candidate_rmse = candidate_metrics["rmse"]

    improvement_pct = (
        (baseline_rmse - candidate_rmse)
        / baseline_rmse * 100
        if baseline_rmse != 0
        else None
    )

    return {
        "baseline": baseline_metrics,
        "candidate": candidate_metrics,
        "improvement_pct": {
            "rmse": improvement_pct,
        },
        "candidate_better": candidate_rmse < baseline_rmse,
    }
#################################################################
def evaluate_experiment(ctx: RunContextWrapper[MonitoringContext], experiment_id: str) -> dict:
    """Evaluate a completed experiment against its baseline."""
    # Load the results of the experiment and its baseline
    # baseline = load_experiment_results("production_latest")
    # candidate = load_experiment_results(experiment_id, ctx.context.incident)
    baseline = load_pipeline_from_gcs()
    candidate = load_experiment_model(experiment_id)
    if baseline and candidate:
        print("Models are loaded")
    if baseline is None or candidate is None:
        return {"error": "Baseline or candidate results not found."}
    data = ctx.context.data
    return compare_models(
        baseline_model = baseline,
        candidate_model = candidate,
        data= data,
        target_column = 'sales_quantity',
    )

import sys
if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            experiment_id = '202611230555_d6c64b79c629'
            import os
            SUPABASE_URL= os.environ.get("SUPABASE_URL")
            SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            from .raw_data import get_supabase_data
            data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY)
            ctx = RunContextWrapper(MonitoringContext(data=data, incident="202611110033",
                                            memory= None))
            print(f"Evaluating experiment: {experiment_id}")
            results = evaluate_experiment(ctx, experiment_id)
            print(results)
    else:
        print("Please run it in debug mode with 'debug' argument to evaluate a specific experiment.")

evaluate_experiment = function_tool(evaluate_experiment)

