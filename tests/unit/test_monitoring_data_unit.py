"""Unit tests for Milestone 4 monitoring data preparation."""

import pytest

from data_processor.monitoring_data import (
    flatten_monitoring_records,
    validate_monitoring_data,
)


def sample_records(count=40):
    records = []

    for i in range(count):
        records.append(
            {
                "id": i + 1,
                "created_at": f"2026-11-{(i // 2) + 1:02d}T12:00:00Z",
                "sell_price": 4.99,
                "lag_features": {
                    "Sales_Quantity_lag1": i + 10,
                    "Sales_Quantity_lag56": i + 5,
                    "Sales_Quantity_lag57": 999,
                    "sell_price_lag1": 4.50,
                    "sell_price_lag56": 4.00,
                },
            }
        )

    return records


@pytest.mark.unit
def test_flattens_56_lag_periods():
    df = flatten_monitoring_records(sample_records())

    assert len(df) == 40
    assert "Sales_Quantity_lag1" in df.columns
    assert "Sales_Quantity_lag56" in df.columns
    assert "sell_price_lag56" in df.columns
    assert "Sales_Quantity_lag57" not in df.columns


@pytest.mark.unit
def test_original_fields_are_preserved():
    df = flatten_monitoring_records(sample_records())

    assert "id" in df.columns
    assert "sell_price" in df.columns
    assert "created_at" in df.columns


@pytest.mark.unit
def test_invalid_lag_data_is_rejected():
    records = sample_records()
    records[0]["lag_features"] = "invalid-json"

    with pytest.raises(ValueError):
        flatten_monitoring_records(records)


@pytest.mark.unit
def test_invalid_timestamp_is_rejected():
    records = sample_records()
    records[0]["created_at"] = None

    with pytest.raises(ValueError):
        flatten_monitoring_records(records)


@pytest.mark.unit
def test_valid_data_is_ready_for_drift():
    df = flatten_monitoring_records(sample_records())
    report = validate_monitoring_data(df)

    assert report["ready_for_drift"] is True
    assert report["rows"] == 40
    assert report["issues"] == []
