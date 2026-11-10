from dataclasses import dataclass, field
import pandas as pd
from ..schemas.training_result_spec import TrainingResult

@dataclass
class MonitoringContext:
    data: pd.DataFrame
    training_results: dict[str, TrainingResult] = field(
        default_factory=dict
    )