"""API tests: POST /models/upload."""
import turbo_api


def test_upload_joblib_is_accepted(client):
    files = {"file": ("model.joblib", b"fake model bytes")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 200
    assert response.json()["model_version"] == "production_latest"
    assert turbo_api.BASELINE_PATH.read_bytes() == b"fake model bytes"   # saved as the baseline


def test_upload_wrong_file_type_is_rejected(client):
    files = {"file": ("notes.txt", b"hello")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 400


def test_upload_too_large_is_rejected(client, monkeypatch):
    monkeypatch.setattr(turbo_api, "MAX_UPLOAD_MB", 0)   # any non-empty file is now "too big"
    files = {"file": ("model.joblib", b"x")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 413
    

def test_upload_uppercase_extension_is_accepted(client):
    files = {"file": ("model.PKL", b"fake model bytes")}

    response = client.post("/models/upload", files=files)

    assert response.status_code == 200
