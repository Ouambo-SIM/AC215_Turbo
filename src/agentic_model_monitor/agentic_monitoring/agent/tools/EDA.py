import json
import numpy as np
import pandas as pd

from agents import function_tool, RunContextWrapper

from statsmodels.stats.outliers_influence import (
    variance_inflation_factor,
)

from ..schemas.monitoring_context_spec import MonitoringContext
from ..schemas.base_features import base_feat


def analyze_features(
    df: pd.DataFrame,
    target: str,
    features: list[str] | None = None,
    correlation_threshold: float = 0.85,
    vif_threshold: float = 5.0,
    max_correlation_pairs: int = 15,
    max_target_correlations: int = 10,
    max_vif_results: int = 10,
    max_diagnostic_features: int = 15,
    max_vif_features: int = 50,
) -> dict:
    """
    Perform compact exploratory data analysis to support
    agent-driven feature engineering.

    Reports:
        - Missing and constant features
        - Highly correlated numerical feature pairs
        - Strongest and weakest valid target correlations
        - Multicollinearity and VIF diagnostics

    Does not automatically add or remove features.
    """

    # ==================================================
    # 1. Validate inputs
    # ==================================================

    features = list(dict.fromkeys(
        base_feat if features is None else features
    ))

    if not features:
        raise ValueError("At least one feature is required.")

    if target in features:
        raise ValueError("Target cannot be included in features.")

    if not 0 <= correlation_threshold <= 1:
        raise ValueError("Invalid correlation threshold.")

    if vif_threshold < 1:
        raise ValueError("VIF threshold must be at least 1.")

    if min(
        max_correlation_pairs,
        max_target_correlations,
        max_vif_results,
        max_diagnostic_features,
        max_vif_features,
    ) < 0:
        raise ValueError("Output limits cannot be negative.")

    if df.empty:
        raise ValueError("Input dataset is empty.")

    columns = features + [target]

    missing_columns = [
        col for col in columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Columns not found: {missing_columns}"
        )

    data = df[columns].copy()

    # ==================================================
    # 2. Identify numerical and categorical features
    # ==================================================

    numeric_features = [
        col for col in features
        if pd.api.types.is_numeric_dtype(data[col])
    ]

    categorical_features = [
        col for col in features
        if col not in numeric_features
    ]

    # Treat infinite numerical values as missing

    for col in numeric_features + [target]:

        if pd.api.types.is_numeric_dtype(data[col]):

            data[col] = data[col].replace(
                [np.inf, -np.inf],
                np.nan
            )

    # ==================================================
    # 3. Data quality diagnostics
    # ==================================================

    unique_counts = data[features].nunique(dropna=True)

    missing_counts = data[features].isna().sum()

    missing_pct = (
        data[features].isna().mean() * 100
    )

    constant_features = [
        col for col in features
        if unique_counts[col] == 1
    ]

    entirely_missing_features = [
        col for col in features
        if unique_counts[col] == 0
    ]

    missing_features = [
        {
            "feature": col,
            "missing_pct": round(
                float(missing_pct[col]), 4
            )
        }
        for col in features
        if missing_counts[col] > 0
    ]

    missing_features.sort(
        key=lambda x: x["missing_pct"],
        reverse=True
    )

    # Exclude constant and entirely missing features
    # from correlation and VIF calculations.

    valid_numeric_features = [
        col for col in numeric_features
        if unique_counts[col] > 1
    ]

    numeric_data = (
        data[valid_numeric_features]
        .apply(pd.to_numeric, errors="coerce")
        .astype(float)
    )

    # ==================================================
    # 4. Feature-to-target correlations
    # ==================================================

    target_correlations = []

    if pd.api.types.is_numeric_dtype(data[target]):

        target_series = pd.to_numeric(
            data[target],
            errors="coerce"
        )

        for feature in valid_numeric_features:

            valid = pd.concat(
                [numeric_data[feature], target_series],
                axis=1
            ).dropna()

            if len(valid) < 3:
                continue

            corr = valid.iloc[:, 0].corr(
                valid.iloc[:, 1]
            )

            if np.isfinite(corr):

                target_correlations.append({
                    "feature": feature,
                    "pearson": round(float(corr), 4),
                    "sample_size": len(valid)
                })

    target_correlations.sort(
        key=lambda x: abs(x["pearson"]),
        reverse=True
    )

    strong_target_correlations = (
        target_correlations[:max_target_correlations]
    )

    weak_target_correlations = sorted(
        target_correlations,
        key=lambda x: abs(x["pearson"])
    )[:max_target_correlations]

    target_corr_lookup = {
        item["feature"]: item["pearson"]
        for item in target_correlations
    }

    # ==================================================
    # 5. Feature-to-feature correlations
    # ==================================================

    correlation_pairs = []

    total_high_correlation_pairs = 0

    if len(valid_numeric_features) >= 2:

        correlation_matrix = numeric_data.corr(
            method="pearson",
            min_periods=3
        )

        corr_values = correlation_matrix.to_numpy()

        rows, cols = np.where(
            np.triu(
                np.abs(corr_values)
                >= correlation_threshold,
                k=1
            )
        )

        total_high_correlation_pairs = len(rows)

        correlation_scores = np.abs(
            corr_values[rows, cols]
        )

        sorted_indices = np.argsort(
            -correlation_scores
        )[:max_correlation_pairs]

        for idx in sorted_indices:

            i = rows[idx]
            j = cols[idx]

            feature_a = valid_numeric_features[i]
            feature_b = valid_numeric_features[j]

            correlation_pairs.append({
                "feature_a": feature_a,
                "feature_b": feature_b,
                "correlation": round(
                    float(corr_values[i, j]), 4
                ),
                "target_corr_a": target_corr_lookup.get(
                    feature_a
                ),
                "target_corr_b": target_corr_lookup.get(
                    feature_b
                )
            })

    # ==================================================
    # 6. Multicollinearity and VIF
    # ==================================================

    vif_results = []

    vif_diagnostics = {
        "status": "SKIPPED",
        "reason": "Insufficient nonconstant numerical features."
    }

    X = numeric_data.copy()

    if X.shape[1] >= 2:

        # Median imputation for diagnostics only

        X = X.fillna(X.median())

        std = X.std(ddof=0)

        valid_columns = std[
            (std > 0) & np.isfinite(std)
        ].index

        X = X[valid_columns]

        if X.shape[1] >= 2:

            # Standardize for numerical stability

            X = (X - X.mean()) / X.std(ddof=0)

            values = np.column_stack([
                np.ones(len(X)),
                X.to_numpy(dtype=float)
            ])

            n_rows, n_cols = values.shape

            vif_diagnostics = {
                "row_count": n_rows,
                "feature_count": n_cols - 1,
                "observations_per_feature": round(
                    n_rows / (n_cols - 1), 4
                )
            }

            if not np.isfinite(values).all():

                vif_diagnostics.update({
                    "status": "SKIPPED",
                    "reason": "Nonfinite design matrix."
                })

            elif n_rows <= n_cols:

                vif_diagnostics.update({
                    "status": "SKIPPED",
                    "reason": (
                        "Insufficient observations relative "
                        "to the number of features."
                    )
                })

            elif X.shape[1] > max_vif_features:

                vif_diagnostics.update({
                    "status": "SKIPPED",
                    "reason": (
                        f"VIF computation exceeds the configured "
                        f"limit of {max_vif_features} features."
                    )
                })

            else:

                rank = int(
                    np.linalg.matrix_rank(values)
                )

                vif_diagnostics.update({
                    "matrix_rank": rank,
                    "rank_deficient": rank < n_cols,
                    "rank_deficiency": n_cols - rank
                })

                if rank < n_cols:

                    vif_diagnostics.update({
                        "status": "SKIPPED",
                        "reason": (
                            "Linear dependencies exist among "
                            "numerical features."
                        ),
                        "recommendation": (
                            "Investigate redundant features before "
                            "recalculating conventional VIF."
                        )
                    })

                else:

                    for i, feature in enumerate(
                        X.columns,
                        start=1
                    ):

                        try:

                            vif = float(
                                variance_inflation_factor(
                                    values, i
                                )
                            )

                        except (
                            ValueError,
                            np.linalg.LinAlgError,
                            ZeroDivisionError
                        ):

                            vif = float("nan")

                        vif_results.append({
                            "feature": feature,
                            "vif": (
                                round(vif, 4)
                                if np.isfinite(vif)
                                else None
                            ),
                            "infinite_vif": bool(
                                np.isposinf(vif)
                            ),
                            "high_vif": bool(
                                vif >= vif_threshold
                            )
                        })

                    vif_diagnostics["status"] = "COMPLETED"

                    vif_diagnostics["failed_feature_count"] = sum(
                        item["vif"] is None
                        and not item["infinite_vif"]
                        for item in vif_results
                    )

    vif_results.sort(
        key=lambda x: (
            float("inf")
            if x["infinite_vif"]
            else x["vif"]
            if x["vif"] is not None
            else -1
        ),
        reverse=True
    )

    high_vif_results = [
        item for item in vif_results
        if item["high_vif"]
    ]

    # ==================================================
    # 7. Compact categorical feature profiling
    # ==================================================

    categorical_profile = []

    for feature in categorical_features[
        :max_diagnostic_features
    ]:

        categorical_profile.append({
            "feature": feature,
            "unique_count": int(
                unique_counts[feature]
            ),
            "missing_pct": round(
                float(missing_pct[feature]), 4
            )
        })

    # ==================================================
    # 8. Construct compact agent output
    # ==================================================

    result = {
        "row_count": len(data),

        "feature_count": len(features),

        "numeric_feature_count": len(numeric_features),

        "categorical_feature_count": len(
            categorical_features
        ),

        "nonconstant_numeric_feature_count": len(
            valid_numeric_features
        ),

        "target": target,

        "data_quality": {

            "constant_feature_count": len(
                constant_features
            ),

            "constant_features": constant_features[
                :max_diagnostic_features
            ],

            "entirely_missing_feature_count": len(
                entirely_missing_features
            ),

            "entirely_missing_features":
                entirely_missing_features[
                    :max_diagnostic_features
                ],

            "missing_feature_count": len(
                missing_features
            ),

            "features_with_missing_values":
                missing_features[
                    :max_diagnostic_features
                ],

            "target_missing_count": int(
                data[target].isna().sum()
            )
        },

        "categorical_profile": categorical_profile,

        "feature_correlations": {

            "threshold": correlation_threshold,

            "total_high_correlation_pairs":
                total_high_correlation_pairs,

            "returned_pair_count": len(
                correlation_pairs
            ),

            "pairs": correlation_pairs
        },

        "target_correlations": {

            "total_valid_correlations": len(
                target_correlations
            ),

            "strongest": strong_target_correlations,

            "weakest": weak_target_correlations
        },

        "vif": {

            "threshold": vif_threshold,

            "diagnostics": vif_diagnostics,

            "high_vif_feature_count": (
                len(high_vif_results)
                if vif_diagnostics["status"] == "COMPLETED"
                else None
            ),

            "high_vif_features":
                high_vif_results[:max_vif_results]
        },

        "interpretation_guidance": [

            "Constant features have undefined Pearson "
            "correlation, not zero correlation.",

            "Constant features in the current window "
            "may vary in other periods.",

            "Weak marginal correlation does not establish "
            "that a feature is irrelevant.",

            "High feature correlation indicates potential "
            "redundancy, not proof that a feature should "
            "be removed.",

            "Skipped VIF does not establish absence "
            "of multicollinearity.",

            "Returned feature lists are limited subsets, "
            "not exhaustive results.",

            "Feature removal must be validated through "
            "controlled experiments.",

            "These diagnostics alone do not establish "
            "model degradation or justify deployment."
        ]
    }

    # ==================================================
    # 9. Ensure JSON-safe output
    # ==================================================

    def sanitize(value):

        if isinstance(value, dict):
            return {
                key: sanitize(val)
                for key, val in value.items()
            }

        if isinstance(value, list):
            return [
                sanitize(val)
                for val in value
            ]

        if isinstance(value, (float, np.floating)):
            return (
                float(value)
                if np.isfinite(value)
                else None
            )

        if isinstance(value, np.integer):
            return int(value)

        if isinstance(value, np.bool_):
            return bool(value)

        return value

    result = sanitize(result)

    output = json.dumps(
        result,
        allow_nan=False,
        separators=(",", ":")
    )

    print(
        f"Feature EDA output: {len(output):,} characters",
        flush=True
    )

    return result


# ==================================================
# Agent tool
# ==================================================

def feature_eda(
    ctx: RunContextWrapper[MonitoringContext]
) -> dict:
    """
    Analyze production features to support controlled
    feature engineering experiments.

    Returns compact diagnostics covering:

    - Constant and missing features.
    - Highly correlated numerical feature pairs.
    - Strongest and weakest valid target correlations.
    - Multicollinearity and VIF diagnostics.

    Use these findings to justify feature engineering.

    Do not interpret constant features as having zero
    correlation with the target.

    Do not automatically remove features based solely
    on correlation or VIF.

    Preserve production features for same-model retraining.

    If experimentation is justified, follow the approved
    experiment policy and use run_experiment to execute
    the appropriate experiment.
    """

    reference_model = ctx.context.reference_model

    if hasattr(reference_model, "feature_names_in_"):

        features = list(
            reference_model.feature_names_in_
        )

    else:

        features = list(base_feat)

    result = analyze_features(
        df=ctx.context.data,
        target="sales_quantity",
        features=features
    )

    return result


# ==================================================
# Local testing
# ==================================================

if __name__ == "__main__":

    import os

    from ..tools.raw_data import get_supabase_data

    from ..training.utilities.llm_utility_tools.read_reference_model import (
        load_pipeline_from_gcs
    )

    from ..schemas.memory_spec import IncidentMemory

    SUPABASE_URL = os.environ.get(
        "SUPABASE_URL"
    )

    SUPABASE_KEY = os.environ.get(
        "SUPABASE_SERVICE_ROLE_KEY"
    )

    data = get_supabase_data(
        SUPABASE_URL,
        SUPABASE_KEY
    )

    baseline = load_pipeline_from_gcs()

    runtime_context = RunContextWrapper(
        MonitoringContext(
            data=data,
            incident=123,
            reference_model=baseline,
            memory=IncidentMemory(
                incident_id="123",
                model_version="production_latest"
            )
        )
    )

    result = feature_eda(runtime_context)

    print(
        json.dumps(result, indent=2)
    )


# ==================================================
# Register agent tool
# ==================================================

feature_eda = function_tool(
    feature_eda,
    strict_mode=False
)