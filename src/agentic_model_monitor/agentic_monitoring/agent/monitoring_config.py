"""Validated, opt-in monitoring configuration shared by drift and prediction evidence.

Default values match the original MS5 behavior. Set variables in
secrets/turbo.env; production agent settings are forwarded by configure-env.py.
"""
from __future__ import annotations

from dataclasses import dataclass
import os


def _integer(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _probability(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not 0 < value < 1:
        raise ValueError(f"{name} must be between zero and one")
    return value


def _column(name: str, default: str) -> str:
    value = os.environ.get(name, default).strip()
    if not value or len(value) > 128 or "\x00" in value:
        raise ValueError(f"{name} must be a nonempty column name (<=128 characters)")
    return value


@dataclass(frozen=True)
class MonitoringConfig:
    target_column: str
    timestamp_column: str
    recent_rows: int
    min_history_rows: int
    max_drift_features: int
    drift_alpha: float
    degradation_threshold: float
    exclude_drift_features: frozenset[str]
    preferred_drift_features: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "MonitoringConfig":
        excludes = frozenset(
            value.strip() for value in os.environ.get(
                "EVERFIT_MONITOR_DRIFT_EXCLUDE", "id,index"
            ).split(",") if value.strip()
        )
        preferred = tuple(
            value.strip() for value in os.environ.get(
                "EVERFIT_MONITOR_DRIFT_PRIORITY",
                "sell_price,Sales_Quantity_lag1,Sales_Quantity_lag7,wday,month,"
                "day_of_month,snap_CA,snap_TX,snap_WI",
            ).split(",") if value.strip()
        )
        return cls(
            target_column=_column("EVERFIT_MONITOR_TARGET_COLUMN", "sales_quantity"),
            timestamp_column=_column("EVERFIT_MONITOR_TIMESTAMP_COLUMN", "created_at"),
            recent_rows=_integer("EVERFIT_MONITOR_RECENT_ROWS", 30, 2, 10000),
            min_history_rows=_integer("EVERFIT_MONITOR_MIN_HISTORY_ROWS", 30, 2, 10000),
            max_drift_features=_integer("EVERFIT_MONITOR_MAX_DRIFT_FEATURES", 12, 1, 500),
            drift_alpha=_probability("EVERFIT_MONITOR_DRIFT_ALPHA", 0.05),
            degradation_threshold=_probability("EVERFIT_MONITOR_DEGRADATION_THRESHOLD", 0.15),
            exclude_drift_features=excludes,
            preferred_drift_features=preferred,
        )
