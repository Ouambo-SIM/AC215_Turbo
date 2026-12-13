"""Deterministic recovery reporting must not repeat incorrect AI comparisons."""
from agentic_monitoring.agent.response_builder import _recovery_findings
from agentic_monitoring.agent.schemas.agent_response_spec import Finding


def finding(category, summary):
    return Finding(category=category, severity="warning", summary=summary, evidence_refs=[])


def test_recovery_overrides_conflicting_claim_but_preserves_drift():
    wrong = finding("model_performance", "3.92 underperforms 5.44")
    drift = finding("data_drift", "Price distribution changed")
    evidence = {"candidate_rmse": 3.9247, "persistence_rmse": 5.4406,
                "evaluation_rows": 40, "artifact_uri": "gs://test/candidate",
                "reference_model_uri": "gs://test/reference"}
    result = _recovery_findings([wrong, drift], [evidence])
    assert result[0] == drift
    assert len(result) == 2
    assert "27.9% lower error" in result[1].summary
    assert "Original production RMSE is unavailable" in result[1].summary
    assert "underperforms" not in result[1].summary


def test_ordinary_findings_unchanged_without_recovery():
    original = finding("model_performance", "Production requires review")
    assert _recovery_findings([original], []) == [original]
