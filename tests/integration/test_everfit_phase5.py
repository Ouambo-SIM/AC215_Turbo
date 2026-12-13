"""Phase 5: Cloud Run agent runs, persistent jobs across replicas, pod loss, simulated runner."""
import threading
import time

import pytest
from everfit_testkit import wait_for_job
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration
DECISION = {"incident_id": "inc-cr-1", "executive_summary": "ok", "findings": [], "experiments": []}


class FakeOperation:
    def __init__(self, name):
        self.metadata = type("Execution", (), {"name": name})()


class FakeCloudRun:
    """Stands in for run_v2.JobsClient. Optionally starts the job runner in a thread,
    like a Cloud Run execution that is independent of the backend pod."""

    def __init__(self, execute=None):
        self.requests, self.execute = [], execute

    def run_job(self, request):
        self.requests.append(request)
        job_id = request.overrides.container_overrides[0].env[0].value
        if self.execute:
            threading.Thread(target=self.execute, args=(job_id,), daemon=True).start()
        return FakeOperation(f"{request.name}/executions/exec-{len(self.requests)}")


@pytest.fixture
def cloudrun(everfit_env, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setattr(api, "AGENT_RUNNER", "cloudrun")
    monkeypatch.setattr(api, "AGENT_CLOUD_RUN_JOB", "projects/p/locations/us-central1/jobs/everfit-agent")
    monkeypatch.setattr(api, "run_agent", lambda job: pytest.fail("cloudrun runs must not execute in the API pod"))
    return api


def _execution(env, result=DECISION, error=None, delay=0.0):
    from agentic_monitoring.job_runner import run_job

    def agent_main(job_id):
        time.sleep(delay)
        if error:
            raise error
        return dict(result)

    return lambda job_id: run_job(job_id, store=env.store, agent_main=agent_main, heartbeat_seconds=1)


def test_cloud_run_execution_gets_only_the_job_id(everfit_env, cloudrun, monkeypatch):
    fake = FakeCloudRun()
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: fake)
    client = everfit_env.client()

    job_id = client.post("/evaluations").json()["job_id"]

    request = fake.requests[0]
    assert request.name == "projects/p/locations/us-central1/jobs/everfit-agent"
    env_vars = request.overrides.container_overrides[0].env
    assert [(e.name, e.value) for e in env_vars] == [("EVERFIT_JOB_ID", job_id)]
    row = everfit_env.store.get_job_unscoped(job_id)
    assert row["runner"] == "cloudrun" and row["execution_name"].endswith("exec-1")
    assert client.get(f"/jobs/{job_id}").json()["status"] == "running"


def test_cloud_run_run_completes_independently_of_the_api_replica(everfit_env, cloudrun, monkeypatch):
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: FakeCloudRun(_execution(everfit_env, delay=0.2)))
    replica_a = everfit_env.client()
    job_id = replica_a.post("/evaluations").json()["job_id"]
    del replica_a                                               # the pod that started it is gone

    replica_b = TestClient(everfit_env.turbo_api.app, headers={"X-EverFit-Request": "1"})
    replica_b.post("/auth/login", json={"email": "alice@example.edu", "password": "correct horse battery staple"})
    job = wait_for_job(replica_b, job_id)

    assert job["status"] == "done" and job["result"]["incident_id"] == "inc-cr-1"
    # The decision is found through the database (no local file on this replica, no bucket).
    response = replica_b.post("/decisions", json={"decision": "reject", "incident_id": "inc-cr-1"})
    assert response.status_code == 200
    assert replica_b.post("/experiments", json={"incident_id": "inc-cr-1"}).status_code == 200


def test_failed_cloud_run_run_is_recorded_with_a_safe_message(everfit_env, cloudrun, monkeypatch):
    boom = RuntimeError("supabase timed out")
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: FakeCloudRun(_execution(everfit_env, error=boom)))
    client = everfit_env.client()

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error" and "RuntimeError: supabase timed out" in job["error"]
    assert client.post("/evaluations").status_code == 200        # workspace freed


def test_launch_failure_frees_the_workspace(everfit_env, cloudrun, monkeypatch):
    class Broken:
        def run_job(self, request):
            raise PermissionError("403 run.jobs.runWithOverrides denied")

    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: Broken())
    client = everfit_env.client()

    response = client.post("/evaluations")

    assert response.status_code == 503 and "403" not in response.text
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: FakeCloudRun())
    assert client.post("/evaluations").status_code == 200


def test_missing_job_configuration_is_reported(everfit_env, cloudrun, monkeypatch):
    monkeypatch.setattr(cloudrun, "AGENT_CLOUD_RUN_JOB", "")
    assert everfit_env.client().post("/evaluations").status_code == 503


def test_dead_execution_is_reported_when_the_status_is_read(everfit_env, cloudrun, monkeypatch):
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: FakeCloudRun())   # never reports back
    client = everfit_env.client()
    job_id = client.post("/evaluations").json()["job_id"]
    monkeypatch.setattr(cloudrun, "JOB_STALE_SECONDS", 0)
    time.sleep(0.01)

    job = client.get(f"/jobs/{job_id}").json()

    assert job["status"] == "error" and "stopped reporting progress" in job["error"]


def test_global_limit_counts_cloud_run_runs_of_all_users(everfit_env, cloudrun, monkeypatch):
    monkeypatch.setattr(cloudrun, "_cloud_run_client", lambda: FakeCloudRun())
    monkeypatch.setattr(cloudrun, "MAX_CONCURRENT_AGENT_RUNS", 2)
    users = [everfit_env.client(f"u{i}@example.edu") for i in range(3)]

    codes = [u.post("/evaluations").status_code for u in users]

    assert codes == [200, 200, 409]


def test_ready_in_the_cluster_does_not_need_agent_keys(everfit_env, cloudrun, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    checks = everfit_env.client().get("/ready").json()["checks"]
    assert checks["openai"] and checks["agent_runner"]


# ---------------------------------------------------------------- job runner (Cloud Run entry point)
def _queued_job(env, email="alice@example.edu"):
    env.client(email)
    ws = env.store.get_user_by_email(email)["id"]
    return env.store.create_job(ws, "evaluation", max_global_active=5, stale_after_seconds=300)


def test_job_runner_marks_running_beats_and_finishes(everfit_env):
    from agentic_monitoring.job_runner import run_job

    job = _queued_job(everfit_env)
    seen = {}

    def agent_main(job_id):
        seen["status"] = everfit_env.store.get_job_unscoped(job_id)["status"]
        time.sleep(1.3)
        seen["heartbeat"] = everfit_env.store.get_job_unscoped(job_id)["heartbeat_at"]
        return DECISION

    assert run_job(job["id"], store=everfit_env.store, agent_main=agent_main, heartbeat_seconds=1) == 0
    row = everfit_env.store.get_job_unscoped(job["id"])
    assert seen["status"] == "running" and seen["heartbeat"] > row["started_at"]
    assert row["status"] == "done" and row["result"] == DECISION


def test_job_runner_ignores_unknown_or_finished_jobs(everfit_env):
    from agentic_monitoring.job_runner import run_job

    job = _queued_job(everfit_env)
    everfit_env.store.finish_job(job["id"], status="done", result={})
    never = lambda job_id: pytest.fail("must not run")  # noqa: E731
    assert run_job("unknown", store=everfit_env.store, agent_main=never) == 0
    assert run_job(job["id"], store=everfit_env.store, agent_main=never) == 0


def test_job_runner_probe_checks_database_and_key(everfit_env, monkeypatch):
    import sys
    import types

    from agentic_monitoring.job_runner import PROBE_ID, run_job

    # The real agent import needs Google credentials; it is exercised in the container check.
    monkeypatch.setitem(sys.modules, "agentic_monitoring.main", types.ModuleType("agentic_monitoring.main"))
    assert run_job(PROBE_ID, store=everfit_env.store) == 0
    monkeypatch.setenv("EVERFIT_ENCRYPTION_KEY", "")
    with pytest.raises(Exception):
        run_job(PROBE_ID, store=everfit_env.store)


def test_job_runner_main_requires_a_job_id(monkeypatch):
    from agentic_monitoring import job_runner

    monkeypatch.delenv("EVERFIT_JOB_ID", raising=False)
    assert job_runner.main() == 2


# ---------------------------------------------------------------- simulated runner (load tests)
def test_simulated_runner_is_refused_unless_enabled(everfit_env, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setattr(api, "AGENT_RUNNER", "simulated")
    client = everfit_env.client()

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error" and "disabled" in job["error"]


def test_simulated_runner_returns_a_labelled_result(everfit_env, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setattr(api, "AGENT_RUNNER", "simulated")
    monkeypatch.setattr(api, "ALLOW_SIMULATED_RUNNER", True)
    monkeypatch.setattr(api, "SIMULATED_SECONDS", 0)
    client = everfit_env.client()

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "done" and "Simulated" in job["result"]["executive_summary"]
    assert everfit_env.store.get_job_unscoped(job["job_id"])["runner"] == "simulated"


# ---------------------------------------------------------------- workspace-scoped agent memory
def test_agent_memory_paths_are_workspace_scoped(monkeypatch):
    import importlib
    import sys
    import types

    fake_utils = types.ModuleType("agentic_monitoring.agent.tools.utilities")

    class Sync:
        def __init__(self, **kw):
            self.paths = []

        def write_json_to_bucket(self, data, bucket_path, overwrite):
            self.paths.append(bucket_path)
            return bucket_path

    fake_utils.GSBucketSync = Sync
    monkeypatch.setitem(sys.modules, "agentic_monitoring.agent.tools.utilities", fake_utils)
    monkeypatch.setenv("GCS_BUCKET_NAME", "b")
    monkeypatch.setenv("ARTIFACTS_PROJECT", "test-project")
    monkeypatch.delitem(sys.modules, "agentic_monitoring.agent.tools.save_memory", raising=False)
    save_memory = importlib.import_module("agentic_monitoring.agent.tools.save_memory")
    from agentic_monitoring.agent.schemas.memory_spec import IncidentMemory

    memory = IncidentMemory(incident_id="inc9", model_version="v")
    monkeypatch.setenv("EVERFIT_WORKSPACE_ID", "ws-1")
    assert save_memory.save_memory(memory) == "artifacts/workspaces/ws-1/inc9/memory.json"
    monkeypatch.setenv("EVERFIT_WORKSPACE_ID", "../evil")
    assert save_memory.save_memory(memory) == "artifacts/inc9/memory.json"
    sys.modules.pop("agentic_monitoring.agent.tools.save_memory", None)
