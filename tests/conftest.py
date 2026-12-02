"""Shared test configuration."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

for path in (
    ROOT / "src",
    ROOT / "src" / "agentic_model_monitor",
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


# Shared FastAPI test client for the root test suite.
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    import turbo_api

    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(turbo_api, "ARTIFACTS_DIR", artifacts)
    monkeypatch.setattr(
        turbo_api,
        "BASELINE_PATH",
        artifacts / "production_latest" / "training_result.joblib",
    )
    monkeypatch.setattr(
        turbo_api,
        "REGISTRY_PATH",
        artifacts / "registry.json",
    )
    monkeypatch.setattr(turbo_api, "GS_BUCKET", "")
    turbo_api.JOBS.clear()

    # Never contact Google Cloud during unit tests.
    monkeypatch.setattr(
        turbo_api,
        "_upload_reference_model",
        lambda data: (
            turbo_api.BASELINE_PATH.parent.mkdir(
                parents=True, exist_ok=True
            ),
            turbo_api.BASELINE_PATH.write_bytes(data),
            "gs://test-bucket/reference-model/model.joblib",
        )[-1],
    )

    yield TestClient(turbo_api.app)

    turbo_api.JOBS.clear()
