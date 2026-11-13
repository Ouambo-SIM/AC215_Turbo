import numpy as np
import pandas as pd

from agents import function_tool, RunContextWrapper
from statsmodels.stats.outliers_influence import (
    variance_inflation_factor,
)
from ..schemas.experiment_spec import ExperimentSpec
from ..schemas.monitoring_context_spec import MonitoringContext


def analyze_features(
    df: pd.DataFrame,
    features: list[str],
    target: str,
    correlation_threshold: float = 0.85,
    vif_threshold: float = 5.0,
) -> dict:
    """
    Perform EDA on selected features.

    Returns descriptive statistics, missingness, feature correlations,
    target correlations, high-correlation pairs, and VIF diagnostics.

    The function reports evidence without automatically selecting
    or removing features.
    """

    columns = list(dict.fromkeys(features + [target]))
    missing = [col for col in columns if col not in df.columns]

    if missing:
        raise ValueError(f"Columns not found: {missing}")

    if target in features:
        raise ValueError("Target cannot be included in features.")

    if not features:
        raise ValueError("At least one feature is required.")

    data = df[columns].copy()

    # 1. Descriptive statistics
    descriptive = {}

    for col in columns:
        series = data[col]

        stats = {
            "dtype": str(series.dtype),
            "count": int(series.count()),
            "missing_count": int(series.isna().sum()),
            "missing_pct": float(series.isna().mean() * 100),
            "unique_count": int(series.nunique()),
        }

        if pd.api.types.is_numeric_dtype(series):
            numeric = pd.to_numeric(series, errors="coerce")
            numeric = numeric.replace([np.inf, -np.inf], np.nan)
            valid = numeric.dropna()

            stats.update({
                "mean": float(valid.mean()) if len(valid) else None,
                "std": float(valid.std()) if len(valid) > 1 else None,
                "min": float(valid.min()) if len(valid) else None,
                "q25": float(valid.quantile(0.25)) if len(valid) else None,
                "median": float(valid.median()) if len(valid) else None,
                "q75": float(valid.quantile(0.75)) if len(valid) else None,
                "max": float(valid.max()) if len(valid) else None,
                "zero_pct": float((valid == 0).mean() * 100)
                if len(valid) else None,
            })
        else:
            stats["top_categories"] = {
                str(k): int(v)
                for k, v in series.value_counts().head(10).items()
            }

        descriptive[col] = stats

    # 2. Numeric feature selection
    numeric_features = [
        col for col in features
        if pd.api.types.is_numeric_dtype(data[col])
    ]

    numeric_data = (
        data[numeric_features]
        .replace([np.inf, -np.inf], np.nan)
        .apply(pd.to_numeric, errors="coerce")
    )

    # 3. Feature-to-feature correlation
    correlation_matrix = numeric_data.corr(method="pearson")

    correlation_pairs = []

    for i, feature_a in enumerate(numeric_features):
        for feature_b in numeric_features[i + 1:]:
            corr = correlation_matrix.loc[feature_a, feature_b]

            if pd.notna(corr):
                correlation_pairs.append({
                    "feature_a": feature_a,
                    "feature_b": feature_b,
                    "correlation": float(corr),
                    "high_correlation": bool(
                        abs(corr) >= correlation_threshold
                    ),
                })

    correlation_pairs.sort(
        key=lambda x: abs(x["correlation"]),
        reverse=True,
    )

    # 4. Feature-to-target correlation
    target_correlations = []

    if pd.api.types.is_numeric_dtype(data[target]):
        target_series = pd.to_numeric(
            data[target], errors="coerce"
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

            target_correlations.append({
                "feature": feature,
                "pearson": float(corr) if pd.notna(corr) else None,
                "sample_size": len(valid),
            })

        target_correlations.sort(
            key=lambda x: abs(x["pearson"])
            if x["pearson"] is not None else -1,
            reverse=True,
        )

    # 5. Variance Inflation Factor
    vif_results = []

    if len(numeric_features) >= 2:
        X = numeric_data.copy()

        # Exclude constant or entirely missing columns
        X = X.loc[:, X.nunique(dropna=True) > 1]

        if len(X.columns) >= 2:
            X = X.fillna(X.median())

            # Add intercept for standard VIF calculation
            X.insert(0, "_intercept", 1.0)

            for i, feature in enumerate(X.columns):
                if feature == "_intercept":
                    continue

                try:
                    vif = float(
                        variance_inflation_factor(X.values, i)
                    )
                except (ValueError, np.linalg.LinAlgError):
                    vif = float("nan")

                vif_results.append({
                    "feature": feature,
                    "vif": vif if np.isfinite(vif) else None,
                    "infinite_vif": bool(np.isinf(vif)),
                    "high_vif": bool(vif >= vif_threshold),
                })

    return {
        "row_count": len(data),
        "features": features,
        "target": target,
        "descriptive_statistics": descriptive,
        "correlation_matrix": correlation_matrix.where(
            pd.notna(correlation_matrix), None
        ).to_dict(),
        "feature_correlations": correlation_pairs,
        "target_correlations": target_correlations,
        "vif": vif_results,
        "thresholds": {
            "correlation": correlation_threshold,
            "vif": vif_threshold,
        },
    }


@function_tool(strict_mode=False)
def feature_eda(
    ctx: RunContextWrapper[MonitoringContext],
    spec: ExperimentSpec,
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
        features=spec.features,
        target="sales_quantity",
    )