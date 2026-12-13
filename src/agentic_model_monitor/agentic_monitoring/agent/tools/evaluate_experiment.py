import sys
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
from ..training.sample_preprocessor import CyclicalEncoder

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
    # Keep prediction-stage failures explicit; otherwise the agent cannot
    # distinguish a stale reference-model preprocessor from a candidate issue.
    def predict_labeled(model, label):
        print(f"running {label} model", flush=True)
        try:
            return np.asarray(predict(model)).reshape(-1)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"{label.capitalize()} model prediction failed: {exc}"
            ) from exc

    baseline_predictions = predict_labeled(baseline_model, "baseline")
    candidate_predictions = predict_labeled(candidate_model, "candidate")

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
            "rmse": (
                f"{round(improvement_pct, 2)} %"
                if improvement_pct is not None
                else "N/A"
            ),
        },
        "candidate_better": candidate_rmse < baseline_rmse,
    }
#################################################################

def _evaluate_experiment_impl(
    ctx: RunContextWrapper[MonitoringContext],
    experiment_id: str
) -> dict:
    """Evaluate a completed experiment against its baseline."""

    import traceback

    print(
        f"Agent evaluating experiment: {experiment_id}",
        flush=True
    )

    try:
        # Reuse previously calculated evaluation results
        if experiment_id in ctx.context.evaluation_results:
            return ctx.context.evaluation_results[experiment_id]

        print("Loading reference model...", flush=True)
        baseline = ctx.context.reference_model
        if baseline is None:
            baseline = load_pipeline_from_gcs()
        print("Reference model loaded", flush=True)

        # Prefer the candidate already loaded during training
        training_result = ctx.context.training_results.get(
            experiment_id
        )

        if training_result is not None:
            print("Using candidate from runtime context", flush=True)
            candidate = training_result.model
        else:
            print("Downloading candidate model", flush=True)
            candidate = load_experiment_model(experiment_id)

        if baseline is None or candidate is None:
            raise ValueError(
                "Baseline or candidate model not found."
            )

        print("Models are loaded", flush=True)

        results = compare_models(
            baseline_model=baseline,
            candidate_model=candidate,
            data=ctx.context.data,
            target_column="sales_quantity",
        )

        # Retain actual evaluation results in Python
        ctx.context.evaluation_results[experiment_id] = results

        print("Evaluation completed successfully", flush=True)
        print(results, flush=True)

        return results

    except Exception:
        print("Candidate evaluation failed:", flush=True)
        traceback.print_exc()
        raise


if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            experiment_id = "202612010427_aef41fb1e47c"
            import os
            SUPABASE_URL= os.environ.get("SUPABASE_URL")
            SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            from .raw_data import get_supabase_data
            data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY, p=128, include_all_lags=True)
            ctx = RunContextWrapper(MonitoringContext(data=data, incident="202611110033",
                                            memory= None))
            print(f"Evaluating experiment: {experiment_id}")
            results = _evaluate_experiment_impl(ctx, experiment_id)
            print(results)
    else:
        print("Please run it in debug mode with 'debug' argument to evaluate a specific experiment.")

evaluate_experiment = function_tool(_evaluate_experiment_impl)

