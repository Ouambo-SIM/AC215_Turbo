"""Integration tests for the human approve / reject step (POST /decisions)."""

import json

import pytest

import turbo_api


def make_production_model(content=b"current production model"):
    turbo_api.BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    turbo_api.BASELINE_PATH.write_bytes(content)


def make_candidate(incident="inc1", experiment="exp1", content=b"candidate model"):
    path = turbo_api.ARTIFACTS_DIR / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def make_verified_evidence(incident="inc1", experiment="exp1"):
    """Record a completed baseline/candidate comparison for a test candidate."""
    path = turbo_api.ARTIFACTS_DIR / incident / "agent_decision.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"experiments": [{
        "experiment_id": experiment,
        "artifact_ref": "gs://test-bucket/candidate.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": 10.0, "candidate": 9.0}],
    }]}), encoding="utf-8")


@pytest.mark.integration
def test_invalid_decision_is_rejected(client):
    response = client.post("/decisions", json={"decision": "maybe"})

    assert response.status_code == 400


@pytest.mark.integration
def test_reject_does_not_replace_production_model(client):
    make_production_model()
    make_candidate()
    body = {"decision": "reject", "incident_id": "inc1", "experiment_id": "exp1"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 200
    assert response.json()["model_promoted"] is False
    assert turbo_api.BASELINE_PATH.read_bytes() == b"current production model"


@pytest.mark.integration
def test_approve_replaces_production_model(client):
    make_production_model()
    make_candidate(content=b"better candidate model")
    make_verified_evidence()
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 200
    assert response.json()["model_promoted"] is True
    assert response.json()["production_model_version"] == "inc1/exp1"
    assert turbo_api.BASELINE_PATH.read_bytes() == b"better candidate model"


@pytest.mark.integration
def test_approve_without_candidate_is_blocked(client):
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "missing"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 409
    assert "evidence" in response.json()["detail"].lower()
