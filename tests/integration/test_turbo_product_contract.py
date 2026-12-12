"""Tests for product integration contracts (no real cloud operations)."""
import json

import turbo_api


def test_approval_promotes_the_model_used_by_agent(client, monkeypatch):
    incident, experiment = "case1", "candidate1"
    model = b"trusted-test-model-placeholder"
    path = turbo_api.ARTIFACTS_DIR / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(model)
    (path.parents[1] / "agent_decision.json").write_text(json.dumps({"experiments": [{
        "experiment_id": experiment,
        "artifact_ref": "gs://test-bucket/candidate.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": 10.0, "candidate": 9.0}],
    }]}), encoding="utf-8")
    uploaded = []
    monkeypatch.setattr(turbo_api, "_upload_reference_model", lambda b: uploaded.append(b) or "gs://test/ref.pkl")
    response = client.post("/decisions", json={"decision":"approve","incident_id":incident,"experiment_id":experiment})
    assert response.status_code == 200
    assert response.json()["model_promoted"] is True
    assert uploaded == [model]
    assert turbo_api.BASELINE_PATH.read_bytes() == model


def test_reject_never_uploads_a_reference_model(client, monkeypatch):
    monkeypatch.setattr(turbo_api, "_upload_reference_model", lambda data: (_ for _ in ()).throw(AssertionError("must not upload")))
    result = client.post("/decisions", json={"decision": "reject", "incident_id": "case1"})
    assert result.status_code == 200
    assert result.json()["model_promoted"] is False


def test_product_ready_has_no_secrets(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert "checks" in response.json()
    assert "SUPABASE_KEY" not in json.dumps(response.json())
