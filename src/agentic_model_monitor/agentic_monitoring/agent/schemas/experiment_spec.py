from typing import Literal
from typing import Any
from pydantic import BaseModel,Json, Field, field_validator, ValidationError, model_validator
from ..training.trainer.training_contract import RunConfig

class MetricComparison(BaseModel):
    metric: str
    baseline: float
    candidate: float
    improvement_pct: float | None = None

class FeatureTransformation(BaseModel):
    source_feature: str = Field(
        description="Existing feature to transform, such as price."
    )
    operation: Literal["square", "log1p"] = Field(
        description="Transformation allowed by experiment policy."
    )


class HyperparameterSearch(BaseModel):
    alpha: list[float] = Field(
        default_factory=list,
        description="Approved alpha values for Ridge or Lasso."
    )

# class TrainingConfig(BaseModel):
#     model_name: Literal["lasso","ridge", "random_forest", "xgboost"]

#     model_params: dict[str, Any] = Field(default_factory=dict)

#     param_grid: dict[str, list[Any]]

#     cv_splits: int = Field(default=4, ge=2)

#     @field_validator("param_grid")
#     @classmethod
#     def validate_param_grid(cls, value):
#         if not value:
#             raise ValueError("param_grid cannot be empty")

#         for param, values in value.items():
#             if not isinstance(values, list) or not values:
#                 raise ValueError(
#                     f"{param} must contain a nonempty list"
#                 )

#             for item in values:
#                 if (
#                     item is not None
#                     and (
#                         not isinstance(item, (str, int, float, bool))
#                         or (
#                             isinstance(item, float)
#                             and not np.isfinite(item)
#                         )
#                     )
#                 ):
#                     raise ValueError(
#                         f"Unsupported hyperparameter value for {param}"
#                     )

#         return value

class ExperimentSpec(BaseModel):
    experiment_type: Literal[
        "same_model_retraining",
        "feature_engineering",
        "regularization"
    ] = Field(
        description="Experiment A, B, or C."
    )

    hypothesis: str = Field(
        description="Expected improvement and supporting rationale."
    )

    baseline_model: str = Field(
        description="Current production model version."
    )

    model_family: Literal[
            "ridge",
            "lasso"
    ] = "lasso"

    # Feature selection
    features: list[str] | None = Field(
        default=None,
        description=(
            "Final selected input features. Experiment A must use "
            "production features unchanged. Experiment B starts with "
            "production features and may modify them based on EDA. "
            "Experiment C reuses the selected features from B."
        )
    )

    removed_features: list[str] = Field(
        default_factory=list,
        description="Production features removed based on EDA evidence."
    )

    added_lags: list[int] = Field(
        default_factory=list,
        description="Additional lag days within the policy limit."
    )

    transformations: list[FeatureTransformation] = Field(
        default_factory=list,
        description="Approved feature transformations justified by EDA."
    )

    # Training and validation
    training_window_days: int = Field(default=365, ge=1)

    validation_strategy: Literal[
        "rolling_origin"
    ] = "rolling_origin"

    forecast_horizon_days: Literal[1] = 1

    # Hyperparameter tuning
    hyperparameter_search: HyperparameterSearch = Field(
        default_factory=HyperparameterSearch
    )

    max_trials: int = Field(default=3, ge=1, le=3)

    # Traceability
    evidence_refs: list[str] = Field(
        default_factory=list,
        description="Evidence IDs supporting the experiment design."
    )

    source_experiment_id: str | None = Field(
        default=None,
        description=(
            "Experiment B ID whose selected feature configuration "
            "is reused by Experiment C."
        )
    )
    training_config: RunConfig #Json[Any] = Field(default="{}")    ####################replaced so that the configuration for training always matches required format before job submission

class ExperimentSummary(BaseModel):
    experiment_id: str
    experiment: ExperimentSpec
    summary: str
    metric_comparison: list[MetricComparison] = Field(
        default_factory=list
    )
    artifact_ref: str | None = None
    recovery_evidence: dict[str, Any] | None = None