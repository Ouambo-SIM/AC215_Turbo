"""Credential-free tests for agent workflow, validation and preparation.

These tests are deliberately deterministic: no OpenAI, GCS, Supabase or W&B calls.
"""
from types import SimpleNamespace

import pandas as pd
import pytest
from pydantic import ValidationError

from agentic_monitoring.agent.schemas.memory_spec import IncidentMemory
from agentic_monitoring.agent.schemas.training_config import (
    PreprocessorConfig,
    RunConfig,
    TrainingJobConfig,
)
from agentic_monitoring.agent.tools.session_memory import update_stage
from agentic_monitoring.agent.tools.training_data import make_training_set


def test_stage_lifecycle_tracks_events_and_results():
    memory = IncidentMemory(incident_id="incident-1", model_version="v1")
    run = update_stage(memory, "experiment", "run-1", "STARTED", message="submitted")
    assert run.status == "STARTED"
    assert run.progress == "submitted"
    update_stage(memory, "experiment", "run-1", "IN_PROGRESS", message="training")
    completed = update_stage(memory, "experiment", "run-1", "COMPLETED", result={"rmse": 1.2})
    assert completed.result == {"rmse": 1.2}
    assert completed.ended_at is not None
    assert [event.status for event in memory.events] == ["STARTED", "IN_PROGRESS", "COMPLETED"]


@pytest.mark.parametrize("status", ["IN_PROGRESS", "COMPLETED", "FAILED"])
def test_stage_requires_start(status):
    memory = IncidentMemory(incident_id="i", model_version="v")
    with pytest.raises(ValueError, match="start before"):
        update_stage(memory, "experiment", "run-1", status)


def test_stage_rejects_duplicates_and_stage_mismatch():
    memory = IncidentMemory(incident_id="i", model_version="v")
    update_stage(memory, "drift_detection", "run-1", "STARTED")
    with pytest.raises(ValueError, match="already started"):
        update_stage(memory, "drift_detection", "run-1", "STARTED")
    with pytest.raises(ValueError, match="different stage"):
        update_stage(memory, "experiment", "run-1", "COMPLETED")


def test_failed_stage_cannot_be_restarted():
    memory = IncidentMemory(incident_id="i", model_version="v")
    update_stage(memory, "evaluation", "run-1", "STARTED")
    failed = update_stage(memory, "evaluation", "run-1", "FAILED", error="test failure")
    assert failed.error == "test failure"
    assert failed.ended_at is not None
    with pytest.raises(ValueError, match="finished stage"):
        update_stage(memory, "evaluation", "run-1", "COMPLETED")


def config(**changes):
    args = {"model_name": "ridge", "model_params": {}, "param_grid": {"model__alpha": [0.1, 1.0]}, "cv_splits": 4}
    args.update(changes)
    return RunConfig(**args)


def test_run_config_valid_and_serializable():
    c = config()
    assert c.model_name == "ridge"
    assert RunConfig.model_validate(c.model_dump()) == c


@pytest.mark.parametrize("bad_grid", [{}, {"alpha": [1.0]}, {"model__alpha": []}, {"model__alpha": [1, 2, 3, 4]}])
def test_invalid_ridge_grid_rejected(bad_grid):
    with pytest.raises(ValidationError):
        config(param_grid=bad_grid)


def test_linear_regression_requires_empty_grid():
    assert config(model_name="linear_regression", param_grid={}).param_grid == {}
    with pytest.raises(ValidationError):
        config(model_name="linear_regression", param_grid={"model__alpha": [1]})


def test_cv_minimum_and_extra_settings_rejected():
    with pytest.raises(ValidationError):
        config(cv_splits=1)
    with pytest.raises(ValidationError):
        config(unexpected="not allowed")


def test_preprocessor_ordinal_configuration():
    fields = {"lags": [1, 7], "cat_ftrs": [], "ordinal_ftrs": ["priority"], "ordinal_cats": [["low", "high"]], "target_ftr_tolag": [], "month_ftrs": [], "wday_ftrs": []}
    assert PreprocessorConfig(**fields).ordinal_cats[0] == ["low", "high"]
    with pytest.raises(ValidationError):
        PreprocessorConfig(**{**fields, "ordinal_cats": []})
    with pytest.raises(ValidationError):
        PreprocessorConfig(**{**fields, "ordinal_cats": [[]]})
    with pytest.raises(ValidationError):
        PreprocessorConfig(**{**fields, "lags": [0]})


def test_training_job_default_preprocessor():
    job = TrainingJobConfig(**config().model_dump(), experiment_id="exp-1", data_uri="gs://fake-bucket/data.parquet")
    assert job.preprocessor_config.lags == [2]
    assert job.output_prefix == "training-runs"


def test_training_set_excludes_target_and_id():
    frame = pd.DataFrame({"id": [1, 2, 3], "sales_quantity": [10.0, 20.0, 30.0], "price": [1.0, 2.0, 3.0], "event": ["a", "b", "a"]})
    X, y, scaler = make_training_set(frame)
    assert len(X) == len(y) == 3
    assert "sales_quantity" not in X.columns and "id" not in X.columns
    assert any(col.startswith("event_") for col in X.columns)
    assert hasattr(scaler, "transform")


def test_training_set_rejects_missing_target_and_filters_nulls():
    with pytest.raises(KeyError):
        make_training_set(pd.DataFrame({"x": [1, 2]}))
    frame = pd.DataFrame({"sales_quantity": [2.0, None, 6.0], "price": [3.0, 4.0, 5.0]})
    X, y, _ = make_training_set(frame)
    assert len(y) == len(X) == 2
    assert list(y) == [2.0, 6.0]
