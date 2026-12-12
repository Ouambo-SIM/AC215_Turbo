from agents import RunContextWrapper, function_tool
from ..schemas.monitoring_context_spec import MonitoringContext
@function_tool
def get_incident_memory(
    ctx: RunContextWrapper[MonitoringContext],
) -> dict:
    return ctx.context.memory.model_dump(mode="json")