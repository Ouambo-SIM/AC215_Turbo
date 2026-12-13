"""Offline tests: monitoring knobs never require training or live cloud services."""
from types import SimpleNamespace

import pandas as pd
import pytest

from agentic_monitoring.agent.monitoring_config import MonitoringConfig
from agentic_monitoring.agent.evaluation_evidence import summarize_evaluation_evidence


def test_default_configuration_is_backward_compatible(monkeypatch):
    for key in (
        "EVERFIT_MONITOR_RECENT_ROWS", "EVERFIT_MONITOR_TARGET_COLUMN",
        "EVERFIT_MONITOR_DRIFT_EXCLUDE", "EVERFIT_MONITOR_DRIFT_ALPHA",
    ):
        monkeypatch.delenv(key, raising=False)
    cfg = MonitoringConfig.from_env()
    assert cfg.recent_rows == 30
    assert cfg.min_history_rows == 30
    assert cfg.target_column == "sales_quantity"
    assert cfg.timestamp_column == "created_at"
    assert cfg.exclude_drift_features == frozenset({"id", "index"})
    assert cfg.drift_alpha == pytest.approx(0.05)


def test_invalid_configuration_fails_explicitly(monkeypatch):
    monkeypatch.setenv("EVERFIT_MONITOR_RECENT_ROWS", "0")
    with pytest.raises(ValueError, match="EVERFIT_MONITOR_RECENT_ROWS"):
        MonitoringConfig.from_env()
    monkeypatch.delenv("EVERFIT_MONITOR_RECENT_ROWS")
    monkeypatch.setenv("EVERFIT_MONITOR_DRIFT_ALPHA", "10")
    with pytest.raises(ValueError, match="EVERFIT_MONITOR_DRIFT_ALPHA"):
        MonitoringConfig.from_env()


def test_custom_window_and_feature_exclusions(monkeypatch):
    monkeypatch.setenv("EVERFIT_MONITOR_RECENT_ROWS", "10")
    monkeypatch.setenv("EVERFIT_MONITOR_MIN_HISTORY_ROWS", "10")
    monkeypatch.setenv("EVERFIT_MONITOR_DRIFT_EXCLUDE", "noise,month")
    monkeypatch.setenv("EVERFIT_MONITOR_DRIFT_PRIORITY", "noise,signal")
    times = pd.date_range("2026-01-01", periods=40, freq="h")
    frame = pd.DataFrame({
        "created_at": times,
        "sales_quantity": [3.0] * 40,
        "noise": list(range(40)),
        "month": list(range(40)),
        "signal": [0.0] * 30 + [200.0] * 10,
    })
    ctx = SimpleNamespace(data=frame, reference_model=None)
    evidence = summarize_evaluation_evidence(ctx)
    drift = evidence["sampled_drift"]
    assert drift["historical_rows"] == 30
    assert drift["recent_rows"] == 10
    assert drift["total_available_numeric_features"] == 1
    assert [row["feature"] for row in drift["results"]] == ["signal"]
    assert evidence["model_performance"]["status"] == "unavailable"


def test_custom_timestamp_column_is_honored(monkeypatch):
    monkeypatch.setenv("EVERFIT_MONITOR_TIMESTAMP_COLUMN", "event_time")
    frame = pd.DataFrame({
        "event_time": pd.date_range("2026-01-01", periods=60, freq="h"),
        "sales_quantity": [3] * 60,
        "signal": [1] * 30 + [2] * 30,
    })
    evidence = summarize_evaluation_evidence(
        SimpleNamespace(data=frame, reference_model=None)
    )
    assert evidence["sampled_drift"]["recent_rows"] == 30
