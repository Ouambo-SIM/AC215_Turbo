#!/usr/bin/env python3
"""Configure the cluster and the Cloud Run agent job from secrets/turbo.env (one source).

    python3 kubernetes/configure-env.py                          # ConfigMap + Secret only
    python3 kubernetes/configure-env.py \\
        --cloud-run-env-file /tmp/agent-env.yaml \\
        --cloud-run-secrets-file /tmp/agent-secrets.txt \\
        --sync-secret-manager                                    # + agent job settings

Values are read through `docker compose config` (the same resolution as local runs) and
never printed: only variable and secret NAMES appear in the output. Secret values are
passed to kubectl and gcloud on stdin, never as command-line arguments.

Least privilege:
- Backend pods (Kubernetes Secret) get only the sign-in, session and app-database secrets.
  They never receive the OpenAI or W&B keys: agent runs happen in the Cloud Run job.
- The Cloud Run agent job gets its secrets from Secret Manager (synced here from
  secrets/turbo.env, older versions destroyed) and its settings from an env-vars file.
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT_JOB_NAME = "everfit-agent"

# Backend pods (Kubernetes Secret "turbo-secrets").
BACKEND_SECRET_KEYS = (
    "EVERFIT_DATABASE_URL",
    "EVERFIT_SESSION_SECRET",
    "EVERFIT_ENCRYPTION_KEY",
    "EVERFIT_AUTHORIZED_EMAILS",
)
BACKEND_REQUIRED = ("EVERFIT_DATABASE_URL", "EVERFIT_SESSION_SECRET", "EVERFIT_ENCRYPTION_KEY")

# Cloud Run agent job: environment variable -> Secret Manager secret.
AGENT_SECRETS = {
    "EVERFIT_DATABASE_URL": "everfit-database-url",
    "EVERFIT_ENCRYPTION_KEY": "everfit-encryption-key",
    "OPENAI_API_KEY": "everfit-openai-api-key",
    "WANDB_API_KEY": "everfit-wandb-api-key",
}
AGENT_REQUIRED = ("EVERFIT_DATABASE_URL", "EVERFIT_ENCRYPTION_KEY", "OPENAI_API_KEY")

CONFIG_KEYS = (
    "SUPABASE_URL",
    "GCS_BUCKET_NAME",
    "GOOGLE_CLOUD_PROJECT",
    "REFERENCE_MODEL_URI",
    "TRAINING_SERVICE_ACCOUNT",
    "AGENT_TIMEOUT_SECONDS",
    "GS_BUCKET",
    "GCS_PREFIX",
    "ARTIFACTS_PROJECT",
    "ARTIFACTS_SERVICE_ACCOUNT",
    "MONITORING_MODEL",
    "MONITORING_MAX_TOOL_ROUNDS",
    "WANDB_ENTITY",
    "WANDB_PROJECT",
    "TURBO_EXPERIMENT_ONE_SHOT",
    "TURBO_EXPERIMENT_REPLAY_RUN_ID",
    "TURBO_EXPERIMENT_ALLOW_TRAINING",
    "EVERFIT_MODEL_STORE_URI",
    "EVERFIT_DEMO_MODEL_URI",
    "EVERFIT_SESSION_HOURS",
    "EVERFIT_MAX_UPLOAD_MB",
    "MAX_CONCURRENT_AGENT_RUNS",
    # Configurable drift and production prediction evidence (agent only).
    "EVERFIT_MONITOR_TARGET_COLUMN",
    "EVERFIT_MONITOR_TIMESTAMP_COLUMN",
    "EVERFIT_MONITOR_RECENT_ROWS",
    "EVERFIT_MONITOR_MIN_HISTORY_ROWS",
    "EVERFIT_MONITOR_MAX_DRIFT_FEATURES",
    "EVERFIT_MONITOR_DRIFT_ALPHA",
    "EVERFIT_MONITOR_DEGRADATION_THRESHOLD",
    "EVERFIT_MONITOR_DRIFT_EXCLUDE",
    "EVERFIT_MONITOR_DRIFT_PRIORITY",
)

# Settings the backend pods need; everything else in CONFIG_KEYS is for the agent job.
AGENT_ONLY_CONFIG = ("SUPABASE_URL", "MONITORING_MODEL", "MONITORING_MAX_TOOL_ROUNDS",
                     "WANDB_ENTITY", "WANDB_PROJECT", "TURBO_EXPERIMENT_ONE_SHOT",
                     "TURBO_EXPERIMENT_REPLAY_RUN_ID", "TURBO_EXPERIMENT_ALLOW_TRAINING",
                     "AGENT_TIMEOUT_SECONDS",
                     "EVERFIT_MONITOR_TARGET_COLUMN", "EVERFIT_MONITOR_TIMESTAMP_COLUMN",
                     "EVERFIT_MONITOR_RECENT_ROWS", "EVERFIT_MONITOR_MIN_HISTORY_ROWS",
                     "EVERFIT_MONITOR_MAX_DRIFT_FEATURES", "EVERFIT_MONITOR_DRIFT_ALPHA",
                     "EVERFIT_MONITOR_DEGRADATION_THRESHOLD", "EVERFIT_MONITOR_DRIFT_EXCLUDE",
                     "EVERFIT_MONITOR_DRIFT_PRIORITY")


class ConfigError(RuntimeError):
    pass


def read_json(command, cwd=ROOT):
    return json.loads(subprocess.check_output(command, cwd=cwd, text=True))


def compose_environment() -> dict:
    compose = read_json(["docker", "compose", "-f", "src/app/docker-compose.integration.yml",
                         "config", "--format", "json"])
    return {k: v for k, v in compose["services"]["turbo-api"]["environment"].items() if v is not None}


def agent_job_path(infra: dict) -> str:
    return (f"projects/{infra['deployment_project']}/locations/{infra['region']}"
            f"/jobs/{AGENT_JOB_NAME}")


def shared_config(env: dict, infra: dict) -> dict:
    """Non-secret settings common to backend pods and the agent job."""
    config = {k: str(env[k]) for k in CONFIG_KEYS if env.get(k) not in (None, "")}
    config.update({
        "GOOGLE_CLOUD_PROJECT": infra["training_project"],
        "GCS_BUCKET_NAME": infra["artifacts_bucket"],
        "GS_BUCKET": infra["artifacts_bucket"],
        "ARTIFACTS_PROJECT": infra["training_project"],
        "REFERENCE_MODEL_URI": infra["reference_model_uri"],
        "ARTIFACTS_DIR": "/app/artifacts",
        "PYTHONUNBUFFERED": "1",
        "TURBO_USE_ADC_DIRECT": "1",
    })
    config.setdefault("TURBO_EXPERIMENT_ALLOW_TRAINING", "0")
    return config


def backend_config(env: dict, infra: dict) -> dict:
    config = {k: v for k, v in shared_config(env, infra).items() if k not in AGENT_ONLY_CONFIG}
    config.update({
        # Agent runs go to the Cloud Run job; pods keep no job state.
        "AGENT_RUNNER": "cloudrun",
        "EVERFIT_AGENT_JOB": agent_job_path(infra),
        "EVERFIT_RECOVERY_TRAINING_BUCKET": infra["training_bucket"],
        "AGENT_URL": "",
        # Secure cookies, proxy-aware throttling, no untrusted pickle uploads.
        "EVERFIT_COOKIE_SECURE": "1",
        "EVERFIT_TRUST_PROXY": "1",
        "EVERFIT_LOCAL_DEV_UPLOADS": "0",
        "EVERFIT_ALLOW_SIMULATED_RUNNER": "0",
        "EVERFIT_DB_POOL_SIZE": "3",
        "EVERFIT_DB_MAX_OVERFLOW": "2",
    })
    return config


def agent_config(env: dict, infra: dict) -> dict:
    config = shared_config(env, infra)
    config.update({
        "TRAINING_PROJECT": infra["training_project"],
        "TRAINING_REGION": infra["training_region"],
        "TRAINING_BUCKET": infra["training_bucket"],
        "TRAINING_JOB": infra["training_job"],
        "TRAINING_SERVICE_ACCOUNT": infra["app_service_account"],
        "ARTIFACTS_SERVICE_ACCOUNT": infra["app_service_account"],
    })
    config.update({"EVERFIT_DB_POOL_SIZE": "1", "EVERFIT_DB_MAX_OVERFLOW": "1",
                   "TURBO_RUN_MODE": "evaluation"})
    return config


def backend_secrets(env: dict) -> dict:
    missing = [k for k in BACKEND_REQUIRED if not env.get(k)]
    if missing:
        raise ConfigError("Missing from secrets/turbo.env: " + ", ".join(missing))
    return {k: str(env[k]) for k in BACKEND_SECRET_KEYS if env.get(k)}


def agent_secret_values(env: dict) -> dict:
    """{secret name: value} for Secret Manager (values stay in memory only)."""
    missing = [k for k in AGENT_REQUIRED if not env.get(k)]
    if missing:
        raise ConfigError("Missing from secrets/turbo.env: " + ", ".join(missing))
    return {AGENT_SECRETS[k]: str(env[k]) for k in AGENT_SECRETS if env.get(k)}


def cloud_run_secret_flag(env: dict) -> str:
    """Value for `gcloud run jobs deploy --set-secrets`."""
    return ",".join(f"{var}={AGENT_SECRETS[var]}:latest" for var in AGENT_SECRETS if env.get(var))


def write_env_vars_yaml(config: dict, path: Path) -> None:
    """gcloud --env-vars-file format (JSON strings are valid YAML scalars)."""
    lines = [f"{json.dumps(k)}: {json.dumps(str(v))}" for k, v in sorted(config.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- Kubernetes
def k8s_resource(kind: str, name: str, values: dict, namespace: str = "turbo") -> dict:
    resource = {"apiVersion": "v1", "kind": kind, "metadata": {"name": name, "namespace": namespace}}
    if kind == "Secret":
        resource["type"] = "Opaque"
        resource["data"] = {k: base64.b64encode(v.encode()).decode("ascii") for k, v in values.items()}
    else:
        resource["data"] = values
    return resource


def apply_resource(kind: str, name: str, values: dict, run=subprocess.run) -> None:
    command = ["kubectl", "apply"]
    if kind == "Secret":
        command += ["--server-side", "--force-conflicts", "--field-manager=turbo-deployer"]
    command += ["-f", "-"]
    run(command, input=json.dumps(k8s_resource(kind, name, values)), text=True, check=True,
        stdout=subprocess.DEVNULL)


def verify_context(infra: dict) -> None:
    expected = f"gke_{infra['deployment_project']}_{infra['cluster_location']}_{infra['cluster_name']}"
    current = subprocess.check_output(["kubectl", "config", "current-context"], text=True).strip()
    if current != expected:
        raise ConfigError(f"Incorrect Kubernetes context.\nExpected: {expected}\nActual: {current}")
    print(f"Verified Kubernetes context: {current}")


# ---------------------------------------------------------------------------- Secret Manager
def _gcloud(args, run=subprocess.run, **kw):
    return run(["gcloud", *args], text=True, capture_output=True, **kw)


def sync_secret(project: str, name: str, value: str, member: str, run=subprocess.run) -> str:
    """Create the secret if needed, add a version only when the value changed, destroy
    older versions (each enabled version is billed) and grant the agent identity access.
    Returns 'created', 'updated' or 'unchanged'."""
    status = "unchanged"
    if _gcloud(["secrets", "describe", name, f"--project={project}"], run).returncode != 0:
        _gcloud(["secrets", "create", name, f"--project={project}", "--replication-policy=automatic",
                 "--quiet"], run, check=True)
        status = "created"
    current = _gcloud(["secrets", "versions", "access", "latest", f"--secret={name}",
                       f"--project={project}"], run)
    if name == "everfit-encryption-key" and status != "created":
        if current.returncode != 0 or current.stdout != value:
            raise ConfigError(
                "Refusing to replace the existing encryption key."
            )

    if current.returncode != 0 or current.stdout != value:
        _gcloud(["secrets", "versions", "add", name, f"--project={project}", "--data-file=-",
                 "--quiet"], run, input=value, check=True)
        status = "updated" if status == "unchanged" else status
        listed = _gcloud(["secrets", "versions", "list", name, f"--project={project}",
                          "--filter=state=ENABLED", "--sort-by=~createTime", "--format=value(name)"],
                         run, check=True)
        for old in ([] if name == "everfit-encryption-key"
                    else [v for v in listed.stdout.split() if v][1:]):
            _gcloud(["secrets", "versions", "destroy", old.rsplit("/", 1)[-1], f"--secret={name}",
                     f"--project={project}", "--quiet"], run, check=True)
    _gcloud(["secrets", "add-iam-policy-binding", name, f"--project={project}", f"--member={member}",
             "--role=roles/secretmanager.secretAccessor", "--condition=None", "--quiet"], run, check=True)
    return status


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Configure EverFit.ai from secrets/turbo.env.")
    parser.add_argument("--cloud-run-env-file", type=Path)
    parser.add_argument("--cloud-run-secrets-file", type=Path)
    parser.add_argument("--sync-secret-manager", action="store_true")
    parser.add_argument("--skip-kubernetes", action="store_true")
    args = parser.parse_args(argv)

    env = compose_environment()
    infra = read_json(["pulumi", "stack", "output", "--json"], ROOT / "infrastructure")

    # EVERFIT_ENCRYPTION_GUARD_V1
    # Validate before modifying Kubernetes or Secret Manager.
    encryption_key = env.get("EVERFIT_ENCRYPTION_KEY")
    if not encryption_key:
        raise ConfigError("EVERFIT_ENCRYPTION_KEY is required.")

    existing = _gcloud([
        "secrets", "describe", "everfit-encryption-key",
        f"--project={infra['deployment_project']}",
    ])

    if existing.returncode == 0:
        current = _gcloud([
            "secrets", "versions", "access", "latest",
            "--secret=everfit-encryption-key",
            f"--project={infra['deployment_project']}",
        ])
        if current.returncode != 0:
            raise ConfigError(
                "Cannot verify the existing encryption key. "
                "Deployment stopped to protect workspace credentials."
            )
        if current.stdout != encryption_key:
            raise ConfigError(
                "Encryption key mismatch. Restore the existing "
                "production key before deploying. "
                "Automatic key rotation is prohibited."
            )
    elif "NOT_FOUND" not in existing.stderr.upper():
        raise ConfigError(
            "Cannot verify production encryption configuration."
        )

    if not args.skip_kubernetes:
        verify_context(infra)
        config, secrets = backend_config(env, infra), backend_secrets(env)
        apply_resource("ConfigMap", "turbo-config", config)
        apply_resource("Secret", "turbo-secrets", secrets)
        print(f"Configured {len(config)} backend settings and {len(secrets)} backend secrets "
              f"({', '.join(sorted(secrets))}).")

    if args.cloud_run_env_file:
        agent = agent_config(env, infra)
        write_env_vars_yaml(agent, args.cloud_run_env_file)
        print(f"Wrote {len(agent)} agent job settings.")
    if args.cloud_run_secrets_file:
        args.cloud_run_secrets_file.write_text(cloud_run_secret_flag(env), encoding="utf-8")
    if args.sync_secret_manager:
        member = f"serviceAccount:{infra['app_service_account']}"
        for name, value in agent_secret_values(env).items():
            status = sync_secret(infra["deployment_project"], name, value, member)
            print(f"Secret Manager: {name} {status}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ConfigError as exc:
        raise SystemExit(f"ERROR: {exc}") from None
