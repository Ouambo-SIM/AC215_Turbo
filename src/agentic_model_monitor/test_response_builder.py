
import pandas as pd
from types import SimpleNamespace

from agentic_monitoring.agent.schemas.agent_response_spec import (
    AgentNarrative,
    Recommendation,
    AgentResponse,
)
from agentic_monitoring.agent.schemas.experiment_spec import (
    ExperimentSpec,
)
from agentic_monitoring.agent.schemas.monitoring_context_spec import (
    MonitoringContext,
)
from agentic_monitoring.agent.response_builder import (
    build_agent_response,
)


experiment_id = "202612010328_403f10012171"

# 1. Create an experiment specification
spec = ExperimentSpec.model_validate({
    "experiment_type": "same_model_retraining",
    "hypothesis": "Retraining improves forecast accuracy.",
    "baseline_model": "production_latest",
    "model_family": "lasso",
    "features": [
        "sell_price",
        "wday",
        "month",
        "event_name_1",
        "event_type_1",
        "event_name_2",
        "event_type_2",
    ],
    "training_window_days": 365,
    "validation_strategy": "rolling_origin",
    "forecast_horizon_days": 1,
    "max_trials": 3,
    "training_config": {
        "model_name": "lasso",
        "model_params": {
            "fit_intercept": True,
            "random_state": 90,
        },
        "param_grid": {
            "model__alpha": [0.01, 0.1, 1.0],
            "model__max_iter": [10000],
        },
        "cv_splits": 4,
        "target_column": "sales_quantity",
        "preprocessor_config": {
            "lags": [1],
            "cat_ftrs": [
                "event_name_1",
                "event_type_1",
                "event_name_2",
                "event_type_2",
            ],
            "ordinal_ftrs": [],
            "ordinal_cats": [],
            "target_ftr_tolag": [],
            "month_ftrs": ["month"],
            "wday_ftrs": ["wday"],
        },
        "output_prefix": "training-runs",
        "wandb_project": "forecasting-monitoring",
    },
})

# 2. Simulate the investigation context
context = MonitoringContext(
    data=pd.DataFrame(),
    incident="test_hybrid_response",
    memory=SimpleNamespace(
        model_version="production_latest"
    ),
)

context.experiment_specs[experiment_id] = spec

# Simulate the training result without downloading a model
context.training_results[experiment_id] = SimpleNamespace(
    model_gcs_uri=(
        "gs://training_request_bucket/training-runs/"
        f"{experiment_id}/model.joblib"
    )
)

# 3. Use actual previously measured evaluation metrics
context.evaluation_results[experiment_id] = {
    "baseline": {
        "rmse": 0.9704525281597108,
        "bias": -0.02023915389041014,
    },
    "candidate": {
        "rmse": 0.9177204248420968,
        "bias": 0.03675046313580852,
    },
    "improvement_pct": {
        "rmse": "5.43 %"
    },
    "candidate_better": True,
}

# 4. Simulate a valid LLM narrative
narrative = AgentNarrative(
    executive_summary=(
        "Retraining reduced RMSE on the evaluation dataset. "
        "Further validation is required before deployment."
    ),
    recommendation=Recommendation(
        action="REQUEST_HUMAN_REVIEW",
        summary="Review candidate performance.",
        rationale=(
            "The candidate has lower RMSE, but full "
            "acceptance criteria have not been verified."
        ),
        requires_approval=True,
    ),
)

# 5. Construct the final response
response = build_agent_response(
    narrative=narrative,
    context=context,
)

# 6. Validate the complete response
assert isinstance(response, AgentResponse)
assert len(response.experiments) == 1

experiment = response.experiments[0]

assert experiment.experiment_id == experiment_id
assert experiment.artifact_ref.endswith("/model.joblib")
assert len(experiment.metric_comparison) == 2

rmse = next(
    metric
    for metric in experiment.metric_comparison
    if metric.metric == "rmse"
)

assert abs(rmse.improvement_pct - 5.43377) < 0.01

print(response.model_dump_json(indent=2))

print("\nHYBRID RESPONSE TEST PASSED")


# Simulate a failed or missing evaluation
context.evaluation_results.clear()

response = build_agent_response(
    narrative=narrative,
    context=context,
)

assert len(response.experiments) == 1
assert response.experiments[0].metric_comparison == []
assert response.recommendation.action == "REQUEST_HUMAN_REVIEW"

print("INCOMPLETE EVALUATION TEST PASSED")