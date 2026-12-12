"""Offline tests for Turbo model comparison, EDA and cloud auth."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from agentic_monitoring.agent.tools.EDA import analyze_features
from agentic_monitoring.agent.tools.evaluate_experiment import compare_models
from agentic_monitoring.agent.tools import impersonation


class PredictModel:
    """Small deterministic model with fitted feature names."""

    def __init__(self, predictions, features=None):
        self.predictions = np.asarray(predictions)
        if features is not None:
            self.feature_names_in_ = np.asarray(features)

    def predict(self, X):
        if hasattr(self, "feature_names_in_"):
            assert list(X.columns) == list(self.feature_names_in_)
        return self.predictions


def test_comparison_detects_better_candidate():
    data = pd.DataFrame({
        "sales_quantity": [10.0, 20.0, 30.0],
        "price": [1.0, 2.0, 3.0],
    })
    baseline = PredictModel([8.0, 18.0, 28.0])
    candidate = PredictModel([9.0, 20.0, 31.0])

    result = compare_models(
        baseline, candidate, data, "sales_quantity"
    )

    assert result["candidate_better"] is True
    assert result["baseline"]["rmse"] == pytest.approx(2.0)
    assert result["candidate"]["rmse"] < 2.0
    assert result["baseline"]["bias"] == pytest.approx(2.0)


def test_comparison_detects_worse_candidate():
    data = pd.DataFrame({
        "sales_quantity": [10.0, 20.0],
        "feature": [1, 2],
    })

    result = compare_models(
        PredictModel([10.0, 20.0]),
        PredictModel([0.0, 0.0]),
        data,
        "sales_quantity",
    )

    assert result["candidate_better"] is False


def test_comparison_handles_perfect_baseline():
    data = pd.DataFrame({
        "sales_quantity": [1.0, 2.0],
        "feature": [10, 20],
    })

    result = compare_models(
        PredictModel([1.0, 2.0]),
        PredictModel([2.0, 3.0]),
        data,
        "sales_quantity",
    )

    assert result["baseline"]["rmse"] == 0
    assert result["candidate_better"] is False


@pytest.mark.parametrize(
    "data,target,error",
    [
        (
            pd.DataFrame({"feature": [1]}),
            "sales_quantity",
            "not found",
        ),
        (
            pd.DataFrame(columns=["sales_quantity", "feature"]),
            "sales_quantity",
            "empty",
        ),
    ],
)
def test_comparison_rejects_invalid_data(data, target, error):
    with pytest.raises(ValueError, match=error):
        compare_models(
            PredictModel([1]),
            PredictModel([1]),
            data,
            target,
        )


def test_comparison_validates_model_feature_names():
    data = pd.DataFrame({
        "sales_quantity": [5.0, 6.0],
        "price": [10.0, 20.0],
    })

    with pytest.raises(ValueError, match="Missing model features"):
        compare_models(
            PredictModel([5, 6], ["missing_feature"]),
            PredictModel([5, 6]),
            data,
            "sales_quantity",
        )


def test_comparison_respects_fitted_feature_order():
    data = pd.DataFrame({
        "sales_quantity": [4.0, 5.0],
        "a": [1, 2],
        "b": [3, 4],
    })

    result = compare_models(
        PredictModel([4, 5], ["b", "a"]),
        PredictModel([4, 5], ["a", "b"]),
        data,
        "sales_quantity",
    )

    assert result["baseline"]["rmse"] == 0
    assert result["candidate"]["rmse"] == 0


def example_frame():
    n = 40
    x = np.arange(n, dtype=float)

    return pd.DataFrame({
        "sales_quantity": 10 + 2 * x,
        "price": 3 + x,
        "promotion": (x % 7) ** 2,
        "constant": np.ones(n),
        "region": ["CA", "TX"] * 20,
    })


def test_eda_identifies_feature_types_and_constants():
    result = analyze_features(
        example_frame(),
        target="sales_quantity",
        features=["price", "promotion", "constant", "region"],
    )

    assert result["row_count"] == 40
    assert result["feature_count"] == 4
    assert result["numeric_feature_count"] == 3
    assert result["categorical_feature_count"] == 1
    assert "constant" in result["data_quality"]["constant_features"]
    assert result["categorical_profile"][0]["feature"] == "region"


def test_eda_reports_missing_feature_values():
    data = example_frame()
    data.loc[0, "price"] = np.nan

    result = analyze_features(
        data,
        target="sales_quantity",
        features=["price", "region"],
    )

    assert result["data_quality"]["missing_feature_count"] == 1
    missing = result["data_quality"]["features_with_missing_values"]
    assert missing[0]["feature"] == "price"


@pytest.mark.parametrize(
    "features,kwargs,error",
    [
        ([], {}, "At least one feature"),
        (["sales_quantity"], {}, "Target cannot"),
        (["unknown"], {}, "Columns not found"),
        (["price"], {"correlation_threshold": 2}, "threshold"),
        (["price"], {"vif_threshold": 0}, "VIF threshold"),
        (["price"], {"max_vif_results": -1}, "negative"),
    ],
)
def test_eda_rejects_invalid_configuration(features, kwargs, error):
    with pytest.raises(ValueError, match=error):
        analyze_features(
            example_frame(),
            target="sales_quantity",
            features=features,
            **kwargs,
        )


def test_eda_rejects_empty_dataset():
    with pytest.raises(ValueError, match="empty"):
        analyze_features(
            example_frame().iloc[:0],
            target="sales_quantity",
            features=["price"],
        )


def test_impersonation_uses_direct_credentials_on_cloud_run(monkeypatch):
    source = object()
    calls = {}

    monkeypatch.setenv("K_SERVICE", "turbo-api")
    monkeypatch.delenv("TURBO_USE_ADC_DIRECT", raising=False)

    monkeypatch.setattr(
        impersonation.google.auth,
        "default",
        lambda **kwargs: (source, "test-project"),
    )

    def fake_client(**kwargs):
        calls.update(kwargs)
        return "fake-storage-client"

    monkeypatch.setattr(
        impersonation.storage,
        "Client",
        fake_client,
    )

    client, credentials = impersonation.impersonate(
        "service-account@example.com",
        "test-project",
    )

    assert client == "fake-storage-client"
    assert credentials is source
    assert calls["credentials"] is source


def test_impersonation_uses_service_account_locally(monkeypatch):
    source = object()
    impersonated = object()
    calls = {}

    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("CLOUD_RUN_JOB", raising=False)
    monkeypatch.setenv("TURBO_USE_ADC_DIRECT", "0")

    monkeypatch.setattr(
        impersonation.google.auth,
        "default",
        lambda **kwargs: (source, "test-project"),
    )

    def fake_credentials(**kwargs):
        calls.update(kwargs)
        return impersonated

    monkeypatch.setattr(
        impersonation.impersonated_credentials,
        "Credentials",
        fake_credentials,
    )

    monkeypatch.setattr(
        impersonation.storage,
        "Client",
        lambda **kwargs: "fake-storage-client",
    )

    _, credentials = impersonation.impersonate(
        "service-account@example.com",
        "test-project",
    )

    assert credentials is impersonated
    assert calls["source_credentials"] is source
    assert calls["target_principal"] == "service-account@example.com"
    assert calls["lifetime"] == 3600
