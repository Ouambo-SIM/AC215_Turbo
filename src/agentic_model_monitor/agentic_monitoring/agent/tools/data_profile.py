"""Agents SDK tools over pandas data. DataFrames stay in Python closures."""
import json
from ..schemas.monitoring_context_spec import MonitoringContext
from agents import function_tool,RunContextWrapper

# @function_tool
def data_profile(ctx: RunContextWrapper[MonitoringContext]) -> str:
    """Summarize incoming transformed features, types and missing values."""
    df = ctx.context.data
    base_model  = ctx.context.reference_model
    ref_feat =list(base_model.feature_names_in_)
    df = df[ref_feat]
    result = {
        "rows": len(df),
        "columns": ref_feat,
        "missing_by_column": df.isna().sum().to_dict(),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
    }
    return json.dumps(result, default=str)
if main := __name__ == "__main__":
    import os
    from ..training.utilities.llm_utility_tools.read_reference_model import load_pipeline_from_gcs
    from ..training.sample_preprocessor import CyclicalEncoder
    from ..schemas.memory_spec import IncidentMemory
    from ..tools.raw_data import get_supabase_data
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
    print(data_profile(runtime_context))
data_profile = function_tool(data_profile)