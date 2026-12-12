import json
import subprocess
from pathlib import Path
import base64

ROOT = Path(__file__).resolve().parent.parent

SECRET_KEYS = {
    "EVERFIT_DATABASE_URL",
    "EVERFIT_SESSION_SECRET",
    "EVERFIT_ENCRYPTION_KEY",
    "EVERFIT_AUTHORIZED_EMAILS",
    "OPENAI_API_KEY",
    "SUPABASE_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "WANDB_API_KEY",
}

CONFIG_KEYS = {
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
    "EVERFIT_MODEL_STORE_URI",
    "EVERFIT_DEMO_MODEL_URI",
    "EVERFIT_SESSION_HOURS",
    "EVERFIT_MAX_UPLOAD_MB",
    "MAX_CONCURRENT_AGENT_RUNS",
}


def read_json(command, cwd):
    result = subprocess.check_output(
        command, cwd=cwd, text=True
    )
    return json.loads(result)


# Read resolved environment from the existing Docker Compose.
compose = read_json(
    [
        "docker", "compose",
        "-f",
        "src/app/docker-compose.integration.yml",
        "config", "--format", "json",
    ],
    ROOT,
)

env = compose["services"]["turbo-api"]["environment"]

# Retrieve infrastructure configuration from Pulumi.
infra = read_json(
    ["pulumi", "stack", "output", "--json"],
    ROOT / "infrastructure",
)

expected_context = (
    f"gke_{infra['deployment_project']}_"
    f"{infra['cluster_location']}_"
    f"{infra['cluster_name']}"
)

current_context = subprocess.check_output(
    ["kubectl", "config", "current-context"],
    text=True,
).strip()

if current_context != expected_context:
    raise RuntimeError(
        f"Incorrect Kubernetes context.\n"
        f"Expected: {expected_context}\n"
        f"Actual: {current_context}"
    )

print(f"Verified Kubernetes context: {current_context}")


# Separate credentials from ordinary configuration.
secrets = {
    k: str(env[k])
    for k in SECRET_KEYS
    if env.get(k)
}

config = {
    k: str(env[k])
    for k in CONFIG_KEYS
    if env.get(k) is not None
}

# Override infrastructure-dependent values.
config.update({
    "GOOGLE_CLOUD_PROJECT": infra["training_project"],
    "GCS_BUCKET_NAME": infra["artifacts_bucket"],
    "GS_BUCKET": infra["artifacts_bucket"],
    "ARTIFACTS_PROJECT": infra["training_project"],
    "REFERENCE_MODEL_URI": infra["reference_model_uri"],
})

# Enforce controlled initial deployment settings.
config.update({
    "AGENT_URL": "",
    "ARTIFACTS_DIR": "/app/artifacts",
    "PYTHONUNBUFFERED": "1",
    "TURBO_USE_ADC_DIRECT": "1",
    "TURBO_RUN_MODE": "evaluation",
    "TURBO_EXPERIMENT_ALLOW_TRAINING": "0",
    # EverFit.ai: secure session cookies, no untrusted pickle uploads in the cluster.
    "EVERFIT_COOKIE_SECURE": "1",
    "EVERFIT_TRUST_PROXY": "1",
    "EVERFIT_LOCAL_DEV_UPLOADS": "0",
})


def apply_resource(kind, name, values):
    resource = {
        "apiVersion": "v1",
        "kind": kind,
        "metadata": {
            "name": name,
            "namespace": "turbo",
        },
    }

    if kind == "Secret":
        resource["type"] = "Opaque"

        resource["data"] = {
            key: base64.b64encode(
                value.encode("utf-8")
            ).decode("ascii")
            for key, value in values.items()
        }

    else:
        resource["data"] = values

    command = ["kubectl", "apply"]

    if kind == "Secret":
        command.extend([
            "--server-side",
            "--field-manager=turbo-deployer",
        ])

    command.extend(["-f", "-"])

    subprocess.run(
        command,
        input=json.dumps(resource),
        text=True,
        check=True,
    )

for required in ("OPENAI_API_KEY", "EVERFIT_DATABASE_URL",
                 "EVERFIT_SESSION_SECRET", "EVERFIT_ENCRYPTION_KEY"):
    if not secrets.get(required):
        # Only the name is printed, never a value.
        raise RuntimeError(f"{required} is missing from secrets/turbo.env")

apply_resource("ConfigMap", "turbo-config", config)
apply_resource("Secret", "turbo-secrets", secrets)

print(f"Configured {len(config)} environment settings.")
print(f"Configured {len(secrets)} secret variables.")
