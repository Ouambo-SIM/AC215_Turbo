"""Agents SDK tools over pandas data. DataFrames stay in Python closures."""
import json
from ..schemas.monitoring_context_spec import MonitoringContext
from agents import function_tool,RunContextWrapper

@function_tool
def data_profile(ctx: RunContextWrapper[MonitoringContext]) -> str:
    """Summarize incoming transformed features, types and missing values."""
    df = ctx.context.data
    result = {
        "rows": len(df),
        "columns": list(df.columns),
        "missing_by_column": df.isna().sum().to_dict(),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
    }
    return json.dumps(result, default=str)
