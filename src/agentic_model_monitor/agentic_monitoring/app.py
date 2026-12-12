"""Optional standalone monitoring-agent HTTP service."""
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Agentic Model Monitoring", version="1.1.0")


class RunRequest(BaseModel):
    mode: Literal["evaluation", "experiment"] = "evaluation"
    source_incident_id: str | None = None


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/run")
def run_monitoring(request: RunRequest | None = None):
    from agentic_monitoring.main import main
    request = request or RunRequest()
    return main(run_mode=request.mode, source_incident_id=request.source_incident_id)
