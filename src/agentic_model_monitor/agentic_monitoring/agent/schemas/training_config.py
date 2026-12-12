from typing import Literal, Any, Annotated
from math import prod
from pydantic import BaseModel, Field, ConfigDict, model_validator


class PreprocessorConfig(BaseModel):

    model_config = ConfigDict(extra="forbid")

    lags: list[Annotated[int, Field(gt=0)]] = Field(
        description=(
            "Positive lag periods in days. "
            "Preserve production lag settings for same-model retraining. "
            "Add new lags only when justified by EDA."
        )
    )

    cat_ftrs: list[str] = Field(
        description=(
            "Names of unordered categorical columns requiring one-hot encoding. "
            "Examples: event_name_1, event_type_1, "
            "event_name_2, event_type_2."
        )
    )

    ordinal_ftrs: list[str] = Field(
        description=(
            "Names of categorical columns with an inherent ranking, "
            "such as low, medium, high. "
            "Do not include numerical, month, weekday, or lag features. "
            "Use [] if no ordinal categorical features exist."
        )
    )

    ordinal_cats: list[list[str | int | float]] = Field(
        description=(
            "Ordered category values for each feature in ordinal_ftrs. "
            "Provide one nested list per ordinal feature, in matching order. "
            "Example: [['low', 'medium', 'high']]. "
            "Never invent category values. "
            "Use [] when ordinal_ftrs is empty."
        )
    )

    target_ftr_tolag: list[str] = Field(
        description=(
            "Names of target-related columns from which historical "
            "lag features should be generated. "
            "Use only approved columns and avoid target leakage. "
            "Use [] when no additional target lag generation is required."
        )
    )

    month_ftrs: list[str] = Field(
        description=(
            "Names of month columns requiring cyclical encoding. "
            "Example: ['month']. "
            "Do not include these columns in ordinal_ftrs."
        )
    )

    wday_ftrs: list[str] = Field(
        description=(
            "Names of weekday columns requiring cyclical encoding. "
            "Example: ['wday']. "
            "Do not include these columns in ordinal_ftrs."
        )
    )

    @model_validator(mode="after")
    def validate_ordinal_config(self):

        if len(self.ordinal_ftrs) != len(self.ordinal_cats):
            raise ValueError(
                "ordinal_cats must contain exactly one category "
                "list per feature in ordinal_ftrs."
            )

        if any(not cats for cats in self.ordinal_cats):
            raise ValueError(
                "Ordinal category lists cannot be empty."
            )

        return self


class RunConfig(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False
    )

    model_name: Literal[
        "linear_regression",
        "lasso",
        "ridge",
        "random_forest",
        "xgboost"
    ]

    model_params: dict[str, Any] = Field(
        description="Valid sklearn or XGBoost estimator parameters."
    )

    param_grid: dict[str, list[Any]] = Field(
        description=(
            "Hyperparameter candidates with model__ prefix. "
            "For linear_regression use {}. "
            "For lasso/ridge use model__alpha and model__max_iter. "
            "Maximum 3 parameter combinations."
        )
    )

    cv_splits: int = Field(default=4, ge=2)

    @model_validator(mode="after")
    def validate_grid(self):

        if not self.param_grid and self.model_name != "linear_regression":
            raise ValueError("param_grid cannot be empty.")

        if self.model_name == "linear_regression" and self.param_grid:
            raise ValueError("Linear regression requires an empty grid.")

        for param, values in self.param_grid.items():

            if not param.startswith("model__"):
                raise ValueError(f"Invalid parameter name: {param}")

            if not values:
                raise ValueError(f"{param} cannot have an empty list.")

        if prod(len(v) for v in self.param_grid.values()) > 3:
            raise ValueError("Maximum 3 parameter combinations allowed.")

        return self


class TrainingJobConfig(RunConfig):

    experiment_id: str
    data_uri: str

    target_column: str = "sales_quantity"
    output_prefix: str = "training-runs"
    wandb_project: str = "forecasting-monitoring"

    preprocessor_config: PreprocessorConfig = Field(
        default_factory=lambda: PreprocessorConfig(
            lags=[2],
            cat_ftrs=[
                "event_name_1",
                "event_type_1",
                "event_name_2",
                "event_type_2"
            ],
            ordinal_ftrs=[],
            ordinal_cats=[],
            target_ftr_tolag=[],
            month_ftrs=["month"],
            wday_ftrs=["wday"]
        ),
        frozen=True
    )

    time_column: str | None = Field(
            default=None,
            description=(
                "Timestamp column used for chronological validation. "
                "Use null if data is already chronologically ordered."
            )
        )