"""Cloud Run Job entry point: run exactly one EverFit.ai agent job.

    python -m agentic_monitoring.job_runner          # EVERFIT_JOB_ID from the execution override

The backend creates the job row and starts one Cloud Run execution with EVERFIT_JOB_ID as its
only override. This process marks the job running, keeps its heartbeat fresh, runs the agent
for that job's workspace and records the result (or a safe error) in the application database.
Backend pods can therefore be scaled down or restarted without affecting the run.

EVERFIT_JOB_ID=__probe__ is a deployment check: it verifies the database connection, the
encryption key and the agent imports, then exits without running an agent or calling OpenAI.
"""
from __future__ import annotations

import logging
import os
import sys
import threading

PROBE_ID = "__probe__"
HEARTBEAT_SECONDS = int(os.getenv("EVERFIT_HEARTBEAT_SECONDS", "30"))
log = logging.getLogger("everfit.job_runner")


def _default_main(job_id: str) -> dict:
    from agentic_monitoring.main import main

    return main(job_id=job_id)


def probe(store) -> int:
    """Cheap deployment validation (no agent run, no LLM call)."""
    from everfit.security import decrypt_secret, encrypt_secret

    store.ping()
    key = os.getenv("EVERFIT_ENCRYPTION_KEY", "")
    assert decrypt_secret(encrypt_secret("probe", key), key) == "probe"
    import agentic_monitoring.main  # noqa: F401  - all agent dependencies importable

    print("EverFit.ai agent job probe: database, encryption key and agent imports OK", flush=True)
    return 0


def run_job(job_id: str, store=None, agent_main=_default_main,
            heartbeat_seconds: int = HEARTBEAT_SECONDS) -> int:
    from everfit.store import get_store

    store = store or get_store()
    if job_id == PROBE_ID:
        return probe(store)
    job = store.get_job_unscoped(job_id)
    if job is None or job["status"] not in ("queued", "running"):
        print(f"Job {job_id} is unknown or already finished; nothing to do.", flush=True)
        return 0
    store.mark_job_running(job_id)
    stop = threading.Event()

    def beat():
        while not stop.wait(heartbeat_seconds):
            try:
                store.heartbeat(job_id)
            except Exception:  # noqa: BLE001 - a missed heartbeat must not end the run
                log.warning("Heartbeat failed for job %s", job_id)

    threading.Thread(target=beat, daemon=True).start()
    try:
        result = agent_main(job_id)
        store.finish_job(job_id, status="done", result=result)
        print(f"Job {job_id} finished.", flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001 - recorded for the user, details stay in the logs
        log.exception("Job %s failed", job_id)
        store.finish_job(job_id, status="error",
                         error=f"The agent stopped with an error: {type(exc).__name__}: {str(exc)[:500]}")
        return 1
    finally:
        stop.set()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    job_id = os.getenv("EVERFIT_JOB_ID", "").strip()
    if not job_id:
        print("EVERFIT_JOB_ID is not set.", file=sys.stderr)
        return 2
    return run_job(job_id)


if __name__ == "__main__":
    sys.exit(main())
