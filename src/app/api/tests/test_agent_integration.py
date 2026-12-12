"""Unit tests for how the API talks to the monitoring agent (subprocess or deployed service)."""

import io
import json
import subprocess
import urllib.error

import pytest

DECISION = {"incident_id": "202611271200", "recommendation": {"action": "RUN_EXPERIMENT"}, "findings": []}


class FakeProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _job(env, kind="evaluation", incident=None):
    ws = env.store.get_user_by_email("alice@example.edu")["id"]
    return {"id": "jobabc", "workspace_id": ws, "kind": kind, "source_incident_id": incident}


@pytest.mark.unit
def test_agent_env_passes_only_the_job_id_and_drops_global_credentials(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setenv("SUPABASE_URL", "https://global.example")
    monkeypatch.setenv("SUPABASE_KEY", "global-secret")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "global-secret-2")
    monkeypatch.setenv("REFERENCE_MODEL_URI", "gs://shared/model.pkl")
    monkeypatch.delenv("GCS_BUCKET_NAME", raising=False)
    monkeypatch.setattr(api, "GS_BUCKET", "my-bucket")

    env = api._agent_env(_job(everfit_env, "experiment", "inc-7"))

    assert env["EVERFIT_JOB_ID"] == "jobabc"
    assert env["TURBO_RUN_MODE"] == "experiment"
    assert env["TURBO_SOURCE_INCIDENT_ID"] == "inc-7"
    assert env["GCS_BUCKET_NAME"] == "my-bucket"
    for name in ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "REFERENCE_MODEL_URI"):
        assert name not in env


@pytest.mark.unit
def test_agent_env_does_not_modify_the_api_process_environment(everfit_env, client, monkeypatch):
    import os

    monkeypatch.setenv("SUPABASE_KEY", "global-secret")
    everfit_env.turbo_api._agent_env(_job(everfit_env))

    assert os.environ["SUPABASE_KEY"] == "global-secret"
    assert "EVERFIT_JOB_ID" not in os.environ


@pytest.mark.unit
def test_decision_from_text_ignores_other_json_in_the_logs(everfit_env):
    text = 'log {"level": "info"}\n' + json.dumps(DECISION, indent=2) + '\n{"done": true}\n'

    assert everfit_env.turbo_api._decision_from_text(text) == DECISION


@pytest.mark.unit
def test_decision_from_text_returns_none_without_a_decision(everfit_env):
    api = everfit_env.turbo_api
    assert api._decision_from_text('{"level": "info"}') is None
    assert api._decision_from_text("no json here") is None


@pytest.mark.unit
def test_subprocess_decision_is_saved_in_the_users_workspace(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    job = _job(everfit_env)
    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run",
                        lambda *a, **k: FakeProcess(stdout=json.dumps(DECISION, indent=2)))

    assert api.run_agent(job) == DECISION

    saved = api._ws_dir(job["workspace_id"]) / DECISION["incident_id"] / "agent_decision.json"
    assert json.loads(saved.read_text()) == DECISION


@pytest.mark.unit
def test_subprocess_receives_the_job_environment(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    seen = {}

    def fake_run(*args, **kwargs):
        seen.update(kwargs["env"])
        return FakeProcess(stdout=json.dumps(DECISION))

    monkeypatch.setattr(api, "AGENT_URL", "")
    monkeypatch.setattr(api.subprocess, "run", fake_run)

    api.run_agent(_job(everfit_env))

    assert seen["EVERFIT_JOB_ID"] == "jobabc"


@pytest.mark.unit
def test_service_mode_posts_only_the_job_id(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.get_method(), request.get_header("Authorization"),
                      json.loads(request.data)))
        return FakeResponse(json.dumps(DECISION).encode())

    monkeypatch.setattr(api, "AGENT_URL", "https://agent.example")
    monkeypatch.setenv("AGENT_ID_TOKEN", "tok")
    monkeypatch.setattr(api.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(api.subprocess, "run",
                        lambda *a, **k: pytest.fail("must not start a subprocess in service mode"))
    job = _job(everfit_env)

    assert api.run_agent(job) == DECISION
    assert calls == [("https://agent.example/run", "POST", "Bearer tok", {"job_id": "jobabc"})]
    assert (api._ws_dir(job["workspace_id"]) / DECISION["incident_id"] / "agent_decision.json").exists()


def _service_raises(api, monkeypatch, error):
    def fake_urlopen(request, timeout):
        raise error

    monkeypatch.setattr(api, "AGENT_URL", "https://agent.example")
    monkeypatch.delenv("AGENT_ID_TOKEN", raising=False)
    monkeypatch.delenv("AGENT_AUTH", raising=False)
    monkeypatch.setattr(api.urllib.request, "urlopen", fake_urlopen)


@pytest.mark.unit
def test_service_http_error_becomes_a_clear_message(everfit_env, client, monkeypatch):
    err = urllib.error.HTTPError("u", 500, "boom", {}, io.BytesIO(b"Internal error"))
    _service_raises(everfit_env.turbo_api, monkeypatch, err)

    with pytest.raises(RuntimeError, match="HTTP 500"):
        everfit_env.turbo_api.run_agent(_job(everfit_env))


@pytest.mark.unit
def test_service_unreachable_becomes_a_clear_message(everfit_env, client, monkeypatch):
    _service_raises(everfit_env.turbo_api, monkeypatch, urllib.error.URLError("connection refused"))

    with pytest.raises(RuntimeError, match="Can't reach the agent service"):
        everfit_env.turbo_api.run_agent(_job(everfit_env))


@pytest.mark.unit
def test_service_timeout_is_reported_like_a_subprocess_timeout(everfit_env, client, monkeypatch):
    _service_raises(everfit_env.turbo_api, monkeypatch, TimeoutError())

    with pytest.raises(subprocess.TimeoutExpired):
        everfit_env.turbo_api.run_agent(_job(everfit_env))


@pytest.mark.unit
def test_service_answer_that_is_not_json_fails_clearly(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    monkeypatch.setattr(api, "AGENT_URL", "https://agent.example")
    monkeypatch.delenv("AGENT_ID_TOKEN", raising=False)
    monkeypatch.setattr(api.urllib.request, "urlopen", lambda r, timeout: FakeResponse(b"<html>"))

    with pytest.raises(RuntimeError, match="did not return JSON"):
        api.run_agent(_job(everfit_env))
