
from typing import Literal
from pydantic import BaseModel, Field


class Finding(BaseModel):
    category: str
    summary: str
    evidence_refs: list[str] = Field(default_factory=list)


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
        "linear_regression",
        "ridge",
        "lasso"
    ] = "linear_regression"

    # Feature selection
    features: list[str] = Field(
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

    forecast_horizon_days: Literal[28] = 28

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



class AgentDecision(BaseModel):
    incident_id: str
    model_version: str

    decision: Literal[
        "NO_ACTION",
        "CONTINUE_MONITORING",
        "REPAIR_DATA",
        "RUN_EXPERIMENT",
        "REQUEST_HUMAN_REVIEW",
        "ESCALATE"
    ]

    findings: list[Finding] = Field(default_factory=list)

    evidence_refs: list[str] = Field(default_factory=list)

    experiment: ExperimentSpec | None = None

    report: str

    requires_approval: bool = False
