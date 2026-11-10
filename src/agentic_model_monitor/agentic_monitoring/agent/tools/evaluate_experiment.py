from .raw_data import get_supabase_data
from agents import function_tool
import joblib
from pathlib import Path
from ..schemas.training_result_spec import TrainingResult
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error
from .inference import predict_regression

def load_experiment_results(experiment_id: str):
    """Load the results of a completed experiment and its baseline."""
    ROOT = Path(__file__).parent
    path = ROOT / "artifacts" / experiment_id / "training_result.joblib"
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
    target_col: str = "Sales_Quantity_lag1",
) -> dict:
    """Compare baseline and candidate on identical evaluation data."""

    actual = data[target_col].to_numpy()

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



def evaluate_experiment(experiment_id: str, baseline_id: str = "production_latest") -> dict:
    """Evaluate a completed experiment against its baseline."""
    # Load the results of the experiment and its baseline
    baseline = load_experiment_results(baseline_id)
    candidate = load_experiment_results(experiment_id)
    if baseline is None or candidate is None:
        return {"error": "Baseline or candidate results not found."}
    data = get_supabase_data()  # Load the data used for evaluation
    baseline_predictions = baseline.model.predict(data)
    candidate_predictions = candidate.model.predict(data)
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
            experiment_id = sys.argv[2] if len(sys.argv) > 2 else "exp_001"
            print(f"Evaluating experiment: {experiment_id}")
            results = evaluate_experiment(experiment_id, experiment_id)
            print(results)
    else:
        print("Please provide an experiment ID to evaluate.")

evaluate_experiment = function_tool(evaluate_experiment)

