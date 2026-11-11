from ..schemas.monitoring_context_spec import MonitoringContext
from .raw_data import get_supabase_data
from agents import function_tool,RunContextWrapper
import joblib
from pathlib import Path
from ..schemas.training_result_spec import TrainingResult
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error
from .inference import predict_regression

def load_experiment_results(experiment_id: str,incident_id: str=None) -> TrainingResult:
    """Load the results of a completed experiment and its baseline."""
    ROOT = Path(__file__).parent.parent.parent.parent
    folder = incident_id if incident_id else '' 
    path = ROOT / "artifacts" / folder / experiment_id / "training_result.joblib"
    print(f"Loading experiment results from: {path}")
    try:
        result = joblib.load(path)
    except FileNotFoundError:
        print(f"Experiment results not found for ID: {experiment_id}")
        result = None
    return result


def compare_models(
    baseline: TrainingResult,
    candidate: TrainingResult,
    data: pd.DataFrame,
) -> dict:
    """Compare baseline and candidate on identical evaluation data."""

    actual = data["sales_quantity"].to_numpy()

    # Use each model's own feature configuration
    baseline_predictions = predict_regression(baseline, data)["prediction"].to_numpy()
    candidate_predictions = predict_regression(candidate, data)["prediction"].to_numpy()

    def evaluate(predictions):
        error = actual - predictions

        return {
            "mae": float(mean_absolute_error(actual, predictions)),
            "wape": float(
                np.sum(np.abs(error)) / np.sum(np.abs(actual))
            ) if np.sum(np.abs(actual)) else np.nan,
            "bias": float(np.mean(error)),
        }

    baseline_metrics = evaluate(baseline_predictions)
    candidate_metrics = evaluate(candidate_predictions)
    
    improvement = {
        metric: (
            (baseline_metrics[metric] - candidate_metrics[metric])
            / baseline_metrics[metric] * 100
            if baseline_metrics[metric] != 0
            else np.nan
        )
        for metric in ("mae", "wape")
    }

    return {
        "baseline": baseline_metrics,
        "candidate": candidate_metrics,
        "improvement_pct": improvement
        # "candidate_better": (
        #     candidate_metrics["mae"] < baseline_metrics["mae"]
        #     and candidate_metrics["wape"] < baseline_metrics["wape"]
        # ),
    }



def evaluate_experiment(ctx: RunContextWrapper[MonitoringContext], experiment_id: str) -> dict:
    """Evaluate a completed experiment against its baseline."""
    # Load the results of the experiment and its baseline
    baseline = load_experiment_results("production_latest")
    candidate = load_experiment_results(experiment_id, ctx.context.incident)
    if baseline is None or candidate is None:
        return {"error": "Baseline or candidate results not found."}
    data = ctx.context.data
    return compare_models(
        baseline=baseline,
        candidate=candidate,
        data=data
    )


import sys
if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            experiment_id = '202611110033_ae09bd04e325'
            ctx = RunContextWrapper(MonitoringContext(data=None, incident="202611110033"))
            print(f"Evaluating experiment: {experiment_id}")
            results = evaluate_experiment(ctx, experiment_id)
            print(results)
    else:
        print("Please run it in debug mode with 'debug' argument to evaluate a specific experiment.")

evaluate_experiment = function_tool(evaluate_experiment)

