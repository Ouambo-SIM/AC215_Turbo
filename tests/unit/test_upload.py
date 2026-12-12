"""API tests: POST /models/upload and POST /models/demo (per-workspace reference models)."""
from pathlib import Path

import pytest


def _production(env, client):
    return client.get("/auth/me").json()["workspace"]["production_model"]


@pytest.mark.integration
def test_upload_joblib_is_accepted_and_becomes_the_workspace_model(everfit_env, client):
    response = client.post("/models/upload", files={"file": ("model.joblib", b"fake model bytes")})

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "upload"
    assert Path(body["model_uri"]).read_bytes() == b"fake model bytes"
    assert _production(everfit_env, client)["model_version"] == body["model_version"]


@pytest.mark.integration
def test_upload_never_overwrites_previous_versions(everfit_env, client):
    first = client.post("/models/upload", files={"file": ("a.joblib", b"one")}).json()
    second = client.post("/models/upload", files={"file": ("b.joblib", b"two")}).json()

    assert first["model_uri"] != second["model_uri"]
    assert Path(first["model_uri"]).read_bytes() == b"one"
    assert len(client.get("/models").json()["models"]) == 3      # demo + two uploads


@pytest.mark.integration
def test_upload_wrong_file_type_is_rejected(client):
    response = client.post("/models/upload", files={"file": ("notes.txt", b"hello")})

    assert response.status_code == 400


@pytest.mark.integration
def test_upload_too_large_is_rejected(everfit_env, client, monkeypatch):
    monkeypatch.setattr(everfit_env.turbo_api, "MAX_UPLOAD_MB", 0)   # any non-empty file is "too big"

    response = client.post("/models/upload", files={"file": ("model.joblib", b"x")})

    assert response.status_code == 413


@pytest.mark.integration
def test_upload_empty_file_is_rejected(client):
    assert client.post("/models/upload", files={"file": ("m.joblib", b"")}).status_code == 400


@pytest.mark.integration
def test_upload_uppercase_extension_is_accepted(client):
    response = client.post("/models/upload", files={"file": ("model.PKL", b"fake model bytes")})

    assert response.status_code == 200


@pytest.mark.integration
def test_upload_before_connecting_a_database_is_refused(everfit_env):
    client = everfit_env.client("new@example.edu", connected=False)

    response = client.post("/models/upload", files={"file": ("model.joblib", b"x")})

    assert response.status_code == 409
    assert response.json()["detail"] == "Connect your database first."


@pytest.mark.integration
def test_demo_model_before_connecting_a_database_is_refused(everfit_env):
    client = everfit_env.client("new@example.edu", connected=False)

    assert client.post("/models/demo").status_code == 409


@pytest.mark.integration
def test_untrusted_user_cannot_upload_pickles_but_can_use_the_demo_model(everfit_env):
    client = everfit_env.client("guest@example.edu", trusted=False, with_model=False)

    upload = client.post("/models/upload", files={"file": ("model.pkl", b"x")})
    demo = client.post("/models/demo")

    assert upload.status_code == 403
    assert demo.status_code == 200
    assert Path(demo.json()["model_uri"]).read_bytes() == b"trusted demo model bytes"


@pytest.mark.integration
def test_local_dev_mode_lets_untrusted_users_upload(everfit_env, monkeypatch):
    monkeypatch.setattr(everfit_env.turbo_api, "LOCAL_DEV_UPLOADS", True)
    client = everfit_env.client("guest@example.edu", trusted=False, with_model=False)

    assert client.post("/models/upload", files={"file": ("m.pkl", b"x")}).status_code == 200


@pytest.mark.integration
def test_demo_copy_leaves_the_original_model_unchanged(everfit_env, client):
    original = Path(everfit_env.turbo_api.DEMO_MODEL_URI)
    before = original.read_bytes()

    client.post("/models/demo")

    assert original.read_bytes() == before
