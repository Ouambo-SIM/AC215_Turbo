from dataclasses import dataclass
import pandas as pd
from sklearn.pipeline import Pipeline
# @dataclass
# class TrainingResult:                                               ##########################################
#     model: Pipeline
#     metrics: dict                  
#     folds: pd.DataFrame            # can get from cv_results, so remove recommended     #####################################
#     selected_alpha: float | None   # to replace with  metrics: dict
#     feature_columns: list[str]     # to change to hyperparameters: dict
#     transformations: list          # to replace with cv_results: pd.DataFrame

@dataclass
class TrainingResult:
    experiment_id: str
    model: Pipeline
    metrics: dict
    hyperparameters: dict
    cv_results: pd.DataFrame
    model_gcs_uri: str
