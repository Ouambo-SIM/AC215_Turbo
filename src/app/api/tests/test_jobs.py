"""Tests for agent jobs: /evaluations, /experiments, /jobs/{id} and run_agent.

The real agent takes minutes and needs API keys, so these tests replace it with a fake
that returns a result, crashes, times out, or waits. The job logic around it is real.
"""

import json
import subprocess
import threading

import pytest
from everfit_testkit import wait_for_job

AGENT_RESULT = {
    "incident_id": "inc-1",
    "executive_summary": "All good.",
    "findings": [],
}


class FakeProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _job(env, email="alice@example.edu", kind="evaluation"):
    ws = env.store.get_user_by_email(email)["id"]
    return {"id": "job1", "workspace_id": ws, "kind": kind}


@pytest.mark.integration
@pytest.mark.parametrize(
    "path, kind",
    [("/evaluations", "evaluation"), ("/experiments", "experiment")],
)
def test_job_finishes_with_the_agent_result(everfit_env, client, monkeypatch, path, kind):
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: AGENT_RESULT)

    started = client.post(path)

    assert started.status_code == 200
    job = wait_for_job(client, started.json()["job_id"])
    assert job["kind"] == kind
    assert job["status"] == "done"
    assert job["result"] == AGENT_RESULT


@pytest.mark.integration
def test_job_reports_an_agent_crash(everfit_env, client, monkeypatch):
    def crash(job):
        raise RuntimeError("The agent stopped with an error: boom")

    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", crash)

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error"
    assert "boom" in job["error"]


@pytest.mark.integration
def test_job_reports_a_timeout(everfit_env, client, monkeypatch):
    def too_slow(job):
        raise subprocess.TimeoutExpired(cmd="agent", timeout=1)

    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", too_slow)

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error"
    assert "took more than" in job["error"]


@pytest.mark.integration
def test_second_job_is_refused_while_the_workspace_is_busy(everfit_env, client, monkeypatch):
    release = threading.Event()

    def slow_agent(job):
        release.wait(timeout=5)
        return AGENT_RESULT

    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", slow_agent)
    first = client.post("/evaluations")

    try:
        second = client.post("/experiments")

        assert second.status_code == 409
        assert "already running" in second.json()["detail"]
    finally:
        release.set()

    assert wait_for_job(client, first.json()["job_id"])["status"] == "done"


@pytest.mark.integration
def test_new_job_is_allowed_after_the_previous_one_finishes(everfit_env, client, monkeypatch):
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: AGENT_RESULT)
    first = client.post("/evaluations").json()["job_id"]
    wait_for_job(client, first)

    second = client.post("/experiments", json={"incident_id": "inc-1"})

    assert second.status_code == 200
    assert second.json()["job_id"] != first


@pytest.mark.integration
def test_evaluation_needs_a_connected_database(everfit_env):
    client = everfit_env.client("new@example.edu", connected=False)

    response = client.post("/evaluations")

    assert response.status_code == 409
    assert "Connect your database" in response.json()["detail"]


@pytest.mark.integration
def test_evaluation_needs_a_reference_model(everfit_env):
    client = everfit_env.client("new@example.edu", with_model=False)

    assert client.post("/evaluations").status_code == 409


@pytest.mark.integration
def test_experiment_for_an_unknown_incident_is_refused(client):
    assert client.post("/experiments", json={"incident_id": "not-mine"}).status_code == 404
    assert client.post("/experiments", json={"incident_id": "../x"}).status_code == 400


@pytest.mark.unit
def test_run_agent_returns_the_decision_file_the_agent_wrote(everfit_env, client, monkeypatch):
    job = _job(everfit_env)
    api = everfit_env.turbo_api

    def fake_agent(*args, **kwargs):
        out = api._ws_dir(job["workspace_id"]) / "inc-9"
        out.mkdir(parents=True)
        (out / "agent_decision.json").write_text(json.dumps(AGENT_RESULT), encoding="utf-8")
        return FakeProcess()

    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run", fake_agent)

    assert api.run_agent(job) == AGENT_RESULT


@pytest.mark.unit
def test_run_agent_falls_back_to_the_json_printed_by_the_agent(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    printed = "starting...\n" + json.dumps(AGENT_RESULT) + "\n"
    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: FakeProcess(stdout=printed))

    assert api.run_agent(_job(everfit_env)) == AGENT_RESULT


@pytest.mark.unit
def test_run_agent_fails_with_the_last_error_lines(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    crashed = FakeProcess(returncode=1, stderr="line1\nTraceback: boom")
    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: crashed)

    with pytest.raises(RuntimeError, match="boom"):
        api.run_agent(_job(everfit_env))


@pytest.mark.unit
def test_run_agent_fails_when_there_is_no_result(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: FakeProcess(stdout="nothing useful"))

    with pytest.raises(RuntimeError, match="no agent_decision.json"):
        api.run_agent(_job(everfit_env))


@pytest.mark.unit
def test_parse_last_json_finds_the_last_object_in_text(everfit_env):
    api = everfit_env.turbo_api
    assert api._parse_last_json('log {"a": 1} more {"b": 2} end') == {"b": 2}
    assert api._parse_last_json("no json here") is None


@pytest.mark.unit
def test_safe_id_blocks_path_tricks(everfit_env):
    api = everfit_env.turbo_api
    assert api._safe_id("inc-1_a") == "inc-1_a"
    assert api._safe_id("../etc") is None
    assert api._safe_id(None) is None
    assert api._safe_id("x" * 65) is None
