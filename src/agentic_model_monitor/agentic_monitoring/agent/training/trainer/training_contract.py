
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.model_selection import (
    GridSearchCV,
    ParameterGrid,
    TimeSeriesSplit,
    train_test_split,
)
from sklearn.metrics import mean_squared_error
from sklearn.linear_model import Lasso, Ridge
from sklearn.ensemble import RandomForestRegressor
from xgboost import XGBRegressor
from IPython.display import display  # to replace


from io import BytesIO
from google.cloud import storage


import wandb
import joblib
import json

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, ValidationError, model_validator
import os
from ...tools.impersonation import impersonate



# Model and parameter configuration schema the agent should follow
class TrainingConfig(BaseModel):
    model_name: Literal["lasso","ridge", "random_forest", "xgboost"]

    model_params: dict[str, Any] = Field(default_factory=dict)

    param_grid: dict[str, list[Any]]

    cv_splits: int = Field(default=4, ge=2)

    @field_validator("param_grid")
    @classmethod
    def validate_param_grid(cls, value):
        if not value:
            raise ValueError("param_grid cannot be empty")

        for param, values in value.items():
            if not isinstance(values, list) or not values:
                raise ValueError(
                    f"{param} must contain a nonempty list"
                )

            for item in values:
                if (
                    item is not None
                    and (
                        not isinstance(item, (str, int, float, bool))
                        or (
                            isinstance(item, float)
                            and not np.isfinite(item)
                        )
                    )
                ):
                    raise ValueError(
                        f"Unsupported hyperparameter value for {param}"
                    )

        return value



class RunConfig(TrainingConfig):
    experiment_id :str | None = None ######################same here
    target_column: str
    time_column: str | None = None

    preprocessor_config: dict[str, object]  #prabhdeep should implement a pydantic class to checking this preprocessor config or i can replace dict[str, object] with a dedicated Pydantic model that validates each preprocessing field individually

    output_prefix: str = "training-runs"
    wandb_project: str

    @model_validator(mode="after")
    def validate_run(self):

        if not self.preprocessor_config:
            raise ValueError("preprocessor_config cannot be empty")

        if not self.target_column:
            raise ValueError("target_column cannot be empty")


        return self
    
