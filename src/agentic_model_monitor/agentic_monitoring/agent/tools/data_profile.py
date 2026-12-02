"""Profile incoming data, including production feature compatibility."""
import json
from agents import function_tool, RunContextWrapper
from ..schemas.monitoring_context_spec import MonitoringContext


def data_profile(ctx: RunContextWrapper[MonitoringContext]) -> str:
    """Summarize rows, missing values, dtypes and production feature availability."""
    df = ctx.context.data
    model = ctx.context.reference_model
    expected = list(getattr(model, "feature_names_in_", [])) if model is not None else []
    missing_features = [feature for feature in expected if feature not in df.columns]
    available = [feature for feature in expected if feature in df.columns]
    selected = df[available] if expected else df
    result = {
        "rows": len(df),
        "columns": list(selected.columns),
        "expected_production_features": expected,
        "missing_production_features": missing_features,
        "production_feature_compatible": not missing_features,
        "missing_by_column": selected.isna().sum().to_dict(),
        "dtypes": {c: str(dtype) for c, dtype in selected.dtypes.items()},
    }
    return json.dumps(result, default=str)


data_profile = function_tool(data_profile)
