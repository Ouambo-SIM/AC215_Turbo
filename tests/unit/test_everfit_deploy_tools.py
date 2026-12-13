"""Deployment configuration (kubernetes/configure-env.py) and load-test statistics."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit

INFRA = {
    "training_region": "us-east1",
    "training_bucket": "test-training-bucket",
    "training_job": "test-training-job","deployment_project": "dep-proj", "training_project": "train-proj", "region": "us-central1",
         "artifacts_bucket": "art-bucket", "reference_model_uri": "gs://train/reference_model/model.pkl",
         "app_service_account": "turbo-app@dep-proj.iam.gserviceaccount.com"}
ENV = {"EVERFIT_DATABASE_URL": "postgresql://u:dbpw@host:6543/postgres", "EVERFIT_SESSION_SECRET": "s" * 48,
       "EVERFIT_ENCRYPTION_KEY": "enc-key", "EVERFIT_AUTHORIZED_EMAILS": "a@x.edu",
       "OPENAI_API_KEY": "sk-openai", "WANDB_API_KEY": "wb-key", "SUPABASE_KEY": "global-sb-key",
       "MONITORING_MODEL": "gpt-x", "TURBO_EXPERIMENT_ALLOW_TRAINING": "1", "GS_BUCKET": "ignored"}


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[name] = module          # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def cfg():
    return _load("kubernetes/configure-env.py", "configure_env")


def test_backend_pods_get_only_backend_secrets(cfg):
    secrets = cfg.backend_secrets(ENV)
    assert set(secrets) == {"EVERFIT_DATABASE_URL", "EVERFIT_SESSION_SECRET", "EVERFIT_ENCRYPTION_KEY",
                            "EVERFIT_AUTHORIZED_EMAILS"}


def test_backend_config_forces_cloud_run_and_safe_settings(cfg):
    config = cfg.backend_config(ENV, INFRA)
    assert config["AGENT_RUNNER"] == "cloudrun"
    assert config["EVERFIT_AGENT_JOB"] == "projects/dep-proj/locations/us-central1/jobs/everfit-agent"
    assert config["EVERFIT_COOKIE_SECURE"] == "1" and config["EVERFIT_LOCAL_DEV_UPLOADS"] == "0"
    assert config["EVERFIT_ALLOW_SIMULATED_RUNNER"] == "0" and config["GS_BUCKET"] == "art-bucket"
    assert "MONITORING_MODEL" not in config and "TURBO_EXPERIMENT_ALLOW_TRAINING" not in config
    assert not any(v in json.dumps(config) for v in ("sk-openai", "dbpw", "enc-key"))


def test_agent_config_carries_agent_settings_but_no_secrets(cfg):
    config = cfg.agent_config(ENV, INFRA)
    assert config["MONITORING_MODEL"] == "gpt-x" and config["TURBO_EXPERIMENT_ALLOW_TRAINING"] == "1"
    assert config["TURBO_USE_ADC_DIRECT"] == "1" and config["EVERFIT_DB_POOL_SIZE"] == "1"
    assert not any(v in json.dumps(config) for v in ("sk-openai", "dbpw", "enc-key", "wb-key", "global-sb-key"))


def test_monitoring_configuration_reaches_agent_not_public_backend(cfg):
    configured = {**ENV, "EVERFIT_MONITOR_RECENT_ROWS": "14",
                  "EVERFIT_MONITOR_DRIFT_EXCLUDE": "id,month"}
    agent = cfg.agent_config(configured, INFRA)
    backend = cfg.backend_config(configured, INFRA)
    assert agent["EVERFIT_MONITOR_RECENT_ROWS"] == "14"
    assert agent["EVERFIT_MONITOR_DRIFT_EXCLUDE"] == "id,month"
    assert "EVERFIT_MONITOR_RECENT_ROWS" not in backend
    assert "EVERFIT_MONITOR_DRIFT_EXCLUDE" not in backend


def test_training_stays_off_unless_enabled(cfg):
    env = {k: v for k, v in ENV.items() if k != "TURBO_EXPERIMENT_ALLOW_TRAINING"}
    assert cfg.agent_config(env, INFRA)["TURBO_EXPERIMENT_ALLOW_TRAINING"] == "0"


def test_missing_required_values_are_named_not_shown(cfg):
    with pytest.raises(cfg.ConfigError, match="EVERFIT_SESSION_SECRET"):
        cfg.backend_secrets({"EVERFIT_DATABASE_URL": "x", "EVERFIT_ENCRYPTION_KEY": "y"})
    with pytest.raises(cfg.ConfigError, match="OPENAI_API_KEY"):
        cfg.agent_secret_values({"EVERFIT_DATABASE_URL": "x", "EVERFIT_ENCRYPTION_KEY": "y"})


def test_cloud_run_secret_mapping(cfg):
    assert cfg.cloud_run_secret_flag(ENV) == (
        "EVERFIT_DATABASE_URL=everfit-database-url:latest,EVERFIT_ENCRYPTION_KEY=everfit-encryption-key:latest,"
        "OPENAI_API_KEY=everfit-openai-api-key:latest,WANDB_API_KEY=everfit-wandb-api-key:latest")
    assert set(cfg.agent_secret_values(ENV).values()) == {"postgresql://u:dbpw@host:6543/postgres",
                                                          "enc-key", "sk-openai", "wb-key"}


def test_env_vars_file_is_valid_yaml(cfg, tmp_path):
    yaml = pytest.importorskip("yaml")
    path = tmp_path / "env.yaml"
    cfg.write_env_vars_yaml({"A": "x: y", "B": 'quote"d'}, path)
    assert yaml.safe_load(path.read_text()) == {"A": "x: y", "B": 'quote"d'}


def test_kubernetes_secret_is_base64_encoded(cfg):
    import base64

    resource = cfg.k8s_resource("Secret", "turbo-secrets", {"K": "v"})
    assert resource["data"] == {"K": base64.b64encode(b"v").decode()} and resource["type"] == "Opaque"


class FakeGcloud:
    def __init__(self, exists=True, current="old", versions=("v3", "v2", "v1")):
        self.calls, self.exists, self.current, self.versions = [], exists, current, versions

    def __call__(self, command, **kw):
        self.calls.append((command, kw.get("input")))
        args = command[1:]
        ok = lambda out="": subprocess.CompletedProcess(command, 0, out, "")  # noqa: E731
        if args[:2] == ["secrets", "describe"]:
            return subprocess.CompletedProcess(command, 0 if self.exists else 1, "", "")
        if args[:3] == ["secrets", "versions", "access"]:
            return ok(self.current) if self.exists else subprocess.CompletedProcess(command, 1, "", "")
        if args[:3] == ["secrets", "versions", "list"]:
            return ok("\n".join(f"projects/p/secrets/s/versions/{v}" for v in self.versions))
        return ok()


def test_secret_sync_sends_values_on_stdin_and_destroys_old_versions(cfg):
    run = FakeGcloud(current="old-value")

    assert cfg.sync_secret("p", "everfit-openai-api-key", "new-value", "serviceAccount:sa", run=run) == "updated"

    for command, stdin in run.calls:
        assert "new-value" not in " ".join(command)          # never on the command line
    added = [c for c in run.calls if c[0][1:4] == ["secrets", "versions", "add"]]
    assert added and added[0][1] == "new-value"
    destroyed = [c[0][4] for c in run.calls if c[0][1:4] == ["secrets", "versions", "destroy"]]
    assert destroyed == ["v2", "v1"]
    assert any("roles/secretmanager.secretAccessor" in " ".join(c[0]) for c in run.calls)


def test_secret_sync_skips_unchanged_values(cfg):
    run = FakeGcloud(current="same")
    assert cfg.sync_secret("p", "s", "same", "serviceAccount:sa", run=run) == "unchanged"
    assert not any(c[0][1:4] == ["secrets", "versions", "add"] for c in run.calls)


def test_secret_sync_creates_missing_secrets(cfg):
    run = FakeGcloud(exists=False, versions=("v1",))
    assert cfg.sync_secret("p", "s", "value", "serviceAccount:sa", run=run) == "created"
    assert any(c[0][1:3] == ["secrets", "create"] for c in run.calls)


# ---------------------------------------------------------------- load test statistics
@pytest.fixture(scope="module")
def lt():
    return _load("scripts/load_test.py", "load_test")


def test_percentiles(lt):
    values = list(range(1, 101))
    assert lt.percentile(values, 50) == pytest.approx(50.5)
    assert lt.percentile(values, 95) == pytest.approx(95.05)
    assert lt.percentile([], 50) is None and lt.percentile([7], 99) == 7


def test_summary_counts_errors_and_throughput(lt):
    stats = lt.Stats()
    for ms in (10, 20, 30):
        stats.record("/auth/me", 200, ms)
    stats.record("/auth/me", 503, 100)
    stats.record("/models", "ConnectTimeout", 15000)
    stats.finished = stats.started + 2
    s = stats.summary()
    assert s["requests"] == 5 and s["errors"] == 2 and s["error_rate"] == 0.4
    assert s["throughput_rps"] == 2.5 and s["endpoints"]["/auth/me"]["statuses"] == {"200": 3, "503": 1}
    assert "| `/models` | 1 | 1 |" in lt.render_markdown(s)


def test_paid_jobs_need_explicit_confirmation(lt):
    with pytest.raises(SystemExit, match="costs-money"):
        lt.main(["--base-url", "http://x", "--start-jobs"])


def test_training_infrastructure_reaches_agent(cfg):
    agent = cfg.agent_config(ENV, INFRA)
    backend = cfg.backend_config(ENV, INFRA)

    expected = {
        "TRAINING_PROJECT": INFRA["training_project"],
        "TRAINING_REGION": INFRA["training_region"],
        "TRAINING_BUCKET": INFRA["training_bucket"],
        "TRAINING_JOB": INFRA["training_job"],
    }

    for key, value in expected.items():
        assert agent[key] == value
        assert key not in backend

    assert agent["TURBO_USE_ADC_DIRECT"] == "1"
    assert agent["TRAINING_SERVICE_ACCOUNT"] == INFRA["app_service_account"]
    assert agent["ARTIFACTS_SERVICE_ACCOUNT"] == INFRA["app_service_account"]
