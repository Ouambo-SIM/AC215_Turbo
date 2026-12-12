import numpy as np
import pandas as pd
from agents import function_tool,RunContextWrapper
from ..schemas.monitoring_context_spec import MonitoringContext
from scipy.stats import ks_2samp, wasserstein_distance, chi2_contingency
from .raw_data import get_supabase_data

def split_data(data: pd.DataFrame, current_size: int = 30) -> tuple[pd.DataFrame, pd.DataFrame]:
        df = data.sort_values("created_at").reset_index(drop=True)
        reference_df = df.iloc[:-current_size].copy()
        current_df = df.iloc[-current_size:].copy()
        return reference_df, current_df
    
@function_tool
def detect_data_drift(
    ctx: RunContextWrapper[MonitoringContext],
    # data: pd.DataFrame,
    selected_features: list[str] | None = None
    
) -> str:
    """Detect changes in input feature distributions between historical
reference data and the most recent observations.

Use this tool when investigating potential data drift or changes
in the model's input data. It applies KS tests and Wasserstein
distance to numerical features and chi-square tests to categorical
features.

Returns per-feature statistical evidence, p-values, and drift decisions.
Statistical significance alone does not establish operational impact.
"""
    alpha: float = 0.05
    data = ctx.context.data
    reference_df, current_df = split_data(data)
    results = []
    columns = data.columns
    for col in sorted(selected_features) if selected_features else sorted(columns):
        ref = reference_df[col].dropna()
        cur = current_df[col].dropna()

        if len(ref) < 2 or len(cur) < 2:
            continue

        is_numeric = (
            pd.api.types.is_numeric_dtype(reference_df[col])
            and pd.api.types.is_numeric_dtype(current_df[col])
        )

        if is_numeric:
            # Clean numeric values, then combine the KS test with Wasserstein distance.
            ref = pd.to_numeric(ref, errors="coerce")
            cur = pd.to_numeric(cur, errors="coerce")

            ref = ref.replace([np.inf, -np.inf], np.nan).dropna()
            cur = cur.replace([np.inf, -np.inf], np.nan).dropna()

            if len(ref) < 2 or len(cur) < 2:
                continue

            ks_stat, p_value = ks_2samp(ref, cur)
            distance = wasserstein_distance(ref, cur)

            results.append({
                "feature": col,
                "type": "numeric",
                "test": "KS",
                "statistic": ks_stat,
                "p_value": p_value,
                "wasserstein": distance,
                "drift_detected": p_value < alpha,
            })

        else:
            # Compare categorical frequency counts using a chi-square contingency table.
            categories = ref.astype(str).unique().tolist()
            categories += [
                x for x in cur.astype(str).unique()
                if x not in categories
            ]

            ref_counts = ref.astype(str).value_counts()
            cur_counts = cur.astype(str).value_counts()

            contingency = np.array([
                [ref_counts.get(c, 0) for c in categories],
                [cur_counts.get(c, 0) for c in categories],
            ])

            # Constant categorical features cannot be tested.
            if len(categories) < 2:
                continue

            chi2, p_value, _, _ = chi2_contingency(
                contingency,
                correction=False,
            )

            results.append({
                "feature": col,
                "type": "categorical",
                "test": "Chi-square",
                "statistic": chi2,
                "p_value": p_value,
                "wasserstein": np.nan,
                "drift_detected": p_value < alpha,
            })

    return results


@function_tool
def detect_model_degradation(
    ctx: RunContextWrapper[MonitoringContext],
    # data: pd.DataFrame,
    degradation_threshold: float = 0.15,
    alpha: float = 0.05,
    min_samples: int = 30,
) -> dict:
    """Evaluate whether the production model's predictive performance
has deteriorated compared with historical performance.

Use this tool when monitoring model quality or investigating
potential concept drift. It compares reference and current MAE,
WAPE, and prediction bias, and tests for changes in residual
distributions using the Kolmogorov-Smirnov test.

Returns performance metrics, relative MAE degradation, residual
drift evidence, and a possible concept drift indicator.

Requires actual target values and corresponding predictions.
A residual distribution change is not definitive proof of concept drift.
"""
    target_col: str = "Sales_Quantity_lag1"
    prediction_col: str = "sales_quantity"
    data = ctx.context.data
    reference_df, current_df = split_data(data)

    def calculate_metrics(df):
        y = df[target_col].to_numpy(dtype=float)
        pred = df[prediction_col].to_numpy(dtype=float)

        errors = y - pred

        return {
            "mae": float(np.mean(np.abs(errors))),
            "wape": (
                float(np.sum(np.abs(errors)) / np.sum(np.abs(y)))
                if np.sum(np.abs(y)) > 0 else None
            ),
            "bias": float(np.mean(errors)),
            "errors": errors,
        }

    # Validate input
    for name, df in [
        ("reference", reference_df),
        ("current", current_df),
    ]:
        if not {target_col, prediction_col}.issubset(df.columns):
            print('missing required columns')
            raise ValueError(f"{name}: missing required columns")

        if len(df) < min_samples:
            print('insufficient samples')
            raise ValueError(f"{name}: insufficient samples")

        if not np.isfinite(
            df[[target_col, prediction_col]].to_numpy(dtype=float)
        ).all():
            print('missing or non-finite values')
            raise ValueError(f"{name}: missing or non-finite values")

    ref = calculate_metrics(reference_df)
    cur = calculate_metrics(current_df)

    # Relative MAE increase
    if ref["mae"] == 0:
        mae_change = 0.0 if cur["mae"] == 0 else float("inf")
    else:
        mae_change = (cur["mae"] - ref["mae"]) / ref["mae"]

    performance_degraded = mae_change > degradation_threshold

    # Statistical test on residual distributions
    ks_stat, p_value = ks_2samp(
        ref["errors"],
        cur["errors"]
    )

    residual_drift = bool(p_value < alpha)

    return {
        "reference": {
            "mae": ref["mae"],
            "wape": ref["wape"],
            "bias": ref["bias"],
        },
        "current": {
            "mae": cur["mae"],
            "wape": cur["wape"],
            "bias": cur["bias"],
        },
        "mae_change_pct": float(mae_change * 100),
        # "performance_degraded": bool(performance_degraded),
        # "residual_drift": residual_drift,
        # "possible_concept_drift": bool(
        #     performance_degraded and residual_drift
        # ),
        "ks_statistic": float(ks_stat),
        "p_value": float(p_value),
    }