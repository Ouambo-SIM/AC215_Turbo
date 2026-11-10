"""Agents SDK tools over pandas data. DataFrames stay in Python closures."""
import json
import pandas as pd
from .raw_data import get_supabase_data
from agents import function_tool



@function_tool
def data_profile() -> str:
    """Summarize incoming transformed features, types and missing values."""
    df = get_supabase_data()
    result = {
        "rows": len(df),
        "columns": list(df.columns),
        "missing_by_column": df.isna().sum().to_dict(),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
    }
    return json.dumps(result, default=str)
