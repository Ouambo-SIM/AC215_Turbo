"""Offline regression tests for Turbo drift-detection tools."""

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from agents import RunContextWrapper
from agents.tool_context import ToolContext

from agentic_monitoring.agent.production_performance import (
    measure_production_performance, PerformanceEvidenceUnavailable,
)
from agentic_monitoring.agent.tools.drift_detect import (
    split_data,
    detect_data_drift,
    detect_model_degradation,
)


def frame(values, category=None):
    n = len(values)
    return pd.DataFrame({
        "created_at": pd.date_range(
            "2026-01-01", periods=n, freq="h"
        ),
        "numeric_feature": values,
        "category": category or ["A", "B"] * (n // 2),
    })


def invoke(tool, data, model=None, **kwargs):
    """Invoke the registered tool with proper SDK context, offline."""
    arguments = json.dumps(kwargs)
    run_ctx = RunContextWrapper(
        context=SimpleNamespace(data=data, reference_model=model)
    )
    tool_ctx = ToolContext.from_agent_context(
        run_ctx,
        tool_call_id="test-drift-tool-call",
        tool_name=tool.name,
        tool_arguments=arguments,
    )
    output = asyncio.run(
        tool.on_invoke_tool(tool_ctx, arguments)
    )
    if isinstance(output, str):
        try:
            return json.loads(output)
        except json.JSONDecodeError:
            return output
    return output


def test_split_data_preserves_chronological_order():
    data = frame(list(range(40))).sample(
        frac=1, random_state=123
    )

    reference, current = split_data(data)

    assert len(reference) == 10
    assert len(current) == 30
    assert reference["numeric_feature"].max() == 9
    assert current["numeric_feature"].min() == 10


def test_split_data_custom_window():
    data = frame(list(range(40)))

    reference, current = split_data(
        data, current_size=5
    )

    assert len(reference) == 35
    assert len(current) == 5


def test_detects_large_numeric_distribution_shift():
    values = list(np.tile(np.arange(30), 2))
    values += list(np.arange(30) + 100)

    results = invoke(
        detect_data_drift,
        frame(values),
        selected_features=["numeric_feature"],
    )

    assert len(results) == 1
    result = results[0]

    assert result["type"] == "numeric"
    assert result["test"] == "KS"
    assert bool(result["drift_detected"]) is True
    assert result["p_value"] < 0.05
    assert result["wasserstein"] > 50


def test_no_drift_for_identical_numeric_distributions():
    values = list(np.tile(np.arange(30), 3))

    results = invoke(
        detect_data_drift,
        frame(values),
        selected_features=["numeric_feature"],
    )

    assert len(results) == 1
    assert bool(results[0]["drift_detected"]) is False
    assert results[0]["p_value"] > 0.05
    assert results[0]["wasserstein"] == pytest.approx(0)


def test_detects_categorical_distribution_shift():
    values = list(range(90))
    categories = ["A", "B"] * 30 + ["C"] * 30

    results = invoke(
        detect_data_drift,
        frame(values, categories),
        selected_features=["category"],
    )

    assert len(results) == 1
    assert results[0]["type"] == "categorical"
    assert results[0]["test"] == "Chi-square"
    assert bool(results[0]["drift_detected"]) is True


def test_skips_constant_categorical_feature():
    data = frame(
        list(range(90)),
        ["A"] * 90,
    )

    results = invoke(
        detect_data_drift,
        data,
        selected_features=["category"],
    )

    assert results == []


def test_skips_numeric_feature_with_insufficient_values():
    data = frame(list(range(90)))
    data.loc[:58, "numeric_feature"] = np.nan

    results = invoke(
        detect_data_drift,
        data,
        selected_features=["numeric_feature"],
    )

    assert results == []


def degradation_frame(reference_error, current_error):
    n = 90
    actual = np.full(n, 100.0)
    error = np.array(
        [reference_error] * 60 + [current_error] * 30,
        dtype=float,
    )
    return pd.DataFrame({
        "created_at": pd.date_range("2026-01-01", periods=n, freq="h"),
        "sales_quantity": actual,
        "forecast_input": actual - error,
    })


class ProductionPredictor:
    feature_names_in_ = np.array(["forecast_input"])

    def predict(self, X):
        return X["forecast_input"].to_numpy(dtype=float)


def test_detects_model_degradation():
    result = invoke(detect_model_degradation, degradation_frame(1, 10), model=ProductionPredictor())
    assert result["reference"]["mae"] == pytest.approx(1)
    assert result["current"]["mae"] == pytest.approx(10)
    assert result["mae_change_pct"] == pytest.approx(900)
    assert result["p_value"] < 0.05
    assert result["performance_degraded"] is True


def test_no_model_degradation_when_errors_constant():
    result = invoke(detect_model_degradation, degradation_frame(2, 2), model=ProductionPredictor())
    assert result["reference"]["mae"] == pytest.approx(2)
    assert result["current"]["mae"] == pytest.approx(2)
    assert result["mae_change_pct"] == pytest.approx(0)
    assert result["performance_degraded"] is False


def test_rejects_missing_observed_labels():
    data = degradation_frame(1, 2).drop(columns=["sales_quantity"])
    with pytest.raises(PerformanceEvidenceUnavailable, match="Missing monitoring columns"):
        measure_production_performance(ProductionPredictor(), data)


def test_rejects_insufficient_reference_samples():
    data = degradation_frame(1, 2).iloc[-40:]
    with pytest.raises(PerformanceEvidenceUnavailable, match="Need at least 60"):
        measure_production_performance(ProductionPredictor(), data)


def test_rejects_non_finite_observed_values():
    data = degradation_frame(1, 2)
    data.loc[0, "sales_quantity"] = np.inf
    with pytest.raises(PerformanceEvidenceUnavailable, match="non-finite"):
        measure_production_performance(ProductionPredictor(), data)
