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
    degradation_threshold: float = 0.15,
    alpha: float = 0.05,
    min_samples: int = 30,
) -> dict:
    """Measure production-model degradation using actual labels and predictions.

    Calls the fitted production model on the monitoring feature rows (never
    substitutes a lag feature for a label or treats sales as predictions).
    Returns MAE, WAPE, bias, RMSE, temporal change, and residual KS evidence.
    Requires observed sales_quantity for the corresponding forecast rows.
    """
    from ..production_performance import measure_production_performance

    return measure_production_performance(
        ctx.context.reference_model,
        ctx.context.data,
        degradation_threshold=degradation_threshold,
        alpha=alpha,
        min_samples=min_samples,
    )
