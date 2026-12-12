"""Adapter from Section 2 Supabase records to validated model feature DataFrames."""

from typing import Iterable

import pandas as pd

CURRENT_FEATURES = [
    "wday",
    "month",
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2",
    "sell_price",
    "day_of_month",
]

EXPECTED_LAGS = 128

HISTORY_FEATURES = [
    "Sales_Quantity",
    "wday",
    "month",
    "year",
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2",
    "snap_CA",
    "snap_TX",
    "snap_WI",
    "sell_price",
    "day_of_month",
]


def expected_feature_columns(lags: int = EXPECTED_LAGS) -> list[str]:
    """Return the canonical flattened feature-column order."""
    columns = list(CURRENT_FEATURES)
    for lag in range(1, lags + 1):
        for feature in HISTORY_FEATURES:
            columns.append(f"{feature}_lag{lag}")
    return columns


def flatten_supabase_record(record: dict) -> dict:
    """Flatten one Section 2 record containing a nested lag_features dictionary."""
    if not isinstance(record, dict):
        raise TypeError("Each Supabase record must be a dictionary")

    flattened = {}
    for column in CURRENT_FEATURES:
        if column not in record:
            raise ValueError(f"Missing current feature: {column}")
        flattened[column] = record[column]

    lag_features = record.get("lag_features")
    if not isinstance(lag_features, dict):
        raise ValueError("Supabase record must contain a lag_features dictionary")

    flattened.update(lag_features)
    return flattened


def prepare_feature_dataframe(
    records: Iterable[dict],
    lags: int = EXPECTED_LAGS,
) -> pd.DataFrame:
    """Convert prepared Section 2 records into a validated model/monitor DataFrame."""
    records = list(records)
    if not records:
        raise ValueError("No sales records were provided")

    df = pd.DataFrame(flatten_supabase_record(record) for record in records)
    expected = expected_feature_columns(lags)

    missing = [column for column in expected if column not in df.columns]
    if missing:
        preview = ", ".join(missing[:10])
        raise ValueError(
            f"Missing {len(missing)} expected feature columns. "
            f"First missing columns: {preview}"
        )

    df = df[expected].copy()
    if df.isna().any().any():
        raise ValueError("Prepared feature records contain missing values")

    return df
