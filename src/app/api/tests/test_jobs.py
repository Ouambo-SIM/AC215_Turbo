"""API tests: starting agent jobs (/evaluations, /experiments) and reading them (/jobs/{id}).

The real agent takes minutes and needs API keys, so these tests replace it with a fake
that returns a result, crashes, times out, or waits. The job logic around it is the real code.
"""
import json
import subprocess
import threading
import time

import pytest

import turbo_api

AGENT_RESULT = {"incident_id": "inc-1", "executive_summary": "All good.", "findings": []}


def wait_for_job(client, job_id, timeout=5.0):
    """Poll /jobs/{id} until the job is no longer running."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("The job did not finish in time.")


@pytest.mark.parametrize("path, kind", [("/evaluations", "evaluation"), ("/experiments", "experiment")])
def test_job_finishes_with_the_agent_result(client, monkeypatch, path, kind):
    monkeypatch.setattr(turbo_api, "run_agent", lambda: AGENT_RESULT)

    started = client.post(path)

    assert started.status_code == 200
    job = wait_for_job(client, started.json()["job_id"])
    assert job["kind"] == kind
    assert job["status"] == "done"
    assert job["result"] == AGENT_RESULT


def test_job_reports_an_agent_crash(client, monkeypatch):
    def crash():
        raise RuntimeError("The agent stopped with an error: boom")

    monkeypatch.setattr(turbo_api, "run_agent", crash)

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error"
    assert "boom" in job["error"]


def test_job_reports_a_timeout(client, monkeypatch):
    def too_slow():
        raise subprocess.TimeoutExpired(cmd="agent", timeout=1)

    monkeypatch.setattr(turbo_api, "run_agent", too_slow)

    job = wait_for_job(client, client.post("/evaluations").json()["job_id"])

    assert job["status"] == "error"
    assert "took more than" in job["error"]


def test_second_job_is_refused_while_the_agent_is_busy(client, monkeypatch):
    release = threading.Event()

    def slow_agent():
        release.wait(timeout=5)
        return AGENT_RESULT

    monkeypatch.setattr(turbo_api, "run_agent", slow_agent)
    first = client.post("/evaluations")
    try:
        second = client.post("/experiments")

        assert second.status_code == 409
        assert "already working" in second.json()["detail"]
    finally:
        release.set()
    assert wait_for_job(client, first.json()["job_id"])["status"] == "done"


def test_new_job_is_allowed_after_the_previous_one_finishes(client, monkeypatch):
    monkeypatch.setattr(turbo_api, "run_agent", lambda: AGENT_RESULT)
    first = client.post("/evaluations").json()["job_id"]
    wait_for_job(client, first)

    second = client.post("/experiments")

    assert second.status_code == 200
    assert second.json()["job_id"] != first


# ---------------------------------------------------------------- run_agent itself
class FakeProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_run_agent_returns_the_decision_file_the_agent_wrote(monkeypatch, client):
    def fake_agent(*args, **kwargs):
        out = turbo_api.ARTIFACTS_DIR / "inc-9"
        out.mkdir(parents=True)
        (out / "agent_decision.json").write_text(json.dumps(AGENT_RESULT), encoding="utf-8")
        return FakeProcess()

    monkeypatch.setattr(turbo_api.subprocess, "run", fake_agent)

    assert turbo_api.run_agent() == AGENT_RESULT


def test_run_agent_falls_back_to_the_json_printed_by_the_agent(monkeypatch, client):
    printed = "starting...\n" + json.dumps(AGENT_RESULT) + "\n"
    monkeypatch.setattr(turbo_api.subprocess, "run", lambda *a, **k: FakeProcess(stdout=printed))

    assert turbo_api.run_agent() == AGENT_RESULT


def test_run_agent_fails_with_the_last_error_lines(monkeypatch, client):
    crashed = FakeProcess(returncode=1, stderr="line1\nTraceback: boom")
    monkeypatch.setattr(turbo_api.subprocess, "run", lambda *a, **k: crashed)

    with pytest.raises(RuntimeError, match="boom"):
        turbo_api.run_agent()


def test_run_agent_fails_when_there_is_no_result(monkeypatch, client):
    monkeypatch.setattr(turbo_api.subprocess, "run", lambda *a, **k: FakeProcess(stdout="nothing useful"))

    with pytest.raises(RuntimeError, match="no agent_decision.json"):
        turbo_api.run_agent()


# ---------------------------------------------------------------- small helpers
def test_parse_last_json_finds_the_last_object_in_text():
    assert turbo_api._parse_last_json('log {"a": 1} more {"b": 2} end') == {"b": 2}
    assert turbo_api._parse_last_json("no json here") is None


def test_safe_id_blocks_path_tricks():
    assert turbo_api._safe_id("inc-1_a") == "inc-1_a"
    assert turbo_api._safe_id("../etc") is None
    assert turbo_api._safe_id(None) is None
