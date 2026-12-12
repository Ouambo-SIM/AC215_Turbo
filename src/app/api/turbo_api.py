"""
Turbo API: the bridge between the Turbo dashboard (index.html) and the monitoring agent.

Each button runs the agent exactly as you would from the terminal:

    python -m agentic_monitoring.main

The agent saves its answer in artifacts/<incident_id>/agent_decision.json; the API reads
that file and sends it to the dashboard.

Put this file next to the `agentic_monitoring/` folder (src/agentic_model_monitor/) and run:

    export SUPABASE_URL=...  SUPABASE_KEY=...  OPENAI_API_KEY=...
    uvicorn turbo_api:app --host 0.0.0.0 --port 8080

Endpoints (the ones the dashboard calls):
    GET  /health
    POST /models/upload   (file)   -> {model_version, model_uri}
    POST /evaluations              -> {job_id}      runs the agent
    POST /experiments              -> {job_id}      runs the agent again
    GET  /jobs/{job_id}            -> {status: running|done|error, result?: agent_decision.json, error?}
    POST /decisions       {decision: approve|reject, incident_id?, experiment_id?}
                                   -> {production_model_version, decision}

The agent takes minutes, so /evaluations and /experiments answer at once with a job id;
the dashboard asks /jobs/{job_id} every few seconds until it is done.

Shared storage (the team's GCS bucket):
    GS_BUCKET=ac215-final-project        (same variable as the other containers)
    GCS_PREFIX=agentic_model_monitor/artifacts
The agent's main.py works with the local artifacts/ folder, so the API keeps it in sync:
  - before each agent run: download production_latest/ and registry.json from the bucket
  - after each run, upload or decision: upload the new files to the bucket
Credentials: on Cloud Run, the service account attached to the service; locally,
`gcloud auth application-default login` or GOOGLE_APPLICATION_CREDENTIALS pointing to a key in secrets/.
Without GS_BUCKET everything stays local (fine for a laptop demo).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import logging
import google.auth
from google.auth import impersonated_credentials
from google.cloud import storage

logger = logging.getLogger("uvicorn.error")


# ---------------------------------------------------------------------------
# Settings (from environment variables; never write keys in this file)
# ---------------------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parent                 # where agentic_monitoring/ lives
ARTIFACTS_DIR = APP_DIR / os.getenv("ARTIFACTS_DIR", "artifacts")
BASELINE_PATH = Path(os.getenv("BASELINE_MODEL_PATH",
                               str(ARTIFACTS_DIR / "production_latest" / "training_result.joblib")))
REFERENCE_MODEL_URI = os.getenv(
    "REFERENCE_MODEL_URI",
    "gs://training_request_bucket/reference_model/model.pkl"
)

TRAINING_SERVICE_ACCOUNT = os.getenv(
    "TRAINING_SERVICE_ACCOUNT", "training-runner@ac215-507918.iam.gserviceaccount.com"
)
AGENT_COMMAND = [sys.executable, "-m", "agentic_monitoring.main"]
AGENT_TIMEOUT_S = int(os.getenv("AGENT_TIMEOUT_SECONDS", "900"))   # 15 minutes
# Optional: URL of the deployed agent service (agentic_monitoring/app.py, endpoint POST /run).
# Empty = run the agent as a subprocess next to this file (the default).
AGENT_URL = os.getenv("AGENT_URL", "").strip().rstrip("/")
MAX_UPLOAD_MB = 150
ALLOWED_EXTENSIONS = (".joblib", ".pkl")
REGISTRY_PATH = ARTIFACTS_DIR / "registry.json"

app = FastAPI(title="Turbo API", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

JOBS: dict[str, dict] = {}       # in-memory job tracker
_jobs_lock = threading.Lock()
_agent_request_context = threading.local()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Shared GCS bucket (same bucket as the rest of the team)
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


def gcs_pull_shared_state() -> None:
    """The production model and the registry live in the bucket; bring the latest copy here."""
    gcs_download("production_latest/")
    gcs_download("registry.json")


# ---------------------------------------------------------------------------
# Running the agent
# ---------------------------------------------------------------------------
def _decision_files() -> dict[Path, float]:
    return {p: p.stat().st_mtime for p in ARTIFACTS_DIR.glob("*/agent_decision.json")}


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


def _agent_env() -> dict:
    """Environment for the agent. The agent's main.py reads SUPABASE_SERVICE_ROLE_KEY and
    GCS_BUCKET_NAME, while this API (and docker-compose) use SUPABASE_KEY and GS_BUCKET:
    accept both, and never override a value that is already set."""
    env = os.environ.copy()
    if env.get("SUPABASE_KEY"):
        env.setdefault("SUPABASE_SERVICE_ROLE_KEY", env["SUPABASE_KEY"])
    if GS_BUCKET:
        env.setdefault("GCS_BUCKET_NAME", GS_BUCKET)
    env["TURBO_RUN_MODE"] = getattr(_agent_request_context, "mode", "evaluation")
    incident = getattr(_agent_request_context, "source_incident_id", None)
    if incident:
        env["TURBO_SOURCE_INCIDENT_ID"] = incident
    return env


def _save_decision(result: dict) -> None:
    """Keep artifacts/<incident_id>/agent_decision.json locally (POST /decisions reads it to find
    the candidate model) and sync it to the bucket. The agent itself only writes to the bucket."""
    incident_id = _safe_id(str(result.get("incident_id") or ""))
    if not incident_id:
        return
    path = ARTIFACTS_DIR / incident_id / "agent_decision.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    gcs_upload([path.parent])


def _run_agent_subprocess() -> dict:
    """Run `python -m agentic_monitoring.main` next to this file and collect its decision."""
    before = _decision_files()
    started = time.time()
    proc = subprocess.run(AGENT_COMMAND, cwd=APP_DIR, env=_agent_env(),
                          capture_output=True, text=True, timeout=AGENT_TIMEOUT_S)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise RuntimeError("The agent stopped with an error: " + " | ".join(tail))

    # 1) a decision file written locally during this run
    written = [p for p, m in _decision_files().items() if m >= started - 1 and before.get(p) != m]
    if written:
        newest = max(written, key=lambda p: p.stat().st_mtime)
        gcs_upload([newest.parent])    # artifacts/<incident_id>/ (decision + any candidate model)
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


def _run_agent_service() -> dict:
    """Ask the deployed agent service (agentic_monitoring/app.py) to do the run: POST {AGENT_URL}/run."""
    payload = {
        "mode": getattr(_agent_request_context, "mode", "evaluation"),
        "source_incident_id": getattr(_agent_request_context, "source_incident_id", None),
    }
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


def run_agent() -> dict:
    """Run the monitoring agent once and return its decision (the AgentResponse the dashboard shows).

    Where the agent runs:
      - AGENT_URL set   -> the deployed agent service (POST /run in agentic_monitoring/app.py)
      - AGENT_URL empty -> `python -m agentic_monitoring.main` as a subprocess next to this file
    """
    gcs_pull_shared_state()            # the agent must see the team's current production model
    result = _run_agent_service() if AGENT_URL else _run_agent_subprocess()
    _save_decision(result)
    return result


def _start_job(kind: str, source_incident_id: str | None = None) -> dict:
    with _jobs_lock:
        if any(j["status"] == "running" for j in JOBS.values()):
            raise HTTPException(409, "The agent is already working. Wait for it to finish.")
        job_id = uuid.uuid4().hex[:12]
        JOBS[job_id] = {"job_id": job_id, "kind": kind, "status": "running", "started_at": _now()}

    def work():
        _agent_request_context.mode = kind
        _agent_request_context.source_incident_id = source_incident_id
        try:
            JOBS[job_id].update(status="done", result=run_agent(), finished_at=_now())
        except subprocess.TimeoutExpired:
            JOBS[job_id].update(status="error", error=f"The agent took more than {AGENT_TIMEOUT_S} s.",
                                finished_at=_now())
        except Exception as e:
                logger.exception("Agent job %s failed", job_id)

                JOBS[job_id].update(
                        status="error",
                        error=str(e),
                        finished_at=_now()
                    )

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


# ---------------------------------------------------------------------------
# Registry: which model is in production, and every decision taken
# ---------------------------------------------------------------------------
def _registry() -> dict:
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {"production_model_version": "production_latest", "history": []}


def _save_registry(reg: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    tmp.replace(REGISTRY_PATH)


def _backup_baseline() -> None:
    if BASELINE_PATH.exists():
        shutil.copy2(BASELINE_PATH, BASELINE_PATH.with_name(f"previous_{datetime.now():%Y%m%d%H%M%S}.joblib"))


def _safe_id(value: str | None) -> str | None:
    if value and all(c.isalnum() or c in "-_" for c in value):
        return value
    return None

def _reference_model_client():
    source_credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )

    if os.getenv("TURBO_USE_ADC_DIRECT", "0") == "1" or os.getenv("K_SERVICE"):
        return storage.Client(
            project=os.getenv("GOOGLE_CLOUD_PROJECT", "ac215-507918"),
            credentials=source_credentials,
        )

    credentials = impersonated_credentials.Credentials(
        source_credentials=source_credentials,
        target_principal=TRAINING_SERVICE_ACCOUNT,
        target_scopes=[
            "https://www.googleapis.com/auth/cloud-platform"
        ],
        lifetime=3600
    )

    return storage.Client(
        project=os.getenv("GOOGLE_CLOUD_PROJECT", "ac215-507918"),
        credentials=credentials
    )


def _upload_reference_model(data: bytes) -> str:
    if not REFERENCE_MODEL_URI.startswith("gs://") or "/" not in REFERENCE_MODEL_URI[5:]:
        raise ValueError("REFERENCE_MODEL_URI must be gs://bucket/path")
    bucket_name, blob_name = REFERENCE_MODEL_URI[5:].split("/", 1)

    client = _reference_model_client()
    blob = client.bucket(bucket_name).blob(blob_name)

    blob.upload_from_string(
        data,
        content_type="application/octet-stream"
    )

    return REFERENCE_MODEL_URI

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok", "storage": f"gs://{GS_BUCKET}/{GCS_PREFIX}" if GS_BUCKET else "local"}


@app.get("/ready")
def ready():
    """Non-secret setup summary. Does not authenticate or call paid/cloud APIs."""
    flags = {
        "supabase": bool(os.getenv("SUPABASE_URL") and (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY"))),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "wandb": bool(os.getenv("WANDB_API_KEY")),
        "reference_model_uri": REFERENCE_MODEL_URI.startswith("gs://"),
        "google_credentials_file": bool(os.getenv("GOOGLE_APPLICATION_CREDENTIALS") and Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]).is_file()),
    }
    return {"configured": all(flags.values()), "checks": flags, "note": "Credentials and cloud permissions are not verified by this endpoint."}


# @app.post("/models/upload")
# async def upload_model(file: UploadFile = File(...)):
#     """The user's model becomes the production baseline the agent compares against."""
#     if not file.filename or not file.filename.lower().endswith(ALLOWED_EXTENSIONS):
#         raise HTTPException(400, "Upload a .joblib or .pkl model file.")
#     data = await file.read()
#     if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
#         raise HTTPException(413, f"File larger than {MAX_UPLOAD_MB} MB.")
#     gcs_pull_shared_state()            # start from the team's latest registry
#     BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
#     _backup_baseline()
#     BASELINE_PATH.write_bytes(data)
#     reg = _registry()
#     reg["production_model_version"] = "production_latest"
#     reg["history"].append({"event": "upload", "file": file.filename, "at": _now()})
#     _save_registry(reg)
#     gcs_upload([BASELINE_PATH.parent, REGISTRY_PATH])
#     uri = f"gs://{GS_BUCKET}/{_blob_name(BASELINE_PATH)}" if GS_BUCKET else str(BASELINE_PATH)
#     return {"model_version": "production_latest", "model_uri": uri}


@app.post("/models/upload")
async def upload_model(file: UploadFile = File(...)):
    """Replace the active reference model in GCS."""

    if not file.filename or not file.filename.lower().endswith(
        ALLOWED_EXTENSIONS
    ):
        raise HTTPException(
            400,
            "Upload a .joblib or .pkl model file."
        )

    data = await file.read()

    if not data:
        raise HTTPException(400, "Model file is empty.")

    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(
            413,
            f"File larger than {MAX_UPLOAD_MB} MB."
        )

    with _jobs_lock:

        if any(j["status"] == "running" for j in JOBS.values()):
            raise HTTPException(
                409,
                "Cannot replace reference model during evaluation."
            )

        try:
            uri = _upload_reference_model(data)

        except Exception as e:
            logger.exception("Reference model upload failed")

            raise HTTPException(
                500,
                "Failed to upload reference model to GCS."
            ) from e

        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _backup_baseline()
        BASELINE_PATH.write_bytes(data)

        reg = _registry()

        reg["production_model_version"] = "production_latest"

        reg["history"].append({
            "event": "upload",
            "file": file.filename,
            "model_uri": uri,
            "at": _now()
        })

        _save_registry(reg)

    return {
        "model_version": "production_latest",
        "model_uri": uri
    }



@app.post("/evaluations")
def start_evaluation():
    """Button: upload finished -> evaluate. Runs the agent."""
    return _start_job("evaluation")


class ExperimentRequest(BaseModel):
    incident_id: str | None = None


@app.post("/experiments")
def start_experiment(request: ExperimentRequest | None = None):
    """User explicitly requests an experiment; pass that intent to the agent."""
    incident = request.incident_id if request else None
    if incident and not _safe_id(incident):
        raise HTTPException(400, "Invalid incident_id")
    return _start_job("experiment", source_incident_id=incident)


@app.get("/jobs/{job_id}")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown job.")
    return job


class DecisionRequest(BaseModel):
    decision: str                    # "approve" | "reject"
    incident_id: str | None = None   # optional: used to find the candidate model
    experiment_id: str | None = None


def _find_key(obj, key: str):
    """First value of `key` anywhere inside a nested dict/list."""
    if isinstance(obj, dict):
        if obj.get(key):
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key)
            if found:
                return found
    return None


def _fetch_trained_model(incident_id: str, experiment_id: str, dest: Path) -> None:
    """If the experiment was trained by the training job, its model is in GCS at
    `model_gcs_uri` (reported in the agent's decision). Download it to `dest`."""
    decision_file = ARTIFACTS_DIR / incident_id / "agent_decision.json"
    if not decision_file.exists():
        return
    decision = json.loads(decision_file.read_text(encoding="utf-8"))
    exp = next((e for e in decision.get("experiments", []) if e.get("experiment_id") == experiment_id), None)
    uri = (exp.get("artifact_ref")
                or _find_key(exp, "model_gcs_uri")
     ) if exp else None
    if not (isinstance(uri, str) and uri.startswith("gs://")):
        return
    from google.cloud import storage
    bucket_name, blob_name = uri[5:].split("/", 1)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _reference_model_client().bucket(bucket_name).blob(blob_name).download_to_filename(str(dest))


def _verified_candidate(incident_id: str, experiment_id: str) -> dict:
    """Reject promotion without recorded, comparable evaluation evidence."""
    path = ARTIFACTS_DIR / incident_id / "agent_decision.json"
    if not path.is_file():
        raise HTTPException(409, "Experiment evidence is missing. Run and evaluate an experiment first.")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise HTTPException(409, "Experiment evidence cannot be read.") from exc
    experiment = next(
        (e for e in record.get("experiments", [])
         if isinstance(e, dict) and e.get("experiment_id") == experiment_id),
        None,
    )
    if not experiment or not str(experiment.get("artifact_ref") or "").startswith("gs://"):
        raise HTTPException(409, "No trained candidate artifact is recorded for this experiment.")
    if not any(
        row.get("metric") == "rmse"
        and isinstance(row.get("baseline"), (float, int))
        and isinstance(row.get("candidate"), (float, int))
        and not isinstance(row.get("baseline"), bool)
        and not isinstance(row.get("candidate"), bool)
        and math.isfinite(row["baseline"])
        and math.isfinite(row["candidate"])
        for row in (experiment.get("metric_comparison") or [])
        if isinstance(row, dict)
    ):
        raise HTTPException(409, "Baseline–candidate RMSE comparison is incomplete. Promotion blocked.")
    return experiment


@app.post("/decisions")
def save_decision(req: DecisionRequest):
    """Human approval. Only an approval can replace the production model."""
    if req.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'.")
    incident_id, experiment_id = _safe_id(req.incident_id), _safe_id(req.experiment_id)
    gcs_pull_shared_state()
    if incident_id:
        gcs_download(f"{incident_id}/")   # the candidate may only be in the bucket (e.g. after a restart)
    reg = _registry()
    promoted = False

    if req.decision == "approve":
        if not incident_id or not experiment_id:
            raise HTTPException(400, "Approval requires incident_id and experiment_id.")
        _verified_candidate(incident_id, experiment_id)
        candidate = ARTIFACTS_DIR / incident_id / experiment_id / "training_result.joblib"
        if not candidate.exists():
            _fetch_trained_model(incident_id, experiment_id, candidate)   # trained by the training job
        if candidate.exists():
            # The monitoring agent reads REFERENCE_MODEL_URI, not the local artifacts path.
            # Update the real reference model BEFORE recording successful promotion.
            _upload_reference_model(candidate.read_bytes())
            BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
            _backup_baseline()
            shutil.copy2(candidate, BASELINE_PATH)
            reg["production_model_version"] = f"{incident_id}/{experiment_id}"
            promoted = True

    entry = {"event": req.decision, "incident_id": incident_id, "experiment_id": experiment_id,
             "model_promoted": promoted, "at": _now()}
    reg["history"].append(entry)
    _save_registry(reg)
    to_upload = [REGISTRY_PATH] + ([BASELINE_PATH.parent] if promoted else [])
    if incident_id:
        out_dir = ARTIFACTS_DIR / incident_id
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "human_decision.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        to_upload.append(out_dir / "human_decision.json")
    gcs_upload(to_upload)
    return {"production_model_version": reg["production_model_version"],
            "decision": req.decision, "model_promoted": promoted}
