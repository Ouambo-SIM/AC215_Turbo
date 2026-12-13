"""Read-only production-model accuracy and degradation monitoring.

This module never trains, modifies, uploads, or promotes a model. It evaluates
ONE fitted production pipeline on chronologically ordered observations with
observed target values from the *same rows*. A distribution shift in residuals
is only a warning signal, not proof of causal concept drift.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp


class PerformanceEvidenceUnavailable(ValueError):
    """Insufficient, incompatible, or unaligned data for an accuracy claim."""


def measure_production_performance(
    model: object,
    data: pd.DataFrame,
    *,
    target_column: str = "sales_quantity",
    timestamp_column: str = "created_at",
    current_size: int = 30,
    min_samples: int = 30,
    degradation_threshold: float = 0.15,
    alpha: float = 0.05,
) -> dict:
    """Compare earlier and recent prediction errors from the SAME production model.

    Requires one observed label per feature row, ordered by timestamp. The
    caller must verify that the supplied labels correspond to the model's
    forecast horizon; this function cannot establish semantic label alignment.
    Missing/unpredictable data are reported as unavailable (never replaced with
    lag features or synthetic predictions). WAPE is undefined for zero actuals.
    """
    if not isinstance(data, pd.DataFrame) or data.empty:
        raise PerformanceEvidenceUnavailable("Monitoring dataset is empty")
    if not callable(getattr(model, "predict", None)):
        raise PerformanceEvidenceUnavailable("Production model does not implement predict()")
    if not 0 <= degradation_threshold:
        raise ValueError("degradation_threshold must be nonnegative")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between zero and one")
    if current_size < 2 or min_samples < 2:
        raise ValueError("current_size and min_samples must be at least two")
    required = {target_column, timestamp_column}
    missing = sorted(required - set(data.columns))
    if missing:
        raise PerformanceEvidenceUnavailable(f"Missing monitoring columns: {missing}")
    if len(data) < current_size + min_samples:
        raise PerformanceEvidenceUnavailable(
            f"Need at least {current_size + min_samples} labeled rows "
            f"({min_samples} historical + {current_size} current); found {len(data)}"
        )

    timestamps = pd.to_datetime(data[timestamp_column], errors="coerce", utc=True)
    if timestamps.isna().any():
        raise PerformanceEvidenceUnavailable("Missing or invalid monitoring timestamps")
    # stable sort keeps deterministic ordering for equal ingestion timestamps.
    ordered = data.assign(__monitor_timestamp=timestamps).sort_values(
        "__monitor_timestamp", kind="stable"
    ).drop(columns="__monitor_timestamp")

    actual_series = pd.to_numeric(ordered[target_column], errors="coerce")
    actual = actual_series.to_numpy(dtype=float)
    if not np.isfinite(actual).all():
        raise PerformanceEvidenceUnavailable("Observed labels contain missing or non-finite values")

    features = ordered.drop(columns=[target_column])
    declared = getattr(model, "feature_names_in_", None)
    if declared is not None:
        feature_names = list(declared)
        if not feature_names or target_column in feature_names:
            raise PerformanceEvidenceUnavailable("Invalid or target-leaking production feature schema")
        missing_features = [name for name in feature_names if name not in features.columns]
        if missing_features:
            raise PerformanceEvidenceUnavailable(
                f"Missing required production model features: {missing_features[:10]}"
            )
        features = features.loc[:, feature_names]
    try:
        predictions = np.asarray(model.predict(features), dtype=float)
    except Exception as exc:
        # sklearn raises a variety of estimator/preprocessing errors; do not
        # pretend to have valid performance measurements when inference fails.
        raise PerformanceEvidenceUnavailable(
            f"Production model prediction failed: {type(exc).__name__}: {exc}"
        ) from exc
    if predictions.ndim != 1 or len(predictions) != len(ordered):
        raise PerformanceEvidenceUnavailable("Predictions must contain one value per observed row")
    if not np.isfinite(predictions).all():
        raise PerformanceEvidenceUnavailable("Production model returned non-finite predictions")

    errors = actual - predictions
    historical_errors, recent_errors = errors[:-current_size], errors[-current_size:]
    historical_actuals, recent_actuals = actual[:-current_size], actual[-current_size:]

    def metrics(y: np.ndarray, residual: np.ndarray) -> dict:
        denominator = float(np.sum(np.abs(y)))
        return {
            "rows": int(len(y)),
            "mae": float(np.mean(np.abs(residual))),
            "wape": float(np.sum(np.abs(residual)) / denominator) if denominator > 0 else None,
            "bias": float(np.mean(residual)),  # positive = underpredicting
            "rmse": float(np.sqrt(np.mean(np.square(residual)))),
        }

    history = metrics(historical_actuals, historical_errors)
    recent = metrics(recent_actuals, recent_errors)
    if history["mae"] == 0:
        # Relative change is undefined for a perfect baseline; leave it null.
        relative_change = None
        degraded = recent["mae"] > 0
    else:
        relative_change = float((recent["mae"] - history["mae"]) / history["mae"])
        degraded = relative_change > degradation_threshold

    stat, p_value = ks_2samp(historical_errors, recent_errors)
    if not math.isfinite(stat) or not math.isfinite(p_value):
        raise PerformanceEvidenceUnavailable("Residual drift test returned invalid statistics")
    residual_drift = bool(p_value < alpha)
    return {
        "status": "measured",
        "model": "production_reference",
        "target_column": target_column,
        "timestamp_column": timestamp_column,
        "prediction_source": "production_model.predict (same model on historical and recent rows)",
        "reference": history,
        "current": recent,
        "mae_change_pct": relative_change * 100 if relative_change is not None else None,
        "degradation_threshold_pct": degradation_threshold * 100,
        "performance_degraded": bool(degraded),
        "residual_drift": residual_drift,
        "possible_concept_drift": bool(degraded and residual_drift),
        "ks_statistic": float(stat),
        "p_value": float(p_value),
        "limitation": (
            f"Assumes observed {target_column} is aligned to each row's forecast; "
            f"orders by {timestamp_column}, which must represent the observation sequence. "
            "No point-in-time replay is performed; residual drift alone is not proof of concept drift."
        ),
    }
