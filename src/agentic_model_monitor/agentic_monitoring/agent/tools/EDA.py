import numpy as np
import pandas as pd

from agents import function_tool, RunContextWrapper
from statsmodels.stats.outliers_influence import (
    variance_inflation_factor,
)
import json
from ..tools.raw_data import get_supabase_data
from ..schemas.monitoring_context_spec import MonitoringContext
from..schemas.base_features import base_feat 
from ..training.utilities.llm_utility_tools.read_reference_model import load_pipeline_from_gcs
from ..training.sample_preprocessor import CyclicalEncoder
from ..schemas.memory_spec import IncidentMemory
import json
import numpy as np
import pandas as pd

from statsmodels.stats.outliers_influence import (
    variance_inflation_factor
)


def analyze_features(
    df: pd.DataFrame,
    target: str,
    correlation_threshold: float = 0.85,
    vif_threshold: float = 5.0,
    max_correlation_pairs: int = 50,
    max_target_correlations: int = 30,
    max_vif_results: int = 30,
    max_diagnostic_features: int = 50,
) -> dict:
    """
    Perform EDA to support agent-driven feature engineering.

    Reports:
        - Descriptive statistics
        - Constant and missing features
        - Highly correlated feature pairs
        - Strong and weak target correlations
        - Multicollinearity and VIF diagnostics

    Does not automatically add or remove features.
    """

    # ==================================================
    # 1. Validate inputs
    # ==================================================

    features = list(dict.fromkeys(base_feat))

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
    ) < 0:
        raise ValueError("Output limits cannot be negative.")

    columns = features + [target]

    missing = [
        col for col in columns
        if col not in df.columns
    ]

    if missing:
        raise ValueError(f"Columns not found: {missing}")

    data = df[columns].copy()

    if data.empty:
        raise ValueError("Input dataset is empty.")

    # ==================================================
    # 2. Descriptive statistics
    # ==================================================

    descriptive = {}

    for col in columns:

        series = data[col]

        is_numeric = pd.api.types.is_numeric_dtype(series)

        if is_numeric:
            series = pd.to_numeric(
                series,
                errors="coerce",
            ).replace([np.inf, -np.inf], np.nan)

        stats = {
            "dtype": str(data[col].dtype),
            "count": int(series.count()),
            "missing_count": int(series.isna().sum()),
            "missing_pct": round(
                float(series.isna().mean() * 100), 4
            ),
            "unique_count": int(series.nunique()),
        }

        if is_numeric:

            valid = series.dropna()

            stats.update({
                "mean": float(valid.mean())
                if len(valid) else None,

                "std": float(valid.std())
                if len(valid) > 1 else None,

                "min": float(valid.min())
                if len(valid) else None,

                "q25": float(valid.quantile(0.25))
                if len(valid) else None,

                "median": float(valid.median())
                if len(valid) else None,

                "q75": float(valid.quantile(0.75))
                if len(valid) else None,

                "max": float(valid.max())
                if len(valid) else None,

                "zero_pct": round(
                    float((valid == 0).mean() * 100), 4
                ) if len(valid) else None,
            })

        else:

            stats["top_categories"] = {
                str(k): int(v)
                for k, v in
                series.value_counts().head(10).items()
            }

        descriptive[col] = stats

    # ==================================================
    # 3. Data quality diagnostics
    # ==================================================

    constant_features = [
        col for col in features
        if descriptive[col]["unique_count"] == 1
    ]

    entirely_missing_features = [
        col for col in features
        if descriptive[col]["count"] == 0
    ]

    missing_features = [
        {
            "feature": col,
            "missing_pct": descriptive[col]["missing_pct"],
        }
        for col in features
        if descriptive[col]["missing_count"] > 0
    ]

    missing_features.sort(
        key=lambda x: x["missing_pct"],
        reverse=True,
    )

    # ==================================================
    # 4. Select numerical features
    # ==================================================

    numeric_features = [
        col for col in features
        if pd.api.types.is_numeric_dtype(data[col])
    ]

    categorical_features = [
        col for col in features
        if col not in numeric_features
    ]

    numeric_data = (
        data[numeric_features]
        .replace([np.inf, -np.inf], np.nan)
        .apply(pd.to_numeric, errors="coerce")
        .astype(float)
    )

    # ==================================================
    # 5. Feature-to-feature correlations
    # ==================================================

    correlation_matrix = numeric_data.corr(
        method="pearson",
        min_periods=3,
    )

    corr_values = correlation_matrix.to_numpy()

    # Only select upper-triangle correlations
    # exceeding the configured threshold.

    rows, cols = np.where(
        np.triu(
            np.abs(corr_values) >= correlation_threshold,
            k=1,
        )
    )

    total_high_correlation_pairs = len(rows)

    # Rank correlations before creating dictionaries.
    # This avoids creating potentially millions of
    # Python dictionaries.

    correlation_scores = np.abs(
        corr_values[rows, cols]
    )

    sorted_indices = np.argsort(
        -correlation_scores
    )[:max_correlation_pairs]

    correlation_pairs = []

    for idx in sorted_indices:

        i = rows[idx]
        j = cols[idx]

        correlation_pairs.append({
            "feature_a": numeric_features[i],
            "feature_b": numeric_features[j],
            "correlation": round(
                float(corr_values[i, j]), 4
            ),
        })

    # ==================================================
    # 6. Feature-to-target correlations
    # ==================================================

    target_correlations = []

    if pd.api.types.is_numeric_dtype(data[target]):

        target_series = pd.to_numeric(
            data[target],
            errors="coerce",
        ).replace([np.inf, -np.inf], np.nan)

        for feature in numeric_features:

            valid = pd.concat(
                [numeric_data[feature], target_series],
                axis=1,
            ).dropna()

            corr = (
                valid.iloc[:, 0].corr(valid.iloc[:, 1])
                if len(valid) >= 3
                else np.nan
            )

            if np.isfinite(corr):

                target_correlations.append({
                    "feature": feature,
                    "pearson": float(corr),
                    "sample_size": len(valid),
                })

    target_correlations.sort(
        key=lambda x: abs(x["pearson"]),
        reverse=True,
    )

    strong_target_correlations = (
        target_correlations[:max_target_correlations]
    )

    weak_target_correlations = sorted(
        target_correlations,
        key=lambda x: abs(x["pearson"]),
    )[:max_target_correlations]

    # Lookup table for target correlations

    target_corr_lookup = {
        item["feature"]: round(item["pearson"], 4)
        for item in target_correlations
    }

    # Enrich correlated feature pairs with evidence
    # to help the agent compare redundant features.

    for pair in correlation_pairs:

        feature_a = pair["feature_a"]
        feature_b = pair["feature_b"]

        pair["feature_a_target_correlation"] = (
            target_corr_lookup.get(feature_a)
        )

        pair["feature_b_target_correlation"] = (
            target_corr_lookup.get(feature_b)
        )

        pair["feature_a_missing_pct"] = (
            descriptive[feature_a]["missing_pct"]
        )

        pair["feature_b_missing_pct"] = (
            descriptive[feature_b]["missing_pct"]
        )

    # ==================================================
    # 7. Variance Inflation Factor (VIF)
    # ==================================================

    vif_results = []

    vif_diagnostics = {
        "status": "SKIPPED",
        "reason": "Insufficient nonconstant numeric features",
    }

    X = numeric_data.copy()

    # Exclude constant and entirely missing columns

    X = X.loc[:, X.nunique(dropna=True) > 1]

    if X.shape[1] >= 2:

        # Median imputation

        X = X.fillna(X.median())

        # Standardization improves numerical conditioning

        std = X.std(ddof=0)

        valid_columns = std[
            (std > 0) & np.isfinite(std)
        ].index

        X = X[valid_columns]

        X = (X - X.mean()) / X.std(ddof=0)

        if X.shape[1] >= 2:

            # Construct design matrix with intercept

            values = np.column_stack([
                np.ones(len(X)),
                X.to_numpy(dtype=float),
            ])

            n_rows, n_cols = values.shape

            if not np.isfinite(values).all():

                vif_diagnostics = {
                    "status": "SKIPPED",
                    "reason": "Nonfinite values in design matrix",
                }

            else:

                rank = int(
                    np.linalg.matrix_rank(values)
                )

                vif_diagnostics = {
                    "row_count": n_rows,
                    "feature_count": n_cols - 1,
                    "column_count_with_intercept": n_cols,
                    "matrix_rank": rank,
                    "rank_deficient": bool(rank < n_cols),
                    "rank_deficiency": n_cols - rank,
                    "observations_per_feature": round(
                        n_rows / (n_cols - 1), 4
                    ),
                }

                if n_rows <= n_cols or rank < n_cols:

                    vif_diagnostics.update({
                        "status": "SKIPPED",

                        "reason": (
                            "Insufficient observations or "
                            "linear dependencies among "
                            "features."
                        ),

                        "recommendation": (
                            "Investigate redundant features "
                            "and reduce dimensionality before "
                            "recalculating standard VIF."
                        ),
                    })

                else:

                    # Calculate VIF only when the design
                    # matrix has sufficient observations
                    # and full column rank.

                    for i, feature in enumerate(
                        X.columns, start=1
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
                            ZeroDivisionError,
                        ):

                            vif = float("nan")

                        vif_results.append({
                            "feature": feature,

                            "vif": round(vif, 4)
                            if np.isfinite(vif) else None,

                            "infinite_vif": bool(
                                np.isposinf(vif)
                            ),

                            "high_vif": bool(
                                vif >= vif_threshold
                            ),
                        })

                    vif_diagnostics["status"] = "COMPLETED"

                    vif_diagnostics["failed_feature_count"] = sum(
                        item["vif"] is None
                        and not item["infinite_vif"]
                        for item in vif_results
                    )

    # Sort VIF results from highest to lowest

    vif_results.sort(
        key=lambda x: (
            float("inf")
            if x["infinite_vif"]
            else x["vif"]
            if x["vif"] is not None
            else -1
        ),
        reverse=True,
    )

    high_vif_results = [
        result for result in vif_results
        if result["high_vif"]
    ]

    # ==================================================
    # 8. Select relevant descriptive statistics
    # ==================================================

    diagnostic_features = list(dict.fromkeys(

        constant_features

        + entirely_missing_features

        + [
            x["feature"]
            for x in missing_features[
                :max_diagnostic_features
            ]
        ]

        + [
            x["feature"]
            for x in strong_target_correlations
        ]

        + [
            x["feature"]
            for x in weak_target_correlations
        ]

        + [
            x["feature"]
            for x in high_vif_results[:max_vif_results]
        ]

        + [
            feature
            for pair in correlation_pairs
            for feature in [
                pair["feature_a"],
                pair["feature_b"],
            ]
        ]
    ))

    selected_descriptive = {
        col: descriptive[col]
        for col in diagnostic_features[
            :max_diagnostic_features
        ]
    }

    selected_descriptive[target] = descriptive[target]

    # ==================================================
    # 9. Construct compact output
    # ==================================================

    result = {

        "row_count": len(data),

        "feature_count": len(features),

        "numeric_feature_count": len(numeric_features),

        "categorical_feature_count": len(
            categorical_features
        ),

        "target": target,

        "descriptive_statistics": selected_descriptive,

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
        },

        "feature_correlations": {

            "total_high_correlation_pairs":
                total_high_correlation_pairs,

            "returned_pair_count": len(
                correlation_pairs
            ),

            "pairs": correlation_pairs,
        },

        "target_correlations": {

            "total_valid_correlations": len(
                target_correlations
            ),

            "strongest": strong_target_correlations,

            "weakest": weak_target_correlations,
        },

        "vif": {

            "diagnostics": vif_diagnostics,

            "high_vif_feature_count": len(
                high_vif_results
            ),

            "high_vif_features":
                high_vif_results[:max_vif_results],
        },

        "thresholds": {

            "correlation": correlation_threshold,

            "vif": vif_threshold,
        },

        "output_limits": {

            "correlation_pairs": max_correlation_pairs,

            "target_correlations": max_target_correlations,

            "vif_results": max_vif_results,

            "diagnostic_features": max_diagnostic_features,
        },
    }

    # ==================================================
    # 10. Ensure JSON-safe output
    # ==================================================

    def sanitize(value):

        if isinstance(value, dict):
            return {
                key: sanitize(val)
                for key, val in value.items()
            }

        if isinstance(value, list):
            return [sanitize(val) for val in value]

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
        default=str,
    )

    print(
        f"Feature EDA output: {len(output):,} characters",
        flush=True,
    )

    return result

# @function_tool(strict_mode=False)
def feature_eda(
    ctx: RunContextWrapper[MonitoringContext]
) -> dict:
    """
    Analyze selected production features before designing experiments.

    Use this tool to:
    - Examine descriptive statistics and missing values.
    - Identify highly correlated numeric features.
    - Measure numeric feature relationships with the target.
    - Investigate multicollinearity using VIF.
    - Gather evidence for feature engineering experiments.

    Do not treat correlation as causation or automatically remove
    features. Use the findings to justify experiment proposals.
    """
    return analyze_features(
        df=ctx.context.data,
        target="sales_quantity",
    )

if main := __name__ == "__main__":
    import os
    SUPABASE_URL= os.environ.get("SUPABASE_URL")
    SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    # Load data once
    data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY)
    # Shared context for agent tools
    #load reference model:
    baseline = load_pipeline_from_gcs()
    # print(list(baseline.feature_names_in_))
    runtime_context = RunContextWrapper(MonitoringContext(data=data, incident=123,reference_model=baseline,
                                        memory=IncidentMemory(
                                        incident_id='123',
                                        model_version="production_latest",
                                    )))
    feature_eda(runtime_context)
feature_eda = function_tool(feature_eda,  strict_mode=False)