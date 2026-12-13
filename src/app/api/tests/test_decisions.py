"""Integration tests for the human approve / reject step (POST /decisions)."""

import json
from pathlib import Path

import pytest


def _ws(env, email="alice@example.edu"):
    return env.store.get_user_by_email(email)["id"]


def make_candidate(env, incident="inc1", experiment="exp1", content=b"candidate model", email="alice@example.edu"):
    path = env.turbo_api._ws_dir(_ws(env, email)) / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def make_verified_evidence(env, incident="inc1", experiment="exp1", email="alice@example.edu", baseline=10.0):
    """Record a completed baseline/candidate comparison for a test candidate."""
    path = env.turbo_api._ws_dir(_ws(env, email)) / incident / "agent_decision.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"incident_id": incident, "experiments": [{
        "experiment_id": experiment,
        "artifact_ref": "gs://test-bucket/candidate.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": baseline, "candidate": 9.0}],
    }]}), encoding="utf-8")


def production(client):
    return client.get("/auth/me").json()["workspace"]["production_model"]


@pytest.mark.integration
def test_invalid_decision_is_rejected(client):
    response = client.post("/decisions", json={"decision": "maybe"})

    assert response.status_code == 400


@pytest.mark.integration
def test_reject_does_not_replace_production_model(everfit_env, client):
    before = production(client)
    make_candidate(everfit_env)
    make_verified_evidence(everfit_env)
    body = {"decision": "reject", "incident_id": "inc1", "experiment_id": "exp1"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 200
    assert response.json()["model_promoted"] is False
    assert production(client) == before


@pytest.mark.integration
def test_approve_creates_a_new_production_version_and_keeps_the_original(everfit_env, client):
    original = production(client)
    make_candidate(everfit_env, content=b"better candidate model")
    make_verified_evidence(everfit_env)
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 200
    assert response.json()["model_promoted"] is True
    now = production(client)
    assert now["model_version"] == response.json()["production_model_version"] != original["model_version"]
    assert now["source"] == "promotion"
    models = {m["model_version"]: m for m in client.get("/models").json()["models"]}
    assert original["model_version"] in models                       # kept for rollback
    stored = everfit_env.store.get_model_version(_ws(everfit_env), now["model_version"])
    assert Path(stored["uri"]).read_bytes() == b"better candidate model"


@pytest.mark.integration
def test_approve_without_candidate_is_blocked(client):
    body = {"decision": "approve", "incident_id": "inc1", "experiment_id": "missing"}

    response = client.post("/decisions", json=body)

    assert response.status_code == 409
    assert "evidence" in response.json()["detail"].lower()


@pytest.mark.integration
def test_approve_with_incomplete_comparison_is_blocked(everfit_env, client):
    make_candidate(everfit_env)
    make_verified_evidence(everfit_env, baseline=None)

    response = client.post("/decisions", json={"decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"})

    assert response.status_code == 409
    assert "incomplete" in response.json()["detail"]


@pytest.mark.integration
def test_approve_requires_ids(client):
    assert client.post("/decisions", json={"decision": "approve"}).status_code == 400


@pytest.mark.integration
def test_reject_for_an_unknown_incident_is_not_found(client):
    assert client.post("/decisions", json={"decision": "reject", "incident_id": "nope"}).status_code == 404


@pytest.mark.integration
def test_a_user_cannot_promote_another_users_candidate(everfit_env, client):
    make_candidate(everfit_env)
    make_verified_evidence(everfit_env)
    bob = everfit_env.client("bob@example.edu")
    bob_model = production(bob)

    response = bob.post("/decisions", json={"decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"})

    assert response.status_code == 409          # alice's evidence is invisible to bob
    assert production(bob) == bob_model


@pytest.mark.integration
@pytest.mark.parametrize("candidate_rmse", [10.0, 10.5])
def test_approval_blocks_equal_or_worse_rmse(everfit_env, client, candidate_rmse):
    """A replay of an already-promoted candidate must not be promoted again."""
    original = production(client)
    make_candidate(everfit_env)
    make_verified_evidence(everfit_env, baseline=10.0)
    path = everfit_env.turbo_api._ws_dir(_ws(everfit_env)) / "inc1" / "agent_decision.json"
    evidence = json.loads(path.read_text())
    evidence["experiments"][0]["metric_comparison"][0]["candidate"] = candidate_rmse
    path.write_text(json.dumps(evidence))

    result = client.post("/decisions", json={
        "decision": "approve", "incident_id": "inc1", "experiment_id": "exp1"
    })
    assert result.status_code == 409
    assert "did not improve" in result.json()["detail"]
    assert production(client) == original
