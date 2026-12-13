
from math import isfinite

from .schemas.agent_response_spec import (
    AgentResponse,
    AgentNarrative,
    Recommendation,
    Finding,
)
from .schemas.experiment_spec import (
    ExperimentSummary,
    MetricComparison,
)
from .schemas.monitoring_context_spec import MonitoringContext


def build_agent_response(
    narrative: AgentNarrative,
    context: MonitoringContext,
) -> AgentResponse:

    experiments = []
    evaluation_incomplete = False
    evaluation_errors = []

    for experiment_id, training_result in (
        context.training_results.items()
    ):

        spec = context.experiment_specs[experiment_id]

        evaluation = context.evaluation_results.get(
            experiment_id
        )

        comparisons = []

        if evaluation and "error" not in evaluation:

            baseline = evaluation["baseline"]
            candidate = evaluation["candidate"]

            for metric, baseline_value in baseline.items():

                if metric not in candidate:
                    continue

                candidate_value = candidate[metric]

                improvement = None

                if metric == "rmse" and baseline_value != 0:
                    improvement = (
                        (baseline_value - candidate_value)
                        / baseline_value * 100
                    )

                comparisons.append(
                    MetricComparison(
                        metric=metric,
                        baseline=float(baseline_value),
                        candidate=float(candidate_value),
                        improvement_pct=improvement,
                    )
                )

            summary = (
                "Training and evaluation completed. "
                f"Baseline RMSE: {baseline['rmse']:.4f}. "
                f"Candidate RMSE: {candidate['rmse']:.4f}."
            )

        else:
            evaluation_incomplete = True
            reason = evaluation.get("error") if isinstance(evaluation, dict) else None
            if reason:
                evaluation_errors.append(str(reason)[:350])
            summary = (
                "Training completed, but the candidate could not be compared "
                "with the baseline on the evaluation dataset."
                + (f" Reason: {reason}" if reason else "")
            )

        experiments.append(
            ExperimentSummary(
                experiment_id=experiment_id,
                experiment=spec,
                summary=summary,
                metric_comparison=comparisons,
                artifact_ref=training_result.model_gcs_uri,
            )
        )

    recommendation = narrative.recommendation
    executive_summary = narrative.executive_summary

    # The summary agent may run before (or without seeing) the deterministic
    # same-dataset comparison. The verified Python metrics, not LLM prose,
    # determine the final recommendation in the persisted API/PDF response.
    verified_comparisons = []
    for experiment in experiments:
        rmse_rows = [
            row for row in experiment.metric_comparison
            if row.metric.lower() == "rmse"
            and isfinite(row.baseline) and isfinite(row.candidate)
            and row.baseline >= 0 and row.candidate >= 0
        ]
        if rmse_rows:
            verified_comparisons.append((experiment, rmse_rows[0]))

    if evaluation_incomplete:
        recommendation = Recommendation(
            action="REQUEST_HUMAN_REVIEW",
            summary="Experiment evaluation is incomplete.",
            rationale=(
                "At least one trained candidate has "
                "not been successfully evaluated."
            ),
            expected_benefit=(
                "Not measured. Baseline and candidate metrics must be compared "
                "on the same evaluation dataset before promotion."
            ),
            risks=["Candidate performance is unverified; promotion is blocked."],
            requires_approval=True,
        )
        executive_summary = (
            "Training finished, but a reliable baseline–candidate evaluation "
            "is unavailable. Promotion is blocked until the comparison succeeds."
        )
    elif verified_comparisons:
        experiment, rmse = min(
            verified_comparisons, key=lambda pair: pair[1].candidate
        )
        has_artifact = bool(
            experiment.artifact_ref and experiment.artifact_ref.startswith("gs://")
        )
        improved = rmse.candidate < rmse.baseline
        change_pct = (
            (rmse.baseline - rmse.candidate) / rmse.baseline * 100
            if rmse.baseline > 0 else None
        )
        measured = (
            f"Verified same-dataset comparison: production RMSE {rmse.baseline:.4f}; "
            f"candidate RMSE {rmse.candidate:.4f}."
        )
        if improved and has_artifact:
            benefit = (
                f"Observed RMSE reduction of {change_pct:.1f}% on the "
                "shared evaluation dataset."
            )
            recommendation = Recommendation(
                action="REQUEST_HUMAN_REVIEW",
                summary="Candidate improved RMSE; human review required before promotion.",
                rationale=measured + " A candidate model artifact reference is present.",
                expected_benefit=benefit,
                risks=[
                    "Historical evaluation does not guarantee future performance.",
                    "Production replacement requires explicit human approval.",
                ],
                requires_approval=True,
            )
            executive_summary = (
                measured + f" Candidate improved RMSE by {change_pct:.1f}%. "
                "Promotion is eligible for a human decision, not automatic."
            )
        elif improved:
            recommendation = Recommendation(
                action="REQUEST_HUMAN_REVIEW",
                summary="Candidate RMSE improved, but no promotable artifact is available.",
                rationale=measured + " The candidate artifact is missing.",
                expected_benefit="Improvement was measured, but promotion is blocked.",
                risks=["Cannot promote a candidate without its saved model artifact."],
                requires_approval=False,
            )
            executive_summary = measured + " Promotion blocked: candidate artifact unavailable."
        else:
            recommendation = Recommendation(
                action="CONTINUE_MONITORING",
                summary="Comparison complete; retain the current production model.",
                rationale=measured + " The candidate did not reduce RMSE.",
                expected_benefit="No verified RMSE improvement was measured.",
                risks=["Replacing production with this candidate may reduce accuracy."],
                requires_approval=False,
            )
            executive_summary = measured + " Candidate did not improve RMSE; keep production."

    # Always surface verified, deterministic production accuracy measurements
    # in the dashboard, even if the LLM narrative omits them.
    findings = list(narrative.findings)
    evidence_refs = list(narrative.evidence_refs)
    performance = context.monitoring_evidence.get("model_performance", {})
    if isinstance(performance, dict) and performance.get("status") == "measured":
        earlier, recent = performance["reference"], performance["current"]
        change = performance.get("mae_change_pct")
        trend = (f"; MAE change {change:+.1f}%" if change is not None
                 else "; MAE relative change undefined (perfect historical fit)")
        wape = recent["wape"]
        wape_text = f"{wape:.1%}" if wape is not None else "undefined"
        findings.append(Finding(
            category="production_model_performance",
            severity="warning" if performance["performance_degraded"] else "info",
            summary=(
                f"Measured production predictions vs observed sales: "
                f"historical MAE {earlier['mae']:.3f}, recent MAE {recent['mae']:.3f}"
                f"{trend}; recent WAPE "
                f"{wape_text}, "
                f"bias {recent['bias']:+.3f}. "
                f"Residual KS p={performance['p_value']:.4g}. "
                "Performance monitoring is observational; verify forecast-label alignment."
            ),
            evidence_refs=["model_performance"],
        ))
        if "model_performance" not in evidence_refs:
            evidence_refs.append("model_performance")

    return AgentResponse(
        incident_id=context.incident,
        model_version=context.memory.model_version,
        executive_summary=executive_summary,
        findings=findings,
        experiments=experiments,
        plots=narrative.plots,
        recommendation=recommendation,
        evidence_refs=evidence_refs,
    )
