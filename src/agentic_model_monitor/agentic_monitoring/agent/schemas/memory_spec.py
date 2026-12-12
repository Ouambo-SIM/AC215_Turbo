from datetime import datetime, timezone
from typing import Literal, Any
from pydantic import BaseModel, Field

StageType = Literal[
    "drift_detection",
    "experiment",
    "evaluation",
]

Status = Literal[
    "STARTED",
    "IN_PROGRESS",
    "COMPLETED",
    "FAILED",
]


class WorkflowEvent(BaseModel):
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    stage: StageType
    run_id: str
    status: Status
    message: str | None = None


class StageRun(BaseModel):
    run_id: str
    stage: StageType
    status: Status = "STARTED"

    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    ended_at: datetime | None = None

    progress: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class IncidentMemory(BaseModel):
    incident_id: str
    model_version: str

    runs: list[StageRun] = Field(default_factory=list)
    events: list[WorkflowEvent] = Field(default_factory=list)