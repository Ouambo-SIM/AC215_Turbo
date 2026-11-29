from dataclasses import dataclass, field
import pandas as pd
from sklearn.pipeline import Pipeline
from ..schemas.training_result_spec import TrainingResult
from ..schemas.memory_spec import IncidentMemory


@dataclass
class MonitoringContext:
    data: pd.DataFrame
    incident: str
    memory: IncidentMemory
    reference_model:Pipeline
    training_results: dict[str, TrainingResult] = field(
        default_factory=dict
    )