"""Tests for product integration contracts (no real cloud operations)."""
import json

from everfit_testkit import GOOD_KEY


def test_approval_promotes_the_model_used_by_the_next_agent_run(everfit_env, client):
    from everfit.run_context import load_run_context

    api, store = everfit_env.turbo_api, everfit_env.store
    ws = store.get_user_by_email("alice@example.edu")["id"]
    incident, experiment = "case1", "candidate1"
    path = api._ws_dir(ws) / incident / experiment / "training_result.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"trusted-test-model-placeholder")
    (path.parents[1] / "agent_decision.json").write_text(json.dumps({"experiments": [{
        "experiment_id": experiment,
        "artifact_ref": "gs://test-bucket/candidate.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": 10.0, "candidate": 9.0}],
    }]}), encoding="utf-8")

    response = client.post("/decisions", json={"decision": "approve", "incident_id": incident, "experiment_id": experiment})

    assert response.status_code == 200 and response.json()["model_promoted"] is True
    job = store.create_job(ws, "evaluation", max_global_active=3, stale_after_seconds=300)
    ctx = load_run_context(job["id"])
    assert ctx.reference_model_uri.endswith("model.joblib")
    assert ctx.model_version_id == response.json()["production_model_version"]
    assert ctx.supabase_key.startswith(GOOD_KEY)


def test_reject_never_creates_a_model_version(everfit_env, client):
    before = client.get("/models").json()["models"]
    ws = everfit_env.store.get_user_by_email("alice@example.edu")["id"]
    out = everfit_env.turbo_api._ws_dir(ws) / "case1"
    out.mkdir(parents=True)
    (out / "agent_decision.json").write_text("{}", encoding="utf-8")

    result = client.post("/decisions", json={"decision": "reject", "incident_id": "case1"})

    assert result.status_code == 200
    assert result.json()["model_promoted"] is False
    assert client.get("/models").json()["models"] == before


def test_product_ready_has_no_secrets(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert "checks" in response.json()
    body = json.dumps(response.json())
    assert "SUPABASE_KEY" not in body and GOOD_KEY not in body
