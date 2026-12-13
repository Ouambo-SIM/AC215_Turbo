from dataclasses import dataclass, field
import pandas as pd

from ..schemas.training_result_spec import TrainingResult
from ..schemas.memory_spec import IncidentMemory
from ..schemas.experiment_spec import ExperimentSpec

# @dataclass
# class MonitoringContext:
#     data: pd.DataFrame
#     incident: str
#     memory: IncidentMemory

#     training_results: dict[str, TrainingResult] = field(
#         default_factory=dict
#     )

@dataclass
class MonitoringContext:
    data: pd.DataFrame
    incident: str
    memory: IncidentMemory
    reference_model: object | None = None
    monitoring_evidence: dict = field(default_factory=dict)

    training_results: dict[str, TrainingResult] = field(
        default_factory=dict
    )

    experiment_specs: dict[str, ExperimentSpec] = field(
        default_factory=dict
    )

    evaluation_results: dict[str, dict] = field(
        default_factory=dict
    )
