"""
EverFit.ai API (formerly Turbo): the bridge between the dashboard and the monitoring agent.

Every user signs in (email + password, see scripts/manage_users.py) and works in a private
workspace with its own database connection, reference model, jobs, results and approvals.
Shared state (accounts, workspaces, jobs, model versions, audit log) lives in the
`everfit_app` schema of the application's Supabase Postgres database, so any backend
replica can answer any request.

Endpoints (all under /api through nginx):
    GET    /health                      liveness (no sign-in)
    GET    /ready                       non-secret configuration summary (no sign-in)
    POST   /auth/login   {email, password}  -> sets the session cookie
    POST   /auth/logout
    GET    /auth/me                     user + workspace status
    GET    /connection                  the workspace's database connection (never the key)
    POST   /connection   {url, key, table}  validate, then save (keeps the old one on failure)
    DELETE /connection
    POST   /models/demo                 copy the pre-approved demo reference model
    POST   /models/upload (file)        trusted presenters only
    GET    /models                      the workspace's model versions
    POST   /evaluations                 -> {job_id}
    POST   /experiments  {incident_id?} -> {job_id}
    GET    /jobs/{job_id}               -> {status: running|done|error, result?, error?}
    POST   /decisions    {decision, incident_id, experiment_id}

Where the agent runs (AGENT_RUNNER):
    cloudrun   one Cloud Run Job execution per run (the cluster). The execution receives only
               EVERFIT_JOB_ID, loads its workspace context from the application database and
               records progress and the result there, so backend pods hold no job state.
    local      (default) `python -m agentic_monitoring.main` as a subprocess, or the agent
               service when AGENT_URL is set (Docker Compose / development).
    simulated  load testing only: a canned result after a delay, no LLM or training calls.
               Refused unless EVERFIT_ALLOW_SIMULATED_RUNNER=1.
"""
from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import tempfile
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from everfit import auth
from everfit.connections import ConnectionValidationError, probe_connection
from everfit.model_store import ModelStore, ModelStoreError, model_extension, sha256_hex
from everfit.security import ConfigurationError, encrypt_secret, is_privileged_key
from everfit.store import JobAdmissionError, get_store

logger = logging.getLogger("uvicorn.error")


# ---------------------------------------------------------------------------
# Settings (from environment variables; never write keys in this file)
# ---------------------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parent                 # where agentic_monitoring/ lives
ARTIFACTS_DIR = APP_DIR / os.getenv("ARTIFACTS_DIR", "artifacts")
REFERENCE_MODEL_URI = os.getenv(
    "REFERENCE_MODEL_URI",
    "gs://training_request_bucket/reference_model/model.pkl"
)
# The pre-approved demonstration model (copied, never modified).
DEMO_MODEL_URI = os.getenv("EVERFIT_DEMO_MODEL_URI", REFERENCE_MODEL_URI)


def _default_model_store() -> str:
    if REFERENCE_MODEL_URI.startswith("gs://") and "/" in REFERENCE_MODEL_URI[5:]:
        return f"gs://{REFERENCE_MODEL_URI[5:].split('/', 1)[0]}/everfit/workspaces"
    return str(APP_DIR / "artifacts" / "model_store")


MODEL_STORE_URI = os.getenv("EVERFIT_MODEL_STORE_URI", "").strip() or _default_model_store()

TRAINING_SERVICE_ACCOUNT = os.getenv(
    "TRAINING_SERVICE_ACCOUNT", "training-runner@ac215-507918.iam.gserviceaccount.com"
)
AGENT_COMMAND = [sys.executable, "-m", "agentic_monitoring.main"]
AGENT_TIMEOUT_S = int(os.getenv("AGENT_TIMEOUT_SECONDS", "900"))   # 15 minutes
# Optional: URL of the deployed agent service (agentic_monitoring/app.py, endpoint POST /run).
AGENT_URL = os.getenv("AGENT_URL", "").strip().rstrip("/")
MAX_UPLOAD_MB = int(os.getenv("EVERFIT_MAX_UPLOAD_MB", "150"))
ALLOWED_EXTENSIONS = (".joblib", ".pkl")
MAX_CONCURRENT_AGENT_RUNS = int(os.getenv("MAX_CONCURRENT_AGENT_RUNS", "3"))
HEARTBEAT_SECONDS = int(os.getenv("EVERFIT_HEARTBEAT_SECONDS", "30"))
JOB_STALE_SECONDS = int(os.getenv("EVERFIT_JOB_STALE_SECONDS", "300"))
# Private local development only: let every signed-in user upload pickle/joblib files.
LOCAL_DEV_UPLOADS = os.getenv("EVERFIT_LOCAL_DEV_UPLOADS", "0") == "1"
AGENT_RUNNER = os.getenv("AGENT_RUNNER", "local").strip().lower() or "local"
# projects/<project>/locations/<region>/jobs/<job> of the Cloud Run agent job
AGENT_CLOUD_RUN_JOB = os.getenv("EVERFIT_AGENT_JOB", "").strip()
ALLOW_SIMULATED_RUNNER = os.getenv("EVERFIT_ALLOW_SIMULATED_RUNNER", "0") == "1"
SIMULATED_SECONDS = float(os.getenv("EVERFIT_SIMULATED_SECONDS", "5"))
# Inherited variables the agent must NOT use: it loads the workspace's own values.
_AGENT_ENV_BLOCKLIST = ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_SERVICE_ROLE_KEY",
                        "REFERENCE_MODEL_URI", "TURBO_SOURCE_INCIDENT_ID")

app = FastAPI(title="EverFit.ai API", version="2.0.0")
_cors = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
if _cors:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-EverFit-Request", "Authorization"],
    )


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """Like FastAPI's default 422, but never echoes submitted values (they may be keys)."""
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Invalid request.", "errors": errors})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def store():
    return get_store()


def _model_store() -> ModelStore:
    return ModelStore(MODEL_STORE_URI, gcs_client_factory=_reference_model_client)


def _ws_dir(workspace_id: str) -> Path:
    return ARTIFACTS_DIR / "workspaces" / workspace_id


# ---------------------------------------------------------------------------
# Shared GCS bucket for run artifacts (decisions, human decisions)
# ---------------------------------------------------------------------------
GS_BUCKET = os.getenv("GS_BUCKET", "").strip()
GCS_PREFIX = os.getenv("GCS_PREFIX", "agentic_model_monitor/artifacts").strip("/")
_gcs_client = None
_gcs_lock = threading.Lock()


def _bucket():
    """Use the artifacts service account for GCS application artifacts."""
    global _gcs_client
    if not GS_BUCKET:
        return None
    if _gcs_client is None:
        import google.auth
        from google.auth import impersonated_credentials
        from google.cloud import storage

        scopes = ["https://www.googleapis.com/auth/cloud-platform"]
        source, _ = google.auth.default(scopes=scopes)
        target = os.getenv("ARTIFACTS_SERVICE_ACCOUNT", "").strip()

        if target and os.getenv("TURBO_USE_ADC_DIRECT", "0") != "1":
            credentials = impersonated_credentials.Credentials(
                source_credentials=source,
                target_principal=target,
                target_scopes=scopes,
            )
        else:
            credentials = source

        _gcs_client = storage.Client(
            project=os.getenv("ARTIFACTS_PROJECT")
                or os.getenv("GOOGLE_CLOUD_PROJECT")
                or None,
            credentials=credentials,
        )
    return _gcs_client.bucket(GS_BUCKET)


def _blob_name(local: Path) -> str:
    return f"{GCS_PREFIX}/{local.relative_to(ARTIFACTS_DIR).as_posix()}"


def gcs_upload(paths: list[Path]) -> None:
    """Upload these local files (or every file inside these folders) to the bucket."""
    bucket = _bucket()
    if bucket is None:
        return
    with _gcs_lock:
        for p in paths:
            files = [f for f in p.rglob("*") if f.is_file()] if p.is_dir() else ([p] if p.exists() else [])
            for f in files:
                bucket.blob(_blob_name(f)).upload_from_filename(str(f))


def gcs_download(sub_prefix: str) -> None:
    """Copy bucket files under <GCS_PREFIX>/<sub_prefix> into the local artifacts/ folder."""
    bucket = _bucket()
    if bucket is None:
        return
    with _gcs_lock:
        for blob in bucket.client.list_blobs(GS_BUCKET, prefix=f"{GCS_PREFIX}/{sub_prefix}"):
            if blob.name.endswith("/"):
                continue
            rel = blob.name[len(GCS_PREFIX) + 1:]
            if ".." in Path(rel).parts:      # never write outside artifacts/
                continue
            target = ARTIFACTS_DIR / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            blob.download_to_filename(str(target))


# ---------------------------------------------------------------------------
# Running the agent
# ---------------------------------------------------------------------------
def _decision_files(workspace_id: str) -> dict[Path, float]:
    return {p: p.stat().st_mtime for p in _ws_dir(workspace_id).glob("*/agent_decision.json")}


def _json_objects_from_end(text: str):
    """Yield the JSON objects found in `text`, last one first."""
    end = text.rfind("}")
    while end != -1:
        start = text.rfind("{", 0, end)
        found = None
        while start != -1:
            try:
                found = (json.loads(text[start:end + 1]), start)
                break
            except ValueError:
                start = text.rfind("{", 0, start)
        if found:
            yield found[0]
            end = text.rfind("}", 0, found[1])      # continue before this object
        else:
            end = text.rfind("}", 0, end)


def _parse_last_json(text: str) -> dict | None:
    """The last JSON object in the text, or None."""
    return next(_json_objects_from_end(text), None)


def _decision_from_text(text: str) -> dict | None:
    """The agent prints its decision at the end of its output. Take the last JSON object that
    looks like a decision (has an incident_id or a recommendation), ignoring other JSON in the logs."""
    for obj in _json_objects_from_end(text):
        if "incident_id" in obj or "recommendation" in obj:
            return obj
    return None


def _agent_env(job: dict) -> dict:
    """Environment for one agent run. The API's own environment is never modified: this is a
    copy for the child process. Global Supabase credentials are removed so the agent can only
    use the workspace connection it loads with EVERFIT_JOB_ID."""
    env = {k: v for k, v in os.environ.items() if k not in _AGENT_ENV_BLOCKLIST}
    if GS_BUCKET:
        env.setdefault("GCS_BUCKET_NAME", GS_BUCKET)
    env["EVERFIT_JOB_ID"] = job["id"]
    env["TURBO_RUN_MODE"] = job["kind"]
    if job.get("source_incident_id"):
        env["TURBO_SOURCE_INCIDENT_ID"] = job["source_incident_id"]
    return env


def _save_decision(workspace_id: str, result: dict) -> None:
    """Keep workspaces/<ws>/<incident_id>/agent_decision.json (POST /decisions reads it)
    and sync it to the bucket."""
    incident_id = _safe_id(str(result.get("incident_id") or ""))
    if not incident_id:
        return
    path = _ws_dir(workspace_id) / incident_id / "agent_decision.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    gcs_upload([path.parent])


def _run_agent_subprocess(job: dict) -> dict:
    """Run `python -m agentic_monitoring.main` next to this file and collect its decision."""
    workspace_id = job["workspace_id"]
    before = _decision_files(workspace_id)
    started = time.time()
    proc = subprocess.run(AGENT_COMMAND, cwd=APP_DIR, env=_agent_env(job),
                          capture_output=True, text=True, timeout=AGENT_TIMEOUT_S)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise RuntimeError("The agent stopped with an error: " + " | ".join(tail))

    # 1) a decision file written locally (in this workspace) during this run
    written = [p for p, m in _decision_files(workspace_id).items()
               if m >= started - 1 and before.get(p) != m]
    if written:
        newest = max(written, key=lambda p: p.stat().st_mtime)
        return json.loads(newest.read_text(encoding="utf-8"))
    # 2) the decision the agent prints at the end of its output
    result = _decision_from_text(proc.stdout)
    if result is None:
        raise RuntimeError("The agent finished but no agent_decision.json was found.")
    return result


def _agent_service_headers() -> dict:
    """Headers for the agent service. A private Cloud Run service needs an identity token:
    set AGENT_ID_TOKEN (e.g. from `gcloud auth print-identity-token`) or AGENT_AUTH=google."""
    headers = {"Accept": "application/json"}
    token = os.getenv("AGENT_ID_TOKEN", "").strip()
    if not token and os.getenv("AGENT_AUTH", "").lower() == "google":
        import google.auth.transport.requests
        import google.oauth2.id_token
        token = google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), AGENT_URL)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _run_agent_service(job: dict) -> dict:
    """Ask the deployed agent service (agentic_monitoring/app.py) to do the run: POST {AGENT_URL}/run."""
    payload = {"job_id": job["id"]}
    headers = _agent_service_headers()
    headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{AGENT_URL}/run", data=json.dumps(payload).encode(), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=AGENT_TIMEOUT_S) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace").strip()[:300]
        raise RuntimeError(f"The agent service answered HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise subprocess.TimeoutExpired(cmd="agent service", timeout=AGENT_TIMEOUT_S) from e
        raise RuntimeError(f"Can't reach the agent service at {AGENT_URL}: {e.reason}") from e
    except TimeoutError as e:
        raise subprocess.TimeoutExpired(cmd="agent service", timeout=AGENT_TIMEOUT_S) from e
    except ValueError as e:
        raise RuntimeError("The agent service did not return JSON.") from e
    if not isinstance(result, dict):
        raise RuntimeError("The agent service returned something other than a decision.")
    return result


def _simulated_agent(job: dict) -> dict:
    """Load-testing stand-in: no LLM, no training, no data access. Never used in the cluster."""
    if not ALLOW_SIMULATED_RUNNER:
        raise RuntimeError("The simulated runner is disabled.")
    time.sleep(SIMULATED_SECONDS)
    incident = f"sim{job['id']}"
    return {"incident_id": incident, "model_version": job.get("model_version_id") or "",
            "executive_summary": "Simulated run for load testing: no model was evaluated.",
            "findings": [], "experiments": [], "plots": [], "evidence_refs": [],
            "recommendation": {"action": "CONTINUE_MONITORING", "summary": "Simulated run.",
                               "rationale": "Load test only.", "risks": [],
                               "requires_approval": False}}


def run_agent(job: dict) -> dict:
    """Run the monitoring agent once for this job (in this process) and return its decision.

    Where the agent runs:
      - AGENT_RUNNER=simulated -> canned result (load tests only)
      - AGENT_URL set   -> the deployed agent service (POST /run in agentic_monitoring/app.py)
      - AGENT_URL empty -> `python -m agentic_monitoring.main` as a subprocess next to this file
    Cloud Run runs never pass through here: the execution records its own result.
    """
    if AGENT_RUNNER == "simulated":
        result = _simulated_agent(job)
    else:
        result = _run_agent_service(job) if AGENT_URL else _run_agent_subprocess(job)
    _save_decision(job["workspace_id"], result)
    return result


def _run_job(job_id: str) -> None:
    """Background thread: run the agent, keep the heartbeat fresh, record the outcome."""
    db = store()
    job = db.get_job_unscoped(job_id)
    if job is None:
        return
    db.mark_job_running(job_id)
    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                db.heartbeat(job_id)
            except Exception:  # noqa: BLE001 - a missed heartbeat must not kill the run
                logger.warning("Heartbeat failed for job %s", job_id)

    threading.Thread(target=beat, daemon=True).start()
    try:
        db.finish_job(job_id, status="done", result=run_agent(job))
    except subprocess.TimeoutExpired:
        db.finish_job(job_id, status="error", error=f"The agent took more than {AGENT_TIMEOUT_S} s.")
    except Exception as e:  # noqa: BLE001
        logger.exception("Agent job %s failed", job_id)
        db.finish_job(job_id, status="error", error=str(e)[:2000])
    finally:
        stop.set()


def _cloud_run_client():
    from google.cloud import run_v2

    return run_v2.JobsClient()


def _launch_cloud_run(job: dict) -> str | None:
    """Start one execution of the agent job with EVERFIT_JOB_ID as its only override.
    Returns the execution name when the API reports it."""
    if not AGENT_CLOUD_RUN_JOB:
        raise RuntimeError("EVERFIT_AGENT_JOB is not configured.")
    from google.cloud import run_v2

    overrides = run_v2.RunJobRequest.Overrides(container_overrides=[
        run_v2.RunJobRequest.Overrides.ContainerOverride(
            env=[run_v2.EnvVar(name="EVERFIT_JOB_ID", value=job["id"])])])
    operation = _cloud_run_client().run_job(
        request=run_v2.RunJobRequest(name=AGENT_CLOUD_RUN_JOB, overrides=overrides))
    try:
        return getattr(operation.metadata, "name", None) or None
    except Exception:  # noqa: BLE001 - the name is informational only
        return None


def _start_job(user: dict, kind: str, source_incident_id: str | None = None) -> dict:
    workspace = _require_ready_workspace(user)
    try:
        job = store().create_job(
            workspace["id"], kind,
            max_global_active=MAX_CONCURRENT_AGENT_RUNS,
            stale_after_seconds=JOB_STALE_SECONDS,
            source_incident_id=source_incident_id,
            model_version_id=workspace["production_model_id"],
        )
    except JobAdmissionError as e:
        raise HTTPException(409, str(e)) from None
    db = store()
    if AGENT_RUNNER == "cloudrun":
        try:
            execution = _launch_cloud_run(job)
        except Exception:  # noqa: BLE001
            logger.exception("Could not start the Cloud Run agent job for %s", job["id"])
            db.finish_job(job["id"], status="error", error="The agent could not be started. Try again.")
            raise HTTPException(503, "The agent could not be started right now. Try again.") from None
        db.set_job_runner(job["id"], "cloudrun", execution)
    else:
        db.set_job_runner(job["id"], "simulated" if AGENT_RUNNER == "simulated" else "local")
        threading.Thread(target=_run_job, args=(job["id"],), daemon=True).start()
    db.add_event(workspace["id"], f"{kind}_started", {"job_id": job["id"], "runner": AGENT_RUNNER})
    return {"job_id": job["id"]}


# ---------------------------------------------------------------------------
# Workspace helpers
# ---------------------------------------------------------------------------
def _safe_id(value: str | None) -> str | None:
    if value and len(value) <= 64 and all(c.isalnum() or c in "-_" for c in value):
        return value
    return None


def _workspace(user: dict) -> dict:
    workspace = store().get_workspace(user["id"])
    if workspace is None:
        raise HTTPException(403, "No workspace for this account.")
    return workspace


def _require_connection(workspace: dict) -> None:
    if not workspace.get("db_key_ciphertext"):
        raise HTTPException(409, "Connect your database first.")


def _require_ready_workspace(user: dict) -> dict:
    workspace = _workspace(user)
    _require_connection(workspace)
    if not workspace.get("production_model_id"):
        raise HTTPException(409, "Choose or upload a reference model first.")
    return workspace


def _require_idle(workspace: dict, action: str) -> None:
    if store().active_job(workspace["id"]):
        raise HTTPException(409, f"Cannot {action} while an evaluation or experiment is running.")


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else value


def _connection_view(workspace: dict) -> dict | None:
    if not workspace.get("db_key_ciphertext"):
        return None
    return {
        "host": (workspace.get("db_url") or "").removeprefix("https://"),
        "table": workspace.get("db_table"),
        "key_fingerprint": workspace.get("db_key_fingerprint"),
        "key_kind": workspace.get("db_key_kind"),
        "privileged_key": is_privileged_key(workspace.get("db_key_kind") or ""),
        "rows_checked": workspace.get("db_rows_checked"),
        "connected_at": _iso(workspace.get("db_connected_at")),
    }


def _model_view(model: dict | None, production_id: str | None = None) -> dict | None:
    if model is None:
        return None
    return {
        "model_version": model["id"],
        "role": model["role"],
        "source": model["source"],
        "filename": model.get("filename"),
        "created_at": _iso(model.get("created_at")),
        "is_production": model["id"] == production_id,
    }


def _workspace_view(workspace: dict) -> dict:
    db = store()
    active = db.active_job(workspace["id"])
    production = db.get_model_version(workspace["id"], workspace.get("production_model_id"))
    return {
        "connection": _connection_view(workspace),
        "production_model": _model_view(production, workspace.get("production_model_id")),
        "active_job": {"job_id": active["id"], "kind": active["kind"]} if active else None,
    }


# ---------------------------------------------------------------------------
# Reference-model storage client (models live in the training bucket by default)
# ---------------------------------------------------------------------------
def _reference_model_client():
    import google.auth
    from google.auth import impersonated_credentials
    from google.cloud import storage

    source_credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "ac215-507918")
    if (os.getenv("TURBO_USE_ADC_DIRECT", "0") == "1" or os.getenv("K_SERVICE")
            or os.getenv("CLOUD_RUN_JOB")):
        return storage.Client(project=project, credentials=source_credentials)

    credentials = impersonated_credentials.Credentials(
        source_credentials=source_credentials,
        target_principal=TRAINING_SERVICE_ACCOUNT,
        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
        lifetime=3600,
    )
    return storage.Client(project=project, credentials=credentials)


# ---------------------------------------------------------------------------
# Public endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok", "storage": f"gs://{GS_BUCKET}/{GCS_PREFIX}" if GS_BUCKET else "local"}


@app.get("/ready")
def ready():
    """Non-secret setup summary. Does not authenticate or call paid/cloud APIs."""
    settings = auth.auth_settings()
    flags = {
        "app_database": bool(os.getenv("EVERFIT_DATABASE_URL")),
        "session_secret": len(settings.session_secret) >= 32,
        "encryption_key": bool(os.getenv("EVERFIT_ENCRYPTION_KEY")),
        # In the cluster the agent's keys live only in the Cloud Run job (Secret Manager).
        "openai": AGENT_RUNNER in ("cloudrun", "simulated") or bool(os.getenv("OPENAI_API_KEY")),
        "wandb": AGENT_RUNNER in ("cloudrun", "simulated") or bool(os.getenv("WANDB_API_KEY")),
        "agent_runner": AGENT_RUNNER != "cloudrun" or bool(AGENT_CLOUD_RUN_JOB),
        "model_store": bool(MODEL_STORE_URI),
        "demo_model": bool(DEMO_MODEL_URI),
    }
    return {"configured": all(flags.values()), "checks": flags,
            "note": "Credentials and cloud permissions are not verified by this endpoint."}


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


def _user_view(user: dict) -> dict:
    return {"email": user["email"], "trusted_presenter": bool(user["trusted_presenter"]),
            "can_upload_models": bool(user["trusted_presenter"]) or LOCAL_DEV_UPLOADS}


@app.post("/auth/login")
def login(body: LoginRequest, request: Request, response: Response):
    user, token = auth.authenticate(body.email, body.password, request)
    settings = auth.auth_settings()
    response.set_cookie(auth.COOKIE_NAME, token, max_age=settings.session_seconds, httponly=True,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    store().add_event(user["id"], "login", {})
    return {"user": _user_view(user), "workspace": _workspace_view(_workspace(user))}


@app.post("/auth/logout")
def logout(response: Response):
    settings = auth.auth_settings()
    response.delete_cookie(auth.COOKIE_NAME, path="/", secure=settings.cookie_secure,
                           httponly=True, samesite="strict")
    return {"signed_out": True}


@app.get("/auth/me")
def me(user: dict = Depends(auth.current_user)):
    return {"user": _user_view(user), "workspace": _workspace_view(_workspace(user))}


# ---------------------------------------------------------------------------
# Database connection
# ---------------------------------------------------------------------------
class ConnectionRequest(BaseModel):
    url: str = Field(max_length=200)
    key: str = Field(max_length=4096)
    table: str | None = Field(default=None, max_length=63)


@app.get("/connection")
def get_connection(user: dict = Depends(auth.current_user)):
    return {"connection": _connection_view(_workspace(user))}


@app.post("/connection")
def connect_database(body: ConnectionRequest, user: dict = Depends(auth.current_user)):
    """Validate first; only a fully valid connection replaces the previous one."""
    workspace = _workspace(user)
    _require_idle(workspace, "change the database connection")
    try:
        report = probe_connection(body.url, body.key, body.table)
    except ConnectionValidationError as e:
        raise HTTPException(400, str(e)) from None
    try:
        ciphertext = encrypt_secret(body.key.strip(), os.getenv("EVERFIT_ENCRYPTION_KEY", ""))
    except ConfigurationError:
        logger.error("EVERFIT_ENCRYPTION_KEY is missing or invalid; cannot store connections")
        raise HTTPException(503, "The server cannot store connections right now.") from None
    db = store()
    db.set_connection(workspace["id"], url=report.url, table=report.table,
                      key_ciphertext=ciphertext, key_fingerprint=report.key_fingerprint,
                      key_kind=report.key_kind, rows_checked=report.rows_checked)
    db.add_event(workspace["id"], "db_connected", {
        "host": report.host, "table": report.table, "key_fingerprint": report.key_fingerprint,
        "key_kind": report.key_kind, "rows_checked": report.rows_checked})
    return {"connection": _connection_view(db.get_workspace(workspace["id"])),
            "warnings": report.warnings}


@app.delete("/connection")
def disconnect_database(user: dict = Depends(auth.current_user)):
    workspace = _workspace(user)
    _require_idle(workspace, "disconnect the database")
    store().clear_connection(workspace["id"])
    store().add_event(workspace["id"], "db_disconnected", {})
    return {"connection": None}


# ---------------------------------------------------------------------------
# Reference models
# ---------------------------------------------------------------------------
def _register_model(workspace: dict, *, uri: str, source: str, filename: str | None,
                    sha: str | None, model_id: str) -> dict:
    db = store()
    model = db.add_model_version(workspace["id"], model_id=model_id, role="original_production",
                                 source=source, uri=uri, filename=filename, sha256=sha,
                                 parent_id=workspace.get("production_model_id"))
    db.set_production_model(workspace["id"], model["id"])
    db.add_event(workspace["id"], "reference_model_set",
                 {"model_version": model["id"], "source": source, "filename": filename})
    return {"model_version": model["id"], "model_uri": uri, "source": source, "filename": filename}


@app.post("/models/demo")
def use_demo_model(user: dict = Depends(auth.current_user)):
    """Copy the pre-approved demo reference model into the workspace (never deserialized here)."""
    workspace = _workspace(user)
    _require_connection(workspace)
    _require_idle(workspace, "change the reference model")
    model_id = str(uuid.uuid4())
    try:
        uri = _model_store().copy_from(workspace["id"], model_id, DEMO_MODEL_URI)
    except Exception:  # noqa: BLE001
        logger.exception("Demo model copy failed")
        raise HTTPException(500, "The demo model could not be prepared.") from None
    return _register_model(workspace, uri=uri, source="demo",
                           filename=Path(DEMO_MODEL_URI).name, sha=None, model_id=model_id)



def _preflight_upload_model(workspace: dict, data: bytes, extension: str) -> None:
    """Verify trusted uploaded models can predict on the connected table before promotion.

    Serialized sklearn models are executable Python objects. They are deserialized ONLY
    in a short-lived subprocess, never in the API process. This is not a security
    sandbox; uploading remains restricted to trusted presenters.
    """
    with tempfile.TemporaryDirectory(prefix="everfit-model-preflight-") as directory:
        model_path = Path(directory) / f"uploaded{extension}"
        model_path.write_bytes(data)
        # Pass only the configuration required to read the workspace monitoring table.
        # No Supabase/API credentials are passed on the command line or printed.
        allowed = {
            "PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "PYTHONUNBUFFERED",
            "EVERFIT_DATABASE_URL", "EVERFIT_ENCRYPTION_KEY", "EVERFIT_DB_POOL_SIZE",
            "EVERFIT_DB_MAX_OVERFLOW", "EVERFIT_SQLITE_CREATE",
        }
        env = {name: value for name, value in os.environ.items() if name in allowed}
        try:
            completed = subprocess.run(
                [sys.executable, "-m", "everfit.model_preflight", str(model_path), workspace["id"]],
                cwd=APP_DIR, env=env, capture_output=True, text=True,
                timeout=int(os.getenv("EVERFIT_UPLOAD_PREFLIGHT_TIMEOUT", "90")),
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(503, "Model compatibility check timed out. The production model was not changed.") from None
        # Never include child stderr, stack traces, supplied data or credentials in API errors.
        last_line = completed.stdout.strip().splitlines()[-1:] or [""]
        status = last_line[0]
        if completed.returncode == 0 and status == "EVERFIT_PREFLIGHT_OK":
            return
        if completed.returncode == 3 and status.startswith("EVERFIT_PREFLIGHT_INCOMPATIBLE:"):
            cause = status.split(":", 1)[1]
            explanations = {
                "unknown_categories": "the model's categorical encoder rejects values in the monitoring data",
                "missing_features": "required training features are missing from the monitoring data",
                "invalid_predictions": "the model returned invalid or non-finite predictions",
                "incompatible_model": "the model cannot predict on this monitoring dataset",
            }
            message = explanations.get(cause, "the model cannot predict on this monitoring dataset")
            raise HTTPException(
                422, f"Upload rejected: {message}. Retrain or export a compatible fitted "
                     "pipeline. The current production model was not changed."
            )
        if completed.returncode == 2 and status == "EVERFIT_PREFLIGHT_DATA_UNAVAILABLE":
            raise HTTPException(503, "Could not validate the uploaded model against the connected data. "
                                     "The production model was not changed.")
        raise HTTPException(422, "Upload rejected: model file could not be validated as a compatible "
                                 "fitted model. The current production model was not changed.")


@app.post("/models/upload")
async def upload_model(file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    """Trusted presenters only: store a .pkl/.joblib as a new workspace model version.
    The backend stores bytes only; it never unpickles uploaded files."""
    if not (user["trusted_presenter"] or LOCAL_DEV_UPLOADS):
        raise HTTPException(403, "Model uploads are limited to trusted presenters. Use the demo model.")
    workspace = _workspace(user)
    _require_connection(workspace)
    if not file.filename or not file.filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(400, "Upload a .joblib or .pkl model file.")
    data = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(400, "Model file is empty.")
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File larger than {MAX_UPLOAD_MB} MB.")
    _require_idle(workspace, "replace the reference model")
    extension = model_extension(file.filename)
    _preflight_upload_model(workspace, data, extension)
    model_id = str(uuid.uuid4())
    try:
        uri = _model_store().put_bytes(workspace["id"], model_id, extension, data)
    except Exception:  # noqa: BLE001
        logger.exception("Reference model upload failed")
        raise HTTPException(500, "Failed to store the reference model.") from None
    return _register_model(workspace, uri=uri, source="upload", filename=Path(file.filename).name,
                           sha=sha256_hex(data), model_id=model_id)


@app.get("/models")
def list_models(user: dict = Depends(auth.current_user)):
    workspace = _workspace(user)
    production = workspace.get("production_model_id")
    return {"models": [_model_view(m, production) for m in store().list_model_versions(workspace["id"])]}


# ---------------------------------------------------------------------------
# Evaluations, experiments, jobs
# ---------------------------------------------------------------------------
# EVERFIT_ENCRYPTION_GUARD_V1
def _verify_workspace_credentials(user: dict) -> None:
    """Fail before launching cloud work if credentials need reconnecting."""
    from everfit.security import decrypt_secret

    workspace = _workspace(user)
    ciphertext = workspace.get("db_key_ciphertext")

    if not ciphertext:
        raise HTTPException(
            409, "Connect your database before starting this operation."
        )

    encryption_key = os.environ.get("EVERFIT_ENCRYPTION_KEY", "")
    if not encryption_key:
        raise HTTPException(
            503, "Database connection service is unavailable."
        )

    try:
        key = decrypt_secret(ciphertext, encryption_key)
    except Exception:
        raise HTTPException(
            409,
            "Your saved database connection needs to be refreshed. "
            "Open workspace settings, re-enter your Supabase "
            "credential, save the connection, and try again.",
        ) from None

    try:
        probe_connection(
            workspace["db_url"],
            key,
            workspace["db_table"],
        )
    except ConnectionValidationError as exc:
        if exc.field == "key":
            raise HTTPException(
                409,
                "Supabase rejected your saved credentials. "
                "Reconnect your database before continuing.",
            ) from None
        raise HTTPException(
            400,
            str(exc),
        ) from None


@app.post("/evaluations")
def start_evaluation(user: dict = Depends(auth.current_user)):
    """Runs the agent on the workspace's data and reference model."""
    _verify_workspace_credentials(user)
    return _start_job(user, "evaluation")


class ExperimentRequest(BaseModel):
    incident_id: str | None = None


@app.post("/experiments")
def start_experiment(request: ExperimentRequest | None = None, user: dict = Depends(auth.current_user)):
    """User explicitly requests an experiment; pass that intent to the agent."""
    incident = request.incident_id if request else None
    if incident and not _safe_id(incident):
        raise HTTPException(400, "Invalid incident_id")
    if incident and not store().job_has_incident(user["id"], incident):
        raise HTTPException(404, "Unknown incident.")
    _verify_workspace_credentials(user)
    return _start_job(user, "experiment", source_incident_id=incident)


def _is_stale(job: dict) -> bool:
    last = job.get("heartbeat_at") or job.get("started_at") or job.get("created_at")
    return (job["status"] in ("queued", "running") and isinstance(last, datetime)
            and (datetime.now(timezone.utc) - last).total_seconds() > JOB_STALE_SECONDS)


@app.get("/jobs/{job_id}")
def job_status(job_id: str, user: dict = Depends(auth.current_user)):
    db = store()
    job = db.get_job(user["id"], job_id) if _safe_id(job_id) else None
    if job is None:
        raise HTTPException(404, "Unknown job.")
    if _is_stale(job):                  # the worker died: report it instead of "running" forever
        db.expire_stale_jobs(JOB_STALE_SECONDS)
        job = db.get_job(user["id"], job_id)
    status = "running" if job["status"] in ("queued", "running") else job["status"]
    body = {"job_id": job["id"], "kind": job["kind"], "status": status,
            "started_at": _iso(job.get("started_at") or job.get("created_at")),
            "finished_at": _iso(job.get("finished_at"))}
    if status == "done":
        body["result"] = job.get("result")
    if status == "error":
        body["error"] = job.get("error") or "The agent run failed."
    return body


# ---------------------------------------------------------------------------
# Human decision (approve / reject)
# ---------------------------------------------------------------------------
class DecisionRequest(BaseModel):
    decision: str                    # "approve" | "reject"
    incident_id: str | None = None   # used to find the candidate model
    experiment_id: str | None = None


def _decision_record(workspace_id: str, incident_id: str) -> dict | None:
    """The agent decision for this workspace's incident: local copy, bucket, or the job
    result in the application database (works on every replica and for Cloud Run runs)."""
    path = _ws_dir(workspace_id) / incident_id / "agent_decision.json"
    if not path.is_file():
        gcs_download(f"workspaces/{workspace_id}/{incident_id}/")   # e.g. after a restart
    if not path.is_file():
        return store().find_incident_result(workspace_id, incident_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def _validate_recovery_evidence(experiment: dict, experiment_id: str) -> dict:
    """Server-side gate for the distinct, persistence-based recovery policy."""
    import re
    evidence = experiment.get("recovery_evidence")
    if not isinstance(evidence, dict):
        raise HTTPException(409, "Recovery evidence is missing.")
    def nonnegative(value):
        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) and value >= 0)
    rows = evidence.get("evaluation_rows")
    total = evidence.get("inference_rows")
    candidate = evidence.get("candidate_rmse")
    persistence = evidence.get("persistence_rmse")
    reference = evidence.get("reference_model_uri")
    artifact = evidence.get("artifact_uri")
    bucket = os.getenv("EVERFIT_RECOVERY_TRAINING_BUCKET", "").strip()
    expected = f"gs://{bucket}/training-runs/{experiment_id}/model.joblib"
    if (not bucket or evidence.get("policy") != "unknown_category_persistence_v1"
            or evidence.get("experiment_id") != experiment_id
            or evidence.get("evaluation_split") != "chronological_holdout_20_percent"
            or type(rows) is not int or rows < 30
            or type(total) is not int or total < rows or rows != math.ceil(total * 0.2)
            or not nonnegative(candidate) or not nonnegative(persistence)
            or not candidate < persistence
            or not isinstance(reference, str) or not reference.startswith("gs://")
            or not evidence.get("workspace_id")
            or artifact != expected or experiment.get("artifact_ref") != expected
            or not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("artifact_sha256", "")))
            or experiment.get("metric_comparison")):
        raise HTTPException(409, "Recovery evidence does not meet the acceptance policy.")
    return evidence


def _verified_candidate(record: dict | None, experiment_id: str) -> dict:
    """Reject promotion without recorded, comparable evaluation evidence."""
    if record is None:
        raise HTTPException(409, "Experiment evidence is missing. Run and evaluate an experiment first.")
    if not record:
        raise HTTPException(409, "Experiment evidence cannot be read.")
    experiment = next(
        (e for e in record.get("experiments", [])
         if isinstance(e, dict) and e.get("experiment_id") == experiment_id),
        None,
    )
    if not experiment or not str(experiment.get("artifact_ref") or "").startswith("gs://"):
        raise HTTPException(409, "No trained candidate artifact is recorded for this experiment.")
    if experiment.get("recovery_evidence") is not None:
        _validate_recovery_evidence(experiment, experiment_id)
        return experiment
    valid_rmse_rows = [
        row for row in (experiment.get("metric_comparison") or [])
        if isinstance(row, dict)
        and row.get("metric") == "rmse"
        and isinstance(row.get("baseline"), (float, int))
        and isinstance(row.get("candidate"), (float, int))
        and not isinstance(row.get("baseline"), bool)
        and not isinstance(row.get("candidate"), bool)
        and math.isfinite(row["baseline"])
        and math.isfinite(row["candidate"])
        and row["baseline"] >= 0
        and row["candidate"] >= 0
    ]
    if not valid_rmse_rows:
        raise HTTPException(409, "Baseline–candidate RMSE comparison is incomplete. Promotion blocked.")
    if not any(row["candidate"] < row["baseline"] for row in valid_rmse_rows):
        raise HTTPException(409, "Candidate RMSE did not improve on the baseline. Keep the current model.")
    return experiment


def _promote_candidate(workspace: dict, incident_id: str, experiment_id: str,
                       experiment: dict) -> dict:
    """Create a new workspace model version from the candidate and point production at it.
    Earlier versions (including the original reference model) are kept for rollback."""
    models = _model_store()
    model_id = str(uuid.uuid4())
    local = _ws_dir(workspace["id"]) / incident_id / experiment_id / "training_result.joblib"
    if experiment.get("recovery_evidence") is not None:
        evidence = _validate_recovery_evidence(experiment, experiment_id)
        db = store()
        current = db.get_workspace(workspace["id"])
        active = current.get("production_model_id") if current else None
        versions = db.list_model_versions(workspace["id"])
        reference = next((m for m in versions if m.get("id") == active), None)
        if (evidence["workspace_id"] != str(workspace["id"]) or not active
                or active != workspace.get("production_model_id") or not reference
                or reference.get("uri") != evidence["reference_model_uri"]
                or f"/everfit/workspaces/{workspace['id']}/models/{active}/"
                    not in evidence["reference_model_uri"]):
            raise HTTPException(409, "Reference model changed or recovery workspace mismatch. Re-evaluate first.")
        # Never prefer a potentially unrelated cached local file for recovery.
        data = models.read_bytes(evidence["artifact_uri"])
        sha = sha256_hex(data)
        if sha != evidence["artifact_sha256"]:
            raise HTTPException(409, "Candidate artifact changed. Re-evaluate first.")
        uri = models.put_bytes(workspace["id"], model_id, ".joblib", data)
        current = db.get_workspace(workspace["id"])
        if not current or current.get("production_model_id") != active:
            raise HTTPException(409, "Reference changed during promotion. Re-evaluate first.")
    elif local.is_file():
        data = local.read_bytes()
        uri, sha = models.put_bytes(workspace["id"], model_id, ".joblib", data), sha256_hex(data)
    else:
        source = experiment["artifact_ref"]
        try:
            model_extension(source)
            uri, sha = models.copy_from(workspace["id"], model_id, source), None
        except ModelStoreError:
            data = models.read_bytes(source)
            uri, sha = models.put_bytes(workspace["id"], model_id, ".joblib", data), sha256_hex(data)
    db = store()
    model = db.promote_model_version(
        workspace["id"], expected_model_id=workspace.get("production_model_id"),
        model_id=model_id, uri=uri, sha256=sha,
        details={"incident_id": incident_id, "experiment_id": experiment_id,
                 "artifact_ref": experiment["artifact_ref"]})
    if model is None:
        raise HTTPException(409, "Production model changed during approval. Re-evaluate first.")
    return model


@app.post("/decisions")
def save_decision(req: DecisionRequest, user: dict = Depends(auth.current_user)):
    """Human approval. Only an explicit approval can replace the workspace's production model."""
    if req.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'.")
    workspace = _workspace(user)
    incident_id, experiment_id = _safe_id(req.incident_id), _safe_id(req.experiment_id)
    if req.incident_id and not incident_id:
        raise HTTPException(400, "Invalid incident_id")
    if req.decision == "approve" and (not incident_id or not experiment_id):
        raise HTTPException(400, "Approval requires incident_id and experiment_id.")

    record = _decision_record(workspace["id"], incident_id) if incident_id else None
    if incident_id and record is None and not store().job_has_incident(workspace["id"], incident_id):
        if req.decision == "approve":
            raise HTTPException(409, "Experiment evidence is missing. Run and evaluate an experiment first.")
        raise HTTPException(404, "Unknown incident.")

    promoted = False
    production_id = workspace.get("production_model_id")
    if req.decision == "approve":
        _require_idle(workspace, "change the production model")
        experiment = _verified_candidate(record, experiment_id)
        try:
            production_id = _promote_candidate(workspace, incident_id, experiment_id, experiment)["id"]
        except HTTPException:
            # Preserve explicit policy conflicts (stale reference, changed artifact).
            raise
        except Exception:  # noqa: BLE001
            logger.exception("Promotion failed")
            raise HTTPException(500, "The candidate model could not be promoted.") from None
        promoted = True

    entry = {"event": req.decision, "incident_id": incident_id, "experiment_id": experiment_id,
             "model_promoted": promoted, "production_model_version": production_id, "at": _now()}
    store().add_event(workspace["id"], f"decision_{req.decision}", entry)
    if incident_id:
        out_dir = _ws_dir(workspace["id"]) / incident_id
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "human_decision.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        gcs_upload([out_dir / "human_decision.json"])
    return {"production_model_version": production_id, "decision": req.decision,
            "model_promoted": promoted}
