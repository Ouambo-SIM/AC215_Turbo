
from datetime import datetime, timezone
from typing import Any

from ..schemas.memory_spec import (
    IncidentMemory,
    StageRun,
    WorkflowEvent,
    StageType,
    Status,
)


def update_stage(
    memory: IncidentMemory,
    stage: StageType,
    run_id: str,
    status: Status,
    message: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> StageRun:

    now = datetime.now(timezone.utc)

    run = next(
        (r for r in memory.runs if r.run_id == run_id),
        None,
    )

    if run is None:
        if status != "STARTED":
            raise ValueError("Stage must start before it can be updated")

        run = StageRun(
            run_id=run_id,
            stage=stage,
            status="STARTED",
            started_at=now,
        )
        memory.runs.append(run)

    else:
        if run.stage != stage:
            raise ValueError("Run ID belongs to a different stage")

        if run.status in ("COMPLETED", "FAILED"):
            raise ValueError("Cannot update a finished stage")

        if status == "STARTED":
            raise ValueError("Stage has already started")

        run.status = status

    if message is not None:
        run.progress = message

    if result is not None:
        run.result = result

    if error is not None:
        run.error = error

    if status in ("COMPLETED", "FAILED"):
        run.ended_at = now

    memory.events.append(
        WorkflowEvent(
            timestamp=now,
            stage=stage,
            run_id=run_id,
            status=status,
            message=message,
        )
    )

    return run
