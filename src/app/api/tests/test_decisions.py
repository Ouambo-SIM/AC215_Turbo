"""API tests: POST /decisions (the human approve / reject step)."""
import json
import turbo_api


def _make_candidate(incident="inc1", experiment="exp1", content=b"candidate model"):
    """Create a candidate model file, like the agent would after an experiment."""
    path = turbo_api.ARTIFACTS_DIR / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    decision = path.parents[1] / "agent_decision.json"
    decision.write_text(json.dumps({"experiments": [{
        "experiment_id": experiment,
        "artifact_ref": "gs://example-bucket/training/candidate.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": 10.0, "candidate": 9.0}],
    }]}), encoding="utf-8")


def test_invalid_decision_is_rejected(client):
    response = client.post("/decisions", json={"decision": "maybe"})

    assert response.status_code == 400


def test_reject_does_not_replace_production_model(client):
    turbo_api.BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    turbo_api.BASELINE_PATH.write_bytes(b"current production model")
    _make_candidate()

    response = client.post("/decisions", json={"decision": "reject", "incident_id": "inc1", "experiment_id": "exp1"})

    assert response.status_code == 200
    assert response.json()["model_promoted"] is False
    assert turbo_api.BASELINE_PATH.read_bytes() == b"current production model"   # unchanged


def test_approve_replaces_production_model(client):
    turbo_api.BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    turbo_api.BASELINE_PATH.write_bytes(b"current production model")
    _make_candidate(content=b"better candidate model")

    response = client.post("/decisions", json={"decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"})

    assert response.status_code == 200
    assert response.json()["model_promoted"] is True
    assert response.json()["production_model_version"] == "inc1/exp1"
    assert turbo_api.BASELINE_PATH.read_bytes() == b"better candidate model"     # replaced


def test_approve_without_candidate_is_blocked(client):
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "missing"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 409
    assert "evidence" in response.json()["detail"].lower()


def test_approval_without_comparison_is_blocked(client):
    _make_candidate(incident="inc_bad", experiment="exp_bad")
    evidence = turbo_api.ARTIFACTS_DIR / "inc_bad" / "agent_decision.json"
    content = json.loads(evidence.read_text(encoding="utf-8"))
    content["experiments"][0]["metric_comparison"] = []
    evidence.write_text(json.dumps(content), encoding="utf-8")
    response = client.post("/decisions", json={
        "decision": "approve", "incident_id": "inc_bad", "experiment_id": "exp_bad"
    })
    assert response.status_code == 409
    assert "comparison" in response.json()["detail"].lower()


def test_approval_without_artifact_is_blocked(client):
    _make_candidate(incident="inc_art", experiment="exp_art")
    evidence = turbo_api.ARTIFACTS_DIR / "inc_art" / "agent_decision.json"
    content = json.loads(evidence.read_text(encoding="utf-8"))
    content["experiments"][0]["artifact_ref"] = None
    evidence.write_text(json.dumps(content), encoding="utf-8")
    response = client.post("/decisions", json={
        "decision": "approve", "incident_id": "inc_art", "experiment_id": "exp_art"
    })
    assert response.status_code == 409
