"""Offline tests for honest, bounded monitoring evidence."""
from types import SimpleNamespace

import pandas as pd
import pytest

from agentic_monitoring.agent.evaluation_evidence import summarize_evaluation_evidence


def context(data, features=()):
    return SimpleNamespace(data=data, reference_model=SimpleNamespace(feature_names_in_=list(features)))


def test_empty_data_is_rejected():
    with pytest.raises(RuntimeError, match="empty"):
        summarize_evaluation_evidence(context(pd.DataFrame()))


def test_missing_feature_reported_without_claiming_performance():
    df = pd.DataFrame({"created_at": ["2026-01-01", "2026-01-02"], "sell_price": [2.0, None]})
    result = summarize_evaluation_evidence(context(df, ["sell_price", "absent_feature"]))
    profile = result["data_profile"]
    assert profile["production_feature_compatible"] is False
    assert profile["missing_production_feature_examples"] == ["absent_feature"]
    assert profile["total_missing_cells"] == 1
    assert result["model_performance"]["status"] == "unavailable"
    assert result["sampled_drift"]["eligible_features_tested"] == 0


def test_short_history_does_not_claim_ks_result():
    df = pd.DataFrame({"created_at": pd.date_range("2026-01-01", periods=59), "sell_price": list(range(59))})
    result = summarize_evaluation_evidence(context(df, ["sell_price"]))
    assert "At least 60" in result["sampled_drift"]["limitation"]


def test_drift_on_ordered_numeric_data_bounded_and_corrected():
    df = pd.DataFrame({"created_at": pd.date_range("2026-01-01", periods=80),
                       "sell_price": [1.0]*50 + [100.0]*30,
                       "wday": [3]*80})
    result = summarize_evaluation_evidence(context(df, ["sell_price", "wday"]), max_features=1)
    drift = result["sampled_drift"]
    assert drift["historical_rows"] == 50
    assert drift["recent_rows"] == 30
    assert drift["eligible_features_tested"] == 1
    assert drift["results"][0]["feature"] == "sell_price"
    assert drift["results"][0]["fdr_significant"] is True


def test_no_created_at_reports_limitation():
    result = summarize_evaluation_evidence(context(pd.DataFrame({"sell_price": [1.0]})))
    assert "No created_at" in result["sampled_drift"]["limitation"]
