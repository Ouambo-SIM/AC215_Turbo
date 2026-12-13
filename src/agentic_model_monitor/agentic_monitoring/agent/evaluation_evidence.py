"""Bounded, deterministic, read-only evidence for Turbo monitoring evaluations.

Only explicitly sampled numeric features are tested for drift. Results are
exploratory and must not be described as a full model performance evaluation.
"""
from __future__ import annotations

import math
import pandas as pd
from scipy.stats import ks_2samp

from .monitoring_config import MonitoringConfig
from .production_performance import (
    PerformanceEvidenceUnavailable, measure_production_performance,
)


def summarize_evaluation_evidence(ctx, max_features: int | None = None) -> dict:
    config = MonitoringConfig.from_env()
    if max_features is None:
        max_features = config.max_drift_features
    if max_features < 1:
        raise ValueError("max_features must be positive")
    df = ctx.data
    model = ctx.reference_model
    if df.empty:
        raise RuntimeError("Monitoring input data is empty; evaluation cannot proceed")

    expected = [str(x) for x in getattr(model, "feature_names_in_", [])]
    present = [x for x in expected if x in df.columns]
    missing = [x for x in expected if x not in df.columns]
    selected = df[present] if expected else df
    missing_counts = selected.isna().sum().sort_values(ascending=False)
    nonzero_missing = missing_counts[missing_counts > 0]

    evidence = {
        "data_profile": {
            "rows": int(len(df)),
            "total_input_columns": int(len(df.columns)),
            "production_feature_count": len(expected),
            "available_production_features": len(present),
            "missing_production_feature_count": len(missing),
            "missing_production_feature_examples": missing[:8],
            "production_feature_compatible": not missing if expected else None,
            "column_count_checked_for_missingness": len(selected.columns),
            "columns_with_missing_values": len(nonzero_missing),
            "total_missing_cells": int(missing_counts.sum()),
            "worst_missing_columns": [
                {"feature": str(k), "missing_cells": int(v)}
                for k, v in nonzero_missing.head(8).items()
            ],
        },
        "sampled_drift": {
            "method": "Kolmogorov-Smirnov test on a small numeric feature subset; exploratory",
            "historical_rows": None,
            "recent_rows": None,
            "eligible_features_tested": 0,
            "total_available_numeric_features": 0,
            "fdr_method": f"Benjamini-Hochberg at {config.drift_alpha:g}",
            "results": [],
            "limitation": None,
        },
        "model_performance": {"status": "unavailable", "reason": "Not calculated"},
        "training_experiments": "None initiated by evaluation stage",
    }
    # Actual fitted production-model inference: read-only, no training or writes.
    # Failure is nonfatal: feature-drift diagnostics must remain available.
    try:
        evidence["model_performance"] = measure_production_performance(
            model, df,
            target_column=config.target_column,
            timestamp_column=config.timestamp_column,
            current_size=config.recent_rows,
            min_samples=config.min_history_rows,
            degradation_threshold=config.degradation_threshold,
            alpha=config.drift_alpha,
        )
    except PerformanceEvidenceUnavailable as exc:
        evidence["model_performance"] = {"status": "unavailable", "reason": str(exc)[:450]}
    drift = evidence["sampled_drift"]
    if config.timestamp_column not in df.columns:
        drift["limitation"] = (f"No {config.timestamp_column} column; cannot order historical vs recent observations reliably")
        return evidence
    timestamps = pd.to_datetime(df[config.timestamp_column], errors="coerce", utc=True)
    if timestamps.isna().any():
        drift["limitation"] = f"Invalid values in {config.timestamp_column}; chronological drift test unavailable"
        return evidence
    ordered = df.assign(__monitor_time=timestamps).sort_values(
        "__monitor_time", kind="stable"
    ).drop(columns="__monitor_time").reset_index(drop=True)

    minimum = config.min_history_rows + config.recent_rows
    if len(ordered) < minimum:
        drift["limitation"] = (
            f"At least {minimum} ordered observations required "
            f"({config.min_history_rows} history + {config.recent_rows} recent)"
        )
        return evidence

    older, recent = ordered.iloc[:-config.recent_rows], ordered.iloc[-config.recent_rows:]
    drift["historical_rows"] = len(older)
    drift["recent_rows"] = len(recent)

    candidates = [x for x in present if x in ordered.columns] if expected else list(ordered.columns)
    excluded = config.exclude_drift_features | {
        config.target_column, config.timestamp_column,
    }
    numeric = [
        x for x in candidates
        if x not in excluded and pd.api.types.is_numeric_dtype(ordered[x])
    ]
    drift["total_available_numeric_features"] = len(numeric)

    chosen = [x for x in config.preferred_drift_features if x in numeric]
    chosen += [x for x in numeric if x not in chosen][:max(0, max_features - len(chosen))]
    chosen = chosen[:max_features]

    results = []
    for name in chosen:
        a = pd.to_numeric(older[name], errors="coerce").replace([math.inf, -math.inf], float("nan")).dropna()
        b = pd.to_numeric(recent[name], errors="coerce").replace([math.inf, -math.inf], float("nan")).dropna()
        if len(a) < 2 or len(b) < 2:
            continue
        # Constant-in-both inputs is uninformative for distribution testing.
        if a.nunique() == 1 and b.nunique() == 1 and a.iloc[0] == b.iloc[0]:
            continue
        stat, pval = ks_2samp(a.to_numpy(), b.to_numpy())
        if not (math.isfinite(stat) and math.isfinite(pval)):
            continue
        results.append({"feature": name, "ks_statistic": round(float(stat), 5),
                        "p_value": round(float(pval), 7), "fdr_significant": False})

    # Correct the sampled family of hypothesis tests for multiple comparisons.
    order = sorted(range(len(results)), key=lambda i: results[i]["p_value"])
    cutoff = -1
    for rank, index in enumerate(order, 1):
        if results[index]["p_value"] <= config.drift_alpha * rank / len(results):
            cutoff = rank
    for index in order[:max(0, cutoff)]:
        results[index]["fdr_significant"] = True

    drift["eligible_features_tested"] = len(results)
    drift["results"] = results
    drift["limitation"] = (
        f"Sampled at most {max_features} numeric features out of {len(numeric)} "
        f"(excluded {len(excluded)} configured/label/time columns); "
        "not a comprehensive drift analysis; use measured predictions for model performance"
    )
    return evidence
