"""Multi-user isolation: separate connections, models, jobs, results and approvals."""
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from everfit.run_context import load_run_context
from everfit.store import Store
from everfit_testkit import GOOD_KEY, OTHER_URL, wait_for_job

pytestmark = pytest.mark.integration


def _ws(env, email):
    return env.store.get_user_by_email(email)["id"]


def test_users_have_independent_database_connections(everfit_env):
    alice = everfit_env.client("alice@example.edu")
    bob = everfit_env.client("bob@example.edu", with_model=False)
    everfit_env.supabase.add(url=OTHER_URL, key="bob-other-project-key-0123", table="Bob_Table")

    assert bob.post("/connection", json={"url": OTHER_URL, "key": "bob-other-project-key-0123",
                                         "table": "Bob_Table"}).status_code == 200

    assert alice.get("/connection").json()["connection"]["table"] == "Drift_Dataset"
    assert bob.get("/connection").json()["connection"]["table"] == "Bob_Table"
    bob.delete("/connection")
    assert alice.get("/connection").json()["connection"] is not None


def test_jobs_load_each_users_own_credentials_and_model(everfit_env):
    alice = everfit_env.client("alice@example.edu")
    bob = everfit_env.client("bob@example.edu", with_model=False)
    bob.post("/models/upload", files={"file": ("bob.joblib", b"bob model")})
    store = everfit_env.store

    ja = store.create_job(_ws(everfit_env, "alice@example.edu"), "evaluation", max_global_active=5, stale_after_seconds=300)
    jb = store.create_job(_ws(everfit_env, "bob@example.edu"), "evaluation", max_global_active=5, stale_after_seconds=300)
    ca, cb = load_run_context(ja["id"]), load_run_context(jb["id"])

    assert ca.supabase_key == f"{GOOD_KEY}-alice" and cb.supabase_key == f"{GOOD_KEY}-bob"
    assert Path(cb.reference_model_uri).read_bytes() == b"bob model"
    assert Path(ca.reference_model_uri).read_bytes() == b"trusted demo model bytes"
    assert ca.workspace_id != cb.workspace_id
    assert "supabase_key" not in repr(ca) and GOOD_KEY not in repr(ca)
    assert alice.get("/auth/me").status_code == 200


def test_job_status_is_private_to_its_workspace(everfit_env, monkeypatch):
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: {"incident_id": "inc-a"})
    alice = everfit_env.client("alice@example.edu")
    bob = everfit_env.client("bob@example.edu")
    job_id = alice.post("/evaluations").json()["job_id"]
    wait_for_job(alice, job_id)

    assert bob.get(f"/jobs/{job_id}").status_code == 404
    assert bob.post("/experiments", json={"incident_id": "inc-a"}).status_code == 404
    assert alice.post("/experiments", json={"incident_id": "inc-a"}).status_code == 200


def test_model_lists_are_private(everfit_env):
    alice = everfit_env.client("alice@example.edu")
    bob = everfit_env.client("bob@example.edu")
    alice.post("/models/upload", files={"file": ("a.joblib", b"a")})

    assert len(alice.get("/models").json()["models"]) == 2
    assert len(bob.get("/models").json()["models"]) == 1


def test_simultaneous_uploads_by_different_users(everfit_env):
    clients = {f"u{i}@example.edu": everfit_env.client(f"u{i}@example.edu") for i in range(4)}

    def upload(item):
        email, client = item
        return email, client.post("/models/upload", files={"file": ("m.joblib", email.encode())}).json()

    with ThreadPoolExecutor(4) as pool:
        results = dict(pool.map(upload, clients.items()))

    for email, body in results.items():
        assert Path(body["model_uri"]).read_bytes() == email.encode()
        assert _ws(everfit_env, email) in body["model_uri"]
        assert clients[email].get("/auth/me").json()["workspace"]["production_model"]["model_version"] == body["model_version"]


def test_concurrent_evaluations_for_different_users(everfit_env, monkeypatch):
    seen, release = [], threading.Event()

    def agent(job):
        seen.append(job["workspace_id"])
        release.wait(5)
        return {"incident_id": f"inc-{job['id']}"}

    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", agent)
    users = [everfit_env.client(f"u{i}@example.edu") for i in range(3)]
    jobs = [u.post("/evaluations") for u in users]
    try:
        assert [r.status_code for r in jobs] == [200, 200, 200]
    finally:
        release.set()
    results = [wait_for_job(u, r.json()["job_id"]) for u, r in zip(users, jobs)]
    assert all(r["status"] == "done" for r in results)
    assert len(set(seen)) == 3


def test_global_concurrency_limit(everfit_env, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(everfit_env.turbo_api, "MAX_CONCURRENT_AGENT_RUNS", 1)
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: release.wait(5) and {"incident_id": "x"})
    alice, bob = everfit_env.client("alice@example.edu"), everfit_env.client("bob@example.edu")
    first = alice.post("/evaluations")
    try:
        busy = bob.post("/evaluations")
        assert busy.status_code == 409 and "busy" in busy.json()["detail"]
    finally:
        release.set()
    wait_for_job(alice, first.json()["job_id"])
    assert bob.post("/evaluations").status_code == 200


def test_job_state_is_shared_between_replicas(everfit_env, tmp_path):
    """A second Store on the same database (another replica) sees the same job."""
    alice = everfit_env.client("alice@example.edu")
    ws = _ws(everfit_env, "alice@example.edu")
    replica_b = Store(str(everfit_env.store.engine.url))
    job = replica_b.create_job(ws, "evaluation", max_global_active=3, stale_after_seconds=300)
    replica_b.finish_job(job["id"], status="done", result={"incident_id": "from-b"})

    response = alice.get(f"/jobs/{job['id']}")

    assert response.json()["status"] == "done" and response.json()["result"]["incident_id"] == "from-b"


def test_dead_worker_is_detected_and_the_workspace_is_freed(everfit_env, monkeypatch):
    alice = everfit_env.client("alice@example.edu")
    ws = _ws(everfit_env, "alice@example.edu")
    store = everfit_env.store
    stuck = store.create_job(ws, "evaluation", max_global_active=3, stale_after_seconds=300)
    store.mark_job_running(stuck["id"])
    monkeypatch.setattr(everfit_env.turbo_api, "JOB_STALE_SECONDS", 0)
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: {"incident_id": "x"})

    fresh = alice.post("/evaluations")

    assert fresh.status_code == 200
    old = alice.get(f"/jobs/{stuck['id']}").json()
    assert old["status"] == "error" and "stopped reporting progress" in old["error"]
    wait_for_job(alice, fresh.json()["job_id"])


def test_approvals_are_independent(everfit_env):
    import json

    alice, bob = everfit_env.client("alice@example.edu"), everfit_env.client("bob@example.edu")
    bob_before = bob.get("/auth/me").json()["workspace"]["production_model"]
    ws = _ws(everfit_env, "alice@example.edu")
    inc = everfit_env.turbo_api._ws_dir(ws) / "inc1"
    (inc / "exp1").mkdir(parents=True)
    (inc / "exp1" / "training_result.joblib").write_bytes(b"alice candidate")
    (inc / "agent_decision.json").write_text(json.dumps({"experiments": [{
        "experiment_id": "exp1", "artifact_ref": "gs://b/c.joblib",
        "metric_comparison": [{"metric": "rmse", "baseline": 2.0, "candidate": 1.0}]}]}))

    assert alice.post("/decisions", json={"decision": "approve", "incident_id": "inc1",
                                          "experiment_id": "exp1"}).json()["model_promoted"] is True
    assert bob.get("/auth/me").json()["workspace"]["production_model"] == bob_before
