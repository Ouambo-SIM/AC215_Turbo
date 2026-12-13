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
    allow_recovery: bool = False,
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

    candidate_predictions = predict_labeled(candidate_model, "candidate")

    if (
        len(candidate_predictions) != len(actual)
        or not np.isfinite(candidate_predictions).all()
    ):
        raise ValueError("Candidate returned invalid predictions")

    candidate_recovery_rmse = float(np.sqrt(
        mean_squared_error(actual, candidate_predictions)
    ))

    print(
        "Candidate independently evaluated; RMSE:",
        candidate_recovery_rmse,
        flush=True,
    )

    try:
        baseline_predictions = predict_labeled(
            baseline_model, "baseline"
        )
    except ValueError as exc:
        if not allow_recovery or "unknown categor" not in str(exc).lower():
            raise

        return {
            "error": str(exc),
            "candidate": {
                "rmse": candidate_recovery_rmse,
            },
            "candidate_better": False,
            "recovery_status": "baseline_unknown_categories",
        }

    if (
        len(baseline_predictions) != len(actual)
        or not np.isfinite(baseline_predictions).all()
    ):
        raise ValueError("Baseline returned invalid predictions")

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


def _load_experiment_holdout(experiment_id, runtime_data):
    """Use the trainer's exact stored CSV and chronological test split."""
    import io
    import os
    import json
    from google.cloud import storage
    from sklearn.model_selection import train_test_split

    bucket_name = os.environ["TRAINING_BUCKET"]
    project = os.environ["TRAINING_PROJECT"]
    bucket = storage.Client(project=project).bucket(bucket_name)

    config = json.loads(bucket.blob(
        f"training-configs/{experiment_id}.json"
    ).download_as_text())

    expected_uri = f"gs://{bucket_name}/data/{experiment_id}.csv"

    if config.get("experiment_id") != experiment_id:
        raise ValueError("Training experiment identity mismatch")

    if config.get("data_uri") != expected_uri:
        raise ValueError("Training dataset identity mismatch")

    if config.get("target_column") != "sales_quantity":
        raise ValueError("Unexpected training target")

    if config.get("time_column") is not None:
        raise ValueError(
            "Explicit time-column split must be supported before approval"
        )

    raw = bucket.blob(
        f"data/{experiment_id}.csv"
    ).download_as_bytes()

    snapshot = pd.read_csv(io.BytesIO(raw))
    current = pd.read_csv(io.StringIO(
        runtime_data.to_csv(index=False)
    ))

    # Reject a stale replay when the monitoring dataset has changed.
    try:
        pd.testing.assert_frame_equal(
            snapshot.reset_index(drop=True),
            current.reset_index(drop=True),
            check_exact=False,
            rtol=1e-12,
            atol=1e-12,
        )
    except AssertionError:
        raise ValueError(
            "Current data differs from the stored experiment snapshot"
        ) from None

    if (
        "id" not in snapshot
        or not snapshot["id"].is_unique
        or not snapshot["id"].is_monotonic_increasing
    ):
        raise ValueError("Observation order could not be verified")

    _, holdout = train_test_split(
        snapshot, test_size=0.2, shuffle=False
    )

    if holdout.empty:
        raise ValueError("Held-out evaluation dataset is empty")

    return holdout


def _persistence_rmse(snapshot, holdout):
    """Require a contiguous, aligned, single-series history before using lag 1."""
    required = {"id", "created_at", "sales_quantity", "Sales_Quantity_lag1"}
    if not required.issubset(snapshot.columns) or len(holdout) < 30:
        raise ValueError("Insufficient aligned recovery observations")
    # This release supports the single-series M5 monitoring schema only.
    for col in ("store_id", "item_id", "series_id", "sku_id"):
        if col in snapshot and snapshot[col].nunique(dropna=False) != 1:
            raise ValueError("Recovery requires a single forecast series")
    ids = pd.to_numeric(snapshot["id"], errors="raise").to_numpy(dtype=float)
    ts = pd.to_datetime(snapshot["created_at"], errors="coerce", utc=True)
    y = pd.to_numeric(snapshot["sales_quantity"], errors="raise").to_numpy(dtype=float)
    lag = pd.to_numeric(snapshot["Sales_Quantity_lag1"], errors="raise").to_numpy(dtype=float)
    if (not np.isfinite(ids).all() or not np.all(np.diff(ids) == 1)
            or ts.isna().any() or not ts.is_monotonic_increasing
            or not np.isfinite(y).all() or not np.isfinite(lag).all()
            or not np.allclose(lag[1:], y[:-1], rtol=0, atol=1e-8)):
        raise ValueError("Persistence lag is not verified against preceding observations")
    if holdout["id"].tolist() != snapshot["id"].tail(len(holdout)).tolist():
        raise ValueError("Recovery observations do not match the chronological holdout")
    actual = pd.to_numeric(holdout["sales_quantity"], errors="raise").to_numpy(dtype=float)
    fallback = pd.to_numeric(holdout["Sales_Quantity_lag1"], errors="raise").to_numpy(dtype=float)
    rmse = float(np.sqrt(np.mean((actual - fallback) ** 2)))
    if not np.isfinite(rmse):
        raise ValueError("Invalid persistence benchmark")
    return rmse


def _build_recovery_evidence(experiment_id, training_result, runtime_data, holdout, result):
    """Bind verified recovery metrics to the exact cloud candidate and reference."""
    import hashlib
    import os
    import tempfile
    from pathlib import Path
    from google.cloud import storage

    # The candidate RMSE has already been checked against the trainer's result.
    if os.getenv("TURBO_EXPERIMENT_REPLAY_RUN_ID", "").strip():
        raise ValueError("Recovery promotion requires a live training experiment")
    score = float(result["candidate"]["rmse"])
    persistence = _persistence_rmse(runtime_data, holdout)
    if not (0 <= score < persistence):
        raise ValueError("Candidate did not beat persistence")
    bucket = os.environ["TRAINING_BUCKET"]
    expected = f"gs://{bucket}/training-runs/{experiment_id}/model.joblib"
    if training_result.model_gcs_uri != expected:
        raise ValueError("Candidate artifact identity mismatch")
    reference = os.environ.get("REFERENCE_MODEL_URI", "")
    workspace = os.environ.get("EVERFIT_WORKSPACE_ID", "")
    if not reference.startswith("gs://") or not workspace:
        raise ValueError("Missing workspace or reference model identity")
    # Re-load the actual immutable training artifact, not an arbitrary local copy.
    raw = storage.Client(project=os.environ["TRAINING_PROJECT"]).bucket(bucket).blob(
        f"training-runs/{experiment_id}/model.joblib"
    ).download_as_bytes()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "candidate.joblib"
        path.write_bytes(raw)
        fitted = load_pipeline_from_gcs(str(path))
    features = list(fitted.feature_names_in_)
    if not features or "sales_quantity" in features:
        raise ValueError("Invalid candidate feature schema")
    all_pred = np.asarray(fitted.predict(runtime_data[features]), dtype=float)
    test_pred = np.asarray(fitted.predict(holdout[features]), dtype=float)
    if (all_pred.shape != (len(runtime_data),) or test_pred.shape != (len(holdout),)
            or not np.isfinite(all_pred).all() or not np.isfinite(test_pred).all()):
        raise ValueError("Saved candidate cannot predict every observation")
    artifact_rmse = float(np.sqrt(mean_squared_error(holdout["sales_quantity"], test_pred)))
    if not np.isclose(artifact_rmse, score, rtol=1e-6, atol=1e-6):
        raise ValueError("Saved candidate does not reproduce verified held-out RMSE")
    return {
        "policy": "unknown_category_persistence_v1",
        "experiment_id": experiment_id,
        "workspace_id": workspace,
        "reference_model_uri": reference,
        "artifact_uri": expected,
        "artifact_sha256": hashlib.sha256(raw).hexdigest(),
        "evaluation_split": "chronological_holdout_20_percent",
        "evaluation_rows": len(holdout),
        "inference_rows": len(runtime_data),
        "candidate_rmse": score,
        "persistence_rmse": persistence,
    }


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

        holdout = _load_experiment_holdout(
            experiment_id, ctx.context.data
        )

        results = compare_models(
            baseline_model=baseline,
            candidate_model=candidate,
            data=holdout,
            target_column="sales_quantity",
            allow_recovery=True,
        )

        # Confirm consistency with the trainer's held-out metric.
        if training_result is None:
            raise ValueError("Missing verified training results")

        expected_rmse = training_result.metrics.get("best_test_rmse")
        if expected_rmse is None or not np.isclose(
            float(expected_rmse),
            results["candidate"]["rmse"],
            rtol=1e-6,
            atol=1e-6,
        ):
            raise ValueError("Candidate test RMSE verification failed")

        results["evaluation_rows"] = len(holdout)
        results["evaluation_split"] = "chronological_holdout_20_percent"
        if results.get("recovery_status") == "baseline_unknown_categories":
            try:
                results["recovery_evidence"] = _build_recovery_evidence(
                    experiment_id, training_result, ctx.context.data, holdout, results
                )
            except Exception as exc:
                # Recovery is optional and fail-closed; keep the measured RMSE.
                results["recovery_blocked_reason"] = str(exc)[:350]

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

