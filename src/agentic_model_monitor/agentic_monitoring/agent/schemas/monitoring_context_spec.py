from dataclasses import dataclass, field
import pandas as pd

from ..schemas.training_result_spec import TrainingResult
from ..schemas.memory_spec import IncidentMemory


@dataclass
class MonitoringContext:
    data: pd.DataFrame
    incident: str
    memory: IncidentMemory

    training_results: dict[str, TrainingResult] = field(
        default_factory=dict
    )