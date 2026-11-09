import numpy as np
import pandas as pd
from agents import function_tool
from scipy.stats import ks_2samp, wasserstein_distance, chi2_contingency

@function_tool
def detect_data_drift(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    alpha: float = 0.05,
    categorical_columns=None,
    exclude_columns=None,
) -> str:
    """Compare shared features in reference and current datasets.
    Numeric and categorical features use statistical tests to identify distribution changes.
    Input:
        `reference`: Baseline feature data.
        `current`: New feature data to compare with the baseline.
        `alpha`: Significance threshold for deciding whether drift is detected.
        `categorical_columns`: Optional columns to treat as categorical.
        `exclude_columns`: Optional columns to omit from the comparison.
    Output: A DataFrame containing per-feature test statistics and drift decisions.
    """
    categorical_columns = set(categorical_columns or [])
    exclude_columns = set(exclude_columns or [])

    # Analyze only columns present in both datasets and not explicitly excluded.
    columns = (
        set(reference.columns)
        & set(current.columns)
        - exclude_columns
    )

    results = []

    for col in sorted(columns):
        ref = reference[col].dropna()
        cur = current[col].dropna()

        if len(ref) < 2 or len(cur) < 2:
            continue

        is_numeric = (
            pd.api.types.is_numeric_dtype(reference[col])
            and pd.api.types.is_numeric_dtype(current[col])
            and col not in categorical_columns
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

    return ''.join(results)  