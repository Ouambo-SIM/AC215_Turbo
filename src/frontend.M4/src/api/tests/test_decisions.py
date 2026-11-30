"""API tests: POST /decisions (the human approve / reject step)."""
import turbo_api


def _make_candidate(incident="inc1", experiment="exp1", content=b"candidate model"):
    """Create a candidate model file, like the agent would after an experiment."""
    path = turbo_api.ARTIFACTS_DIR / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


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


def test_approve_without_candidate_does_not_promote(client):
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "missing"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 200
    assert response.json()["model_promoted"] is False
