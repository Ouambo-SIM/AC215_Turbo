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
    assert result.recommendation.action == "REQUEST_HUMAN_REVIEW"
    assert result.recommendation.requires_approval is True
    assert "production RMSE 2.0000" in result.recommendation.rationale
    assert "candidate RMSE 1.5000" in result.recommendation.rationale
    assert "25.0%" in result.recommendation.expected_benefit
    assert "unavailable" not in result.executive_summary.lower()


def test_verified_comparison_overrides_stale_llm_no_reference_claim():
    stale = narrative()
    stale.executive_summary = "No reliable baseline reference is available."
    stale.recommendation = Recommendation(
        action="REQUEST_HUMAN_REVIEW", summary="Reference unavailable",
        rationale="No reliable baseline comparison exists",
        expected_benefit="Not measured", requires_approval=False,
    )
    result = build_agent_response(
        stale, make_context({"baseline": {"rmse": 4.3799}, "candidate": {"rmse": 3.1780}})
    )
    assert "unavailable" not in result.executive_summary.lower()
    assert "unavailable" not in result.recommendation.summary.lower()
    assert "27.4%" in result.recommendation.expected_benefit
    assert result.recommendation.requires_approval is True


def test_verified_no_improvement_keeps_current_model():
    result = build_agent_response(
        narrative(), make_context({"baseline": {"rmse": 4.0}, "candidate": {"rmse": 4.0}})
    )
    assert result.recommendation.action == "CONTINUE_MONITORING"
    assert result.recommendation.requires_approval is False
    assert "did not reduce" in result.recommendation.rationale
    assert "not improve" in result.executive_summary


def test_verified_worse_candidate_keeps_current_model():
    result = build_agent_response(
        narrative(), make_context({"baseline": {"rmse": 4.0}, "candidate": {"rmse": 6.0}})
    )
    assert result.recommendation.action == "CONTINUE_MONITORING"
    assert result.recommendation.requires_approval is False


def test_improved_candidate_missing_artifact_is_not_promotable():
    ctx = make_context({"baseline": {"rmse": 4.0}, "candidate": {"rmse": 3.0}})
    ctx.training_results["exp-1"].model_gcs_uri = None
    result = build_agent_response(narrative(), ctx)
    assert result.recommendation.requires_approval is False
    assert "blocked" in result.recommendation.expected_benefit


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


def test_real_production_performance_is_always_visible_in_findings():
    from agentic_monitoring.agent.production_performance import measure_production_performance
    import numpy as np

    class Model:
        feature_names_in_ = np.asarray(["model_input"])
        def predict(self, X):
            return X["model_input"].to_numpy(dtype=float)

    rows = pd.DataFrame({
        "created_at": pd.date_range("2026-01-01", periods=90, freq="h"),
        "sales_quantity": [100.0] * 90,
        "model_input": [99.0] * 60 + [90.0] * 30,
    })
    ctx = make_context()
    ctx.training_results.clear()  # This is the monitoring, not training, path.
    ctx.monitoring_evidence = {
        "model_performance": measure_production_performance(Model(), rows)
    }
    response = build_agent_response(narrative(), ctx)
    findings = [x for x in response.findings if x.category == "production_model_performance"]
    assert len(findings) == 1
    assert findings[0].severity == "warning"
    assert "recent MAE 10.000" in findings[0].summary
    assert "recent WAPE 10.0%" in findings[0].summary
    assert "model_performance" in response.evidence_refs
