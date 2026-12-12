"""Optional standalone monitoring-agent HTTP service."""
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Agentic Model Monitoring", version="1.1.0")


class RunRequest(BaseModel):
    mode: Literal["evaluation", "experiment"] = "evaluation"
    source_incident_id: str | None = None
    # EverFit.ai: the workspace context is loaded from the application database by job id.
    job_id: str | None = Field(default=None, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/run")
def run_monitoring(request: RunRequest | None = None):
    from agentic_monitoring.main import main
    request = request or RunRequest()
    if request.job_id:
        return main(job_id=request.job_id)
    return main(run_mode=request.mode, source_incident_id=request.source_incident_id)
