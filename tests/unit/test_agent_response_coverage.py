"""Verify agent response generation independently of live training services."""
import pandas as pd
import pytest

from agentic_monitoring.agent.response_builder import build_agent_response
from agentic_monitoring.agent.schemas.agent_response_spec import AgentNarrative, Recommendation, Finding
from agentic_monitoring.agent.schemas.experiment_spec import ExperimentSpec
from agentic_monitoring.agent.schemas.memory_spec import IncidentMemory
from agentic_monitoring.agent.schemas.monitoring_context_spec import MonitoringContext
from agentic_monitoring.agent.training.trainer.training_contract import RunConfig
from agentic_monitoring.agent.schemas.training_result_spec import TrainingResult


def make_context(evaluation=None):
    memory = IncidentMemory(incident_id="inc-1", model_version="model-v1")
    context = MonitoringContext(data=pd.DataFrame(), incident="inc-1", memory=memory)
    conf = RunConfig(
        model_name="ridge",
        model_params={},
        param_grid={"model__alpha": [1.0]},
        target_column="Sales_Quantity",
        preprocessor_config={"lags": [1, 7]},
        wandb_project="forecasting-monitoring-test",
    )
    context.experiment_specs["exp-1"] = ExperimentSpec(
        experiment_type="regularization", hypothesis="Reduce error", baseline_model="model-v1", training_config=conf
    )
    context.training_results["exp-1"] = TrainingResult(
        experiment_id="exp-1", model=None, metrics={}, hyperparameters={},
        cv_results=pd.DataFrame(), model_gcs_uri="gs://test-bucket/model.joblib"
    )
    if evaluation is not None:
        context.evaluation_results["exp-1"] = evaluation
    return context


def narrative():
    return AgentNarrative(
        executive_summary="Model needs review",
        findings=[Finding(category="drift", summary="Drift observed", severity="warning")],
        recommendation=Recommendation(action="RUN_EXPERIMENT", summary="Evaluate candidate", rationale="Detected shift"),
        evidence_refs=["ev-1"],
    )


def test_response_without_experiments():
    context = make_context()
    context.training_results.clear()
    result = build_agent_response(narrative(), context)
    assert result.incident_id == "inc-1"
    assert result.model_version == "model-v1"
    assert result.experiments == []
    assert result.recommendation.action == "RUN_EXPERIMENT"
    assert result.evidence_refs == ["ev-1"]


def test_response_with_verified_rmse_improvement():
    context = make_context({"baseline": {"rmse": 2.0, "bias": 0.5}, "candidate": {"rmse": 1.5, "bias": 0.3}})
    result = build_agent_response(narrative(), context)
    assert len(result.experiments) == 1
    summary = result.experiments[0]
    assert summary.artifact_ref == "gs://test-bucket/model.joblib"
    rmse = next(x for x in summary.metric_comparison if x.metric == "rmse")
    assert rmse.improvement_pct == pytest.approx(25.0)
    bias = next(x for x in summary.metric_comparison if x.metric == "bias")
    assert bias.improvement_pct is None
    assert result.recommendation.action == "RUN_EXPERIMENT"


@pytest.mark.parametrize("evaluation", [None, {"error": "evaluation failed"}])
def test_missing_evaluation_requires_human_review(evaluation):
    response = build_agent_response(narrative(), make_context(evaluation))
    assert response.recommendation.action == "REQUEST_HUMAN_REVIEW"
    assert response.recommendation.requires_approval is True
    assert response.experiments[0].metric_comparison == []
    assert "could not be compared" in response.experiments[0].summary


def test_unshared_metric_is_skipped_and_zero_baseline_is_safe():
    evaluation = {"baseline": {"rmse": 0.0, "unused": 2.0}, "candidate": {"rmse": 1.0}}
    response = build_agent_response(narrative(), make_context(evaluation))
    assert len(response.experiments[0].metric_comparison) == 1
    assert response.experiments[0].metric_comparison[0].improvement_pct is None
