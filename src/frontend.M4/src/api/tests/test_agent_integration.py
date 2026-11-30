"""Tests for how the API talks to the monitoring agent (subprocess or deployed service)."""
import io
import json
import subprocess
import urllib.error

import pytest

import turbo_api

DECISION = {"incident_id": "202611271200", "recommendation": {"action": "RUN_EXPERIMENT"}, "findings": []}


class FakeProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


# ---------------------------------------------------------------- environment names
def test_agent_env_maps_the_api_names_to_the_agent_names(monkeypatch, client):
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("GCS_BUCKET_NAME", raising=False)
    monkeypatch.setenv("SUPABASE_KEY", "secret")
    monkeypatch.setattr(turbo_api, "GS_BUCKET", "my-bucket")

    env = turbo_api._agent_env()

    assert env["SUPABASE_SERVICE_ROLE_KEY"] == "secret"
    assert env["GCS_BUCKET_NAME"] == "my-bucket"


def test_agent_env_keeps_values_that_are_already_set(monkeypatch, client):
    monkeypatch.setenv("SUPABASE_KEY", "a")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "b")

    assert turbo_api._agent_env()["SUPABASE_SERVICE_ROLE_KEY"] == "b"


# ---------------------------------------------------------------- reading the printed decision
def test_decision_from_text_ignores_other_json_in_the_logs():
    text = 'log {"level": "info"}\n' + json.dumps(DECISION, indent=2) + '\n{"done": true}\n'

    assert turbo_api._decision_from_text(text) == DECISION


def test_decision_from_text_returns_none_without_a_decision():
    assert turbo_api._decision_from_text('{"level": "info"}') is None
    assert turbo_api._decision_from_text("no json here") is None


# ---------------------------------------------------------------- subprocess mode
def test_subprocess_decision_is_saved_locally_for_the_decisions_endpoint(monkeypatch, client):
    monkeypatch.setattr(turbo_api, "AGENT_URL", "")
    monkeypatch.setattr(turbo_api.subprocess, "run",
                        lambda *a, **k: FakeProcess(stdout=json.dumps(DECISION, indent=2)))

    assert turbo_api.run_agent() == DECISION

    saved = turbo_api.ARTIFACTS_DIR / DECISION["incident_id"] / "agent_decision.json"
    assert json.loads(saved.read_text()) == DECISION


def test_subprocess_receives_the_mapped_environment(monkeypatch, client):
    seen = {}

    def fake_run(*args, **kwargs):
        seen.update(kwargs["env"])
        return FakeProcess(stdout=json.dumps(DECISION))

    monkeypatch.setenv("SUPABASE_KEY", "secret")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.setattr(turbo_api, "AGENT_URL", "")
    monkeypatch.setattr(turbo_api.subprocess, "run", fake_run)

    turbo_api.run_agent()

    assert seen["SUPABASE_SERVICE_ROLE_KEY"] == "secret"


# ---------------------------------------------------------------- service mode
def test_service_mode_posts_to_run_and_saves_the_decision(monkeypatch, client):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.get_method(), request.get_header("Authorization")))
        return FakeResponse(json.dumps(DECISION).encode())

    monkeypatch.setattr(turbo_api, "AGENT_URL", "https://agent.example")
    monkeypatch.setenv("AGENT_ID_TOKEN", "tok")
    monkeypatch.setattr(turbo_api.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(turbo_api.subprocess, "run",
                        lambda *a, **k: pytest.fail("must not start a subprocess in service mode"))

    assert turbo_api.run_agent() == DECISION
    assert calls == [("https://agent.example/run", "POST", "Bearer tok")]
    assert (turbo_api.ARTIFACTS_DIR / DECISION["incident_id"] / "agent_decision.json").exists()


def _service_raises(monkeypatch, error):
    def fake_urlopen(request, timeout):
        raise error

    monkeypatch.setattr(turbo_api, "AGENT_URL", "https://agent.example")
    monkeypatch.delenv("AGENT_ID_TOKEN", raising=False)
    monkeypatch.delenv("AGENT_AUTH", raising=False)
    monkeypatch.setattr(turbo_api.urllib.request, "urlopen", fake_urlopen)


def test_service_http_error_becomes_a_clear_message(monkeypatch, client):
    err = urllib.error.HTTPError("u", 500, "boom", {}, io.BytesIO(b"Internal error"))
    _service_raises(monkeypatch, err)

    with pytest.raises(RuntimeError, match="HTTP 500"):
        turbo_api.run_agent()


def test_service_unreachable_becomes_a_clear_message(monkeypatch, client):
    _service_raises(monkeypatch, urllib.error.URLError("connection refused"))

    with pytest.raises(RuntimeError, match="Can't reach the agent service"):
        turbo_api.run_agent()


def test_service_timeout_is_reported_like_a_subprocess_timeout(monkeypatch, client):
    _service_raises(monkeypatch, TimeoutError())

    with pytest.raises(subprocess.TimeoutExpired):
        turbo_api.run_agent()


def test_service_answer_that_is_not_json_fails_clearly(monkeypatch, client):
    monkeypatch.setattr(turbo_api, "AGENT_URL", "https://agent.example")
    monkeypatch.delenv("AGENT_ID_TOKEN", raising=False)
    monkeypatch.setattr(turbo_api.urllib.request, "urlopen", lambda r, timeout: FakeResponse(b"<html>"))

    with pytest.raises(RuntimeError, match="did not return JSON"):
        turbo_api.run_agent()
