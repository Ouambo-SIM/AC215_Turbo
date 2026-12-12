#!/usr/bin/env python3
"""Try the Turbo dashboard on your computer with a MOCK API (no keys, no Docker, no agent).

What it does
    - serves the dashboard (index.html, css/, js/) from the folder above this file
    - answers the same /api/... endpoints as the real API, with made-up results

Run (from the frontend folder):
    python3 dev/mock_server.py
    -> open http://localhost:8000 and upload dev/sample_model.joblib

Options to see the other screens:
    --delay 8            how many seconds the "agent" takes (default 4; shows the loading screen)
    --fail-evaluation    the evaluation fails  -> red error message
    --no-candidate       the experiment makes no model -> Approve is disabled
    --not-promoted       Approve is saved but the model is not replaced -> warning screen
    --port 9000          use another port

Only the Python standard library is needed. This is for trying the page by hand;
the automated tests use their own fake API (tests/fakeApi.js).
"""
import argparse
import json
import threading
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the frontend folder
JOBS = {}                                              # job_id -> {"ready_at", "result" | "error"}
LOCK = threading.Lock()
OPTS = None


EVALUATION = {
    "incident_id": "inc-demo-1",
    "model_version": "production_latest",
    "executive_summary": "Drift detected in month and event_name_1. MAE is up 8.75% versus the last week.",
    "findings": [
        {"severity": "warning", "category": "data_drift",
         "summary": "The distribution of month changed compared with the training data.",
         "evidence_refs": ["drift_report.json"]},
        {"severity": "high", "category": "performance_drop",
         "summary": "MAE rose from 10.00 to 10.88 on the latest sales.", "evidence_refs": ["metrics.json"]},
        {"severity": "info", "category": "data_quality",
         "summary": "No missing values in the latest batch.", "evidence_refs": []},
    ],
    "experiments": [],
    "recommendation": {
        "action": "RUN_EXPERIMENT",
        "summary": "Retrain on the most recent weeks and compare with production.",
        "rationale": "Drift and a rising error suggest the model no longer matches current sales.",
        "expected_benefit": "Roughly 9% lower MAE.",
        "risks": ["Training takes a few minutes", "Candidate may overfit recent promotions"],
        "requires_approval": True,
    },
}


def experiment_result():
    if OPTS.no_candidate:
        exp = {"experiment_id": "exp-1", "experiment_type": "retrain", "status": "failed",
               "error": "training crashed (mock)"}
    else:
        exp = {"experiment_id": "exp-1", "experiment_type": "retrain", "status": "completed",
               "baseline_metrics": {"mae": 10.88, "wape": 0.214, "bias": -1.52},
               "candidate_metrics": {"mae": 9.91, "wape": 0.193, "bias": -0.48},
               "mae_improvement_pct": 8.9}
    return {**EVALUATION, "incident_id": "inc-demo-2", "experiments": [exp]}


def new_job(result=None, error=None):
    job_id = uuid.uuid4().hex[:8]
    with LOCK:
        JOBS[job_id] = {"ready_at": time.time() + OPTS.delay, "result": result, "error": error}
    return {"job_id": job_id}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _json(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def do_GET(self):
        if not self.path.startswith("/api/"):
            return super().do_GET()
        path = self.path[len("/api"):]
        if path == "/health":
            return self._json({"status": "ok", "storage": "mock"})
        if path.startswith("/jobs/"):
            job = JOBS.get(path.rsplit("/", 1)[1])
            if job is None:
                return self._json({"detail": "Unknown job."}, 404)
            if time.time() < job["ready_at"]:
                return self._json({"status": "running"})
            if job["error"]:
                return self._json({"status": "error", "error": job["error"]})
            return self._json({"status": "done", "result": job["result"]})
        return self._json({"detail": "Not found"}, 404)

    def do_POST(self):
        path = self.path[len("/api"):] if self.path.startswith("/api/") else self.path
        raw = self._body()
        if path == "/models/upload":
            return self._json({"model_version": "production_latest", "model_uri": "mock://production_latest"})
        if path == "/evaluations":
            if OPTS.fail_evaluation:
                return self._json(new_job(error="The agent stopped with an error (mock failure)."))
            return self._json(new_job(result=EVALUATION))
        if path == "/experiments":
            return self._json(new_job(result=experiment_result()))
        if path == "/decisions":
            body = json.loads(raw or b"{}")
            promoted = body.get("decision") == "approve" and not OPTS.not_promoted
            version = f'{body.get("incident_id")}/{body.get("experiment_id")}' if promoted else "production_latest"
            return self._json({"production_model_version": version, "decision": body.get("decision"),
                               "model_promoted": promoted})
        return self._json({"detail": "Not found"}, 404)


def main():
    global OPTS
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1", help="bind address; 0.0.0.0 for Docker only")
    p.add_argument("--delay", type=float, default=4.0, help="seconds the mock agent takes")
    p.add_argument("--fail-evaluation", action="store_true")
    p.add_argument("--no-candidate", action="store_true")
    p.add_argument("--not-promoted", action="store_true")
    OPTS = p.parse_args()
    server = ThreadingHTTPServer((OPTS.host, OPTS.port), Handler)
    print(f"Turbo dashboard (mock API): http://localhost:{OPTS.port}   (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
