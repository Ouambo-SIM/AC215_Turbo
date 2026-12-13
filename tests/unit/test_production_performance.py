"""Deterministic offline tests for real model prediction monitoring."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from agentic_monitoring.agent.production_performance import (
    PerformanceEvidenceUnavailable,
    measure_production_performance,
)
from agentic_monitoring.agent.evaluation_evidence import summarize_evaluation_evidence


class FeaturePredictor:
    feature_names_in_ = np.asarray(["forecast_input"], dtype=object)

    def __init__(self):
        self.calls = 0
        self.received_columns = None

    def predict(self, x):
        self.calls += 1
        self.received_columns = list(x.columns)
        return x["forecast_input"].to_numpy(dtype=float)


def labeled_rows(old_error=1.0, recent_error=10.0):
    errors = np.array([old_error] * 60 + [recent_error] * 30)
    return pd.DataFrame({
        "created_at": pd.date_range("2026-01-01", periods=90, freq="h", tz="UTC"),
        "sales_quantity": np.full(90, 100.0),
        "forecast_input": 100.0 - errors,
        "irrelevant_id": list(range(90)),
    })


def test_real_predictions_detect_recent_accuracy_degradation():
    model = FeaturePredictor()
    result = measure_production_performance(model, labeled_rows())
    assert model.calls == 1
    assert model.received_columns == ["forecast_input"]
    assert result["prediction_source"].startswith("production_model.predict")
    assert result["reference"]["rows"] == 60
    assert result["current"]["rows"] == 30
    assert result["reference"]["mae"] == pytest.approx(1.0)
    assert result["current"]["mae"] == pytest.approx(10.0)
    assert result["current"]["wape"] == pytest.approx(0.10)
    assert result["current"]["bias"] == pytest.approx(10.0)
    assert result["mae_change_pct"] == pytest.approx(900.0)
    assert result["performance_degraded"] is True
    assert result["residual_drift"] is True
    assert result["possible_concept_drift"] is True


def test_stable_predictions_do_not_flag_degradation():
    r = measure_production_performance(FeaturePredictor(), labeled_rows(2.0, 2.0))
    assert r["reference"]["mae"] == pytest.approx(2.0)
    assert r["current"]["mae"] == pytest.approx(2.0)
    assert r["performance_degraded"] is False
    assert r["residual_drift"] is False


def test_timestamps_determine_windows_even_if_input_is_shuffled():
    rows = labeled_rows(1.0, 8.0).sample(frac=1.0, random_state=6)
    r = measure_production_performance(FeaturePredictor(), rows)
    assert r["reference"]["mae"] == pytest.approx(1.0)
    assert r["current"]["mae"] == pytest.approx(8.0)


def test_perfect_baseline_zero_error_is_not_divided_by_zero():
    r = measure_production_performance(FeaturePredictor(), labeled_rows(0.0, 1.0))
    assert r["mae_change_pct"] is None
    assert r["performance_degraded"] is True


def test_zero_actuals_wape_unavailable_not_zero():
    rows = labeled_rows(1.0, 2.0)
    rows["sales_quantity"] = 0.0
    rows["forecast_input"] = 0.0
    r = measure_production_performance(FeaturePredictor(), rows)
    assert r["reference"]["wape"] is None
    assert r["current"]["wape"] is None
    assert r["current"]["mae"] == 0.0


@pytest.mark.parametrize("case", [
    "no_model", "no_label", "missing_feature", "short", "nonfinite_label", "bad_time", "nonfinite_prediction",
])
def test_incomplete_or_incompatible_evidence_fails_closed(case):
    rows = labeled_rows()
    model = FeaturePredictor()
    if case == "no_model":
        model = None
    elif case == "no_label":
        rows = rows.drop(columns="sales_quantity")
    elif case == "missing_feature":
        rows = rows.drop(columns="forecast_input")
    elif case == "short":
        rows = rows.iloc[-40:]
    elif case == "nonfinite_label":
        rows.loc[2, "sales_quantity"] = float("nan")
    elif case == "bad_time":
        rows.loc[2, "created_at"] = pd.NaT
    elif case == "nonfinite_prediction":
        rows.loc[2, "forecast_input"] = float("inf")
    with pytest.raises(PerformanceEvidenceUnavailable):
        measure_production_performance(model, rows)


def test_evaluation_evidence_includes_real_predictions():
    rows = labeled_rows()
    model = FeaturePredictor()
    ctx = SimpleNamespace(data=rows, reference_model=model)
    evidence = summarize_evaluation_evidence(ctx)
    assert evidence["model_performance"]["status"] == "measured"
    assert evidence["model_performance"]["performance_degraded"] is True
    assert model.calls == 1
    assert evidence["sampled_drift"]["eligible_features_tested"] >= 1


def test_evaluation_evidence_remains_available_if_model_prediction_fails():
    rows = labeled_rows()
    model = FeaturePredictor()
    model.feature_names_in_ = np.asarray(["missing_model_column"])
    ctx = SimpleNamespace(data=rows, reference_model=model)
    evidence = summarize_evaluation_evidence(ctx)
    assert evidence["model_performance"]["status"] == "unavailable"
    assert "Missing required" in evidence["model_performance"]["reason"]
    assert evidence["sampled_drift"]["historical_rows"] == 60
