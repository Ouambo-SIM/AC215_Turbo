"""Integration tests for uploading the production model (POST /models/upload)."""

import pytest

import turbo_api


@pytest.mark.integration
def test_upload_joblib_is_accepted(client):
    files = {"file": ("model.joblib", b"fake model bytes")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 200
    assert response.json()["model_version"] == "production_latest"
    assert turbo_api.BASELINE_PATH.read_bytes() == b"fake model bytes"


@pytest.mark.integration
def test_upload_wrong_file_type_is_rejected(client):
    files = {"file": ("notes.txt", b"hello")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 400


@pytest.mark.integration
def test_upload_too_large_is_rejected(client, monkeypatch):
    monkeypatch.setattr(turbo_api, "MAX_UPLOAD_MB", 0)
    files = {"file": ("model.joblib", b"x")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 413


@pytest.mark.integration
def test_upload_uppercase_extension_is_accepted(client):
    files = {"file": ("model.PKL", b"fake model bytes")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 200
