import json

from agents import function_tool, RunContextWrapper
from ..schemas.monitoring_context_spec import MonitoringContext


def data_profile(ctx: RunContextWrapper[MonitoringContext]) -> str:
    """Compact production data profile for LLM monitoring."""
    df = ctx.context.data
    model = ctx.context.reference_model

    expected = list(getattr(model, "feature_names_in_", [])) if model is not None else []
    missing_features = [feature for feature in expected if feature not in df.columns]
    available = [feature for feature in expected if feature in df.columns]
    selected = df[available] if expected else df

    missing_counts = selected.isna().sum()
    affected = missing_counts[missing_counts > 0].sort_values(ascending=False)

    result = {
        "rows": len(df),
        "total_columns": len(df.columns),
        "selected_columns": len(selected.columns),
        "expected_feature_count": len(expected),
        "available_feature_count": len(available),
        "missing_feature_count": len(missing_features),
        "missing_feature_examples": missing_features[:15],
        "production_feature_compatible": not missing_features,
        "columns_with_missing_values": len(affected),
        "total_missing_cells": int(missing_counts.sum()),
        "top_missing_columns": {
            str(k): int(v) for k, v in affected.head(15).items()
        },
        "dtype_summary": {
            str(k): int(v) for k, v in selected.dtypes.astype(str).value_counts().items()
        },
    }

    return json.dumps(result, default=str)


data_profile = function_tool(data_profile)
