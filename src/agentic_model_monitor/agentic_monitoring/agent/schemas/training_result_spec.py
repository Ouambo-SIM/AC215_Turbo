from dataclasses import dataclass
import pandas as pd
from sklearn.pipeline import Pipeline
@dataclass
class TrainingResult:
    model: Pipeline
    metrics: dict 
    folds: pd.DataFrame
    selected_alpha: float | None
    feature_columns: list[str]
    transformations: list 