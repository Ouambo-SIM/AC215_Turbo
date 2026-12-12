"""The agent entry point uses the job's workspace context, never global credentials;
the data processor reads only the configured table."""
import sys
import types

import pandas as pd
import pytest
from everfit_testkit import GOOD_KEY, sample_records

pytestmark = pytest.mark.unit


class _FakeDecision:
    def __init__(self, payload):
        self.payload = payload

    def model_dump(self, mode="json"):
        return self.payload

    def model_dump_json(self, indent=2):
        import json

        return json.dumps(self.payload)


@pytest.fixture
def agent_main(monkeypatch):
    """Import agentic_monitoring.main with the heavy agent replaced by a recorder."""
    calls = {}

    class FakeAgent:
        def __init__(self, tools, model, max_tool_rounds):
            calls["model"] = model

        def investigate(self, **kwargs):
            calls.update(kwargs)
            return _FakeDecision({"incident_id": kwargs["incident_id"]})

    fake_mod = types.ModuleType("agentic_monitoring.agent.monitoring_agent")
    fake_mod.MonitoringAgent = FakeAgent
    monkeypatch.setitem(sys.modules, "agentic_monitoring.agent.monitoring_agent", fake_mod)
    fake_tools = types.ModuleType("agentic_monitoring.agent.tools.tool_registry")
    fake_tools.MONITORING_TOOLS = []
    monkeypatch.setitem(sys.modules, "agentic_monitoring.agent.tools.tool_registry", fake_tools)
    monkeypatch.delitem(sys.modules, "agentic_monitoring.main", raising=False)
    import agentic_monitoring.main as main

    monkeypatch.delenv("GCS_BUCKET_NAME", raising=False)
    monkeypatch.delenv("GS_BUCKET", raising=False)
    yield main, calls
    sys.modules.pop("agentic_monitoring.main", None)      # never leak the stubbed module


def test_agent_run_uses_the_jobs_workspace(everfit_env, agent_main, monkeypatch):
    main, calls = agent_main
    everfit_env.client("alice@example.edu")
    ws = everfit_env.store.get_user_by_email("alice@example.edu")["id"]
    job = everfit_env.store.create_job(ws, "experiment", max_global_active=3, stale_after_seconds=300,
                                       source_incident_id="inc-5")
    monkeypatch.setenv("SUPABASE_URL", "https://global.example")
    monkeypatch.setenv("SUPABASE_KEY", "global-key")
    monkeypatch.setenv("REFERENCE_MODEL_URI", "gs://shared/model.pkl")

    result = main.main(job_id=job["id"])

    assert calls["SUPABASE_KEY"] == f"{GOOD_KEY}-alice"
    assert calls["SUPABASE_URL"] == "https://abcdefghijklmnopqrst.supabase.co"
    assert calls["table"] == "Drift_Dataset" and calls["run_mode"] == "experiment"
    assert calls["source_incident_id"] == "inc-5"
    assert ws in calls["reference_model_uri"]
    assert result["incident_id"] == calls["incident_id"] and len(calls["incident_id"]) == 26


def test_agent_cli_without_job_uses_legacy_environment(agent_main, monkeypatch):
    main, calls = agent_main
    monkeypatch.delenv("EVERFIT_JOB_ID", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://dev.example")
    monkeypatch.setenv("SUPABASE_KEY", "dev-key")
    monkeypatch.setenv("EVERFIT_MONITORING_TABLE", "Dev_Table")

    main.main()

    assert calls["SUPABASE_KEY"] == "dev-key" and calls["table"] == "Dev_Table"


def test_agent_cli_without_credentials_fails(agent_main, monkeypatch):
    main, _ = agent_main
    for name in ("EVERFIT_JOB_ID", "SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="SUPABASE_URL"):
        main.main()


def test_agent_service_accepts_a_job_id(monkeypatch):
    from fastapi.testclient import TestClient

    import agentic_monitoring.app as service

    seen = {}
    fake = types.ModuleType("agentic_monitoring.main")
    fake.main = lambda **kw: seen.update(kw) or {"incident_id": "x"}
    monkeypatch.setitem(sys.modules, "agentic_monitoring.main", fake)
    client = TestClient(service.app)

    assert client.post("/run", json={"job_id": "abc123"}).json() == {"incident_id": "x"}
    assert seen == {"job_id": "abc123"}
    assert client.post("/run", json={"job_id": "../etc"}).status_code == 422


def test_local_reference_model_loads_from_path(tmp_path):
    import joblib

    from agentic_monitoring.agent.training.utilities.llm_utility_tools.read_reference_model import (
        load_pipeline_from_gcs,
    )

    path = tmp_path / "model.joblib"
    joblib.dump({"trusted": True}, path)
    assert load_pipeline_from_gcs(str(path)) == {"trusted": True}


# ---------------------------------------------------------------- data processor
class _Query:
    def __init__(self, log, records):
        self.log, self.records = log, records

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.log.append((name, args))
            return self
        return call

    def execute(self):
        return types.SimpleNamespace(data=self.records)


def test_fetch_reads_only_the_configured_table(monkeypatch):
    from data_processor import monitoring_data

    log = []
    fake = types.ModuleType("supabase")
    fake.create_client = lambda url, key, options=None: _Query(log, sample_records())
    fake.ClientOptions = lambda **kw: kw
    monkeypatch.setitem(sys.modules, "supabase", fake)

    rows = monitoring_data.fetch_monitoring_records("https://x.supabase.co", "k", table="Drift_Dataset", timeout=5)

    assert len(rows) == 40
    names = [n for n, _ in log]
    assert ("table", ("Drift_Dataset",)) in log
    assert not {"insert", "update", "delete", "upsert", "rpc"} & set(names)


@pytest.mark.parametrize("kwargs", [dict(table="x;drop"), dict(limit=0), dict(limit=5000)])
def test_fetch_rejects_bad_arguments(kwargs):
    from data_processor.monitoring_data import fetch_monitoring_records

    with pytest.raises(ValueError):
        fetch_monitoring_records("https://x.supabase.co", "k", **kwargs)


def test_default_table_is_drift_dataset():
    from data_processor.monitoring_data import DEFAULT_MONITORING_TABLE, get_supabase_data

    assert DEFAULT_MONITORING_TABLE == "Drift_Dataset"
    assert get_supabase_data.__defaults__[-1] == "Drift_Dataset"


def test_schema_check_returns_a_ready_frame():
    from data_processor.monitoring_data import check_monitoring_schema

    df, report = check_monitoring_schema(sample_records())

    assert isinstance(df, pd.DataFrame) and report["ready_for_drift"] and report["rows"] == 40
