"""Shared test setup: every test gets a clean, temporary copy of the API's storage."""
import pytest
from fastapi.testclient import TestClient

import turbo_api


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client whose files go to a temp folder, with no Google Cloud and no real agent."""
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(turbo_api, "ARTIFACTS_DIR", artifacts)
    monkeypatch.setattr(turbo_api, "BASELINE_PATH", artifacts / "production_latest" / "training_result.joblib")
    monkeypatch.setattr(turbo_api, "REGISTRY_PATH", artifacts / "registry.json")
    monkeypatch.setattr(turbo_api, "GS_BUCKET", "")      # "" = local only, never touch GCS
    turbo_api.JOBS.clear()
    return TestClient(turbo_api.app)
