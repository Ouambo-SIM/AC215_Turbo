"""Unit tests: application store, model storage, run context and the setup scripts."""
import importlib.util
import io
import os
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from everfit import model_store
from everfit.run_context import RunContextError, load_run_context
from everfit.security import encrypt_secret, hash_password, verify_password
from everfit.store import JobAdmissionError, Store, StoreError, get_store, normalize_database_url, set_store

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


@pytest.fixture
def store(tmp_path):
    s = Store(f"sqlite:///{tmp_path / 'db.sqlite'}")
    s.create_all()
    yield s
    s.dispose()


def _user(store, email="a@example.edu"):
    return store.upsert_user(email, hash_password("a long enough password"), trusted_presenter=False)


# ---------------------------------------------------------------- store
@pytest.mark.parametrize("raw, expected", [
    ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
    ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("sqlite:///x.db", "sqlite:///x.db"),
])
def test_database_url_normalization(raw, expected):
    assert normalize_database_url(raw) == expected


def test_missing_database_url_is_an_error():
    with pytest.raises(StoreError):
        Store("")


def test_upsert_user_creates_one_workspace_and_updates_password(store):
    first = _user(store)
    second = store.upsert_user("A@Example.edu ", hash_password("another long password"), trusted_presenter=True)

    assert first["id"] == second["id"] and second["trusted_presenter"] is True
    assert verify_password(second["password_hash"], "another long password")
    assert store.get_workspace(first["id"])["user_id"] == first["id"]
    assert [u["email"] for u in store.list_users()] == ["a@example.edu"]
    assert "password_hash" not in store.list_users()[0]


def test_failed_logins_lock_the_account(store):
    user = _user(store)
    for _ in range(3):
        store.record_failed_login(user["id"], max_failures=3, lock_minutes=5)
    assert store.get_user(user["id"])["locked_until"] is not None
    store.record_successful_login(user["id"])
    assert store.get_user(user["id"])["locked_until"] is None


def test_only_one_active_job_per_workspace(store):
    ws = _user(store)["id"]
    job = store.create_job(ws, "evaluation", max_global_active=5, stale_after_seconds=300)
    with pytest.raises(JobAdmissionError):
        store.create_job(ws, "experiment", max_global_active=5, stale_after_seconds=300)
    assert store.finish_job(job["id"], status="done", result={"ok": 1})
    assert not store.finish_job(job["id"], status="error")         # already finished
    store.create_job(ws, "experiment", max_global_active=5, stale_after_seconds=300)


def test_unique_index_is_the_last_line_of_defence(store):
    from sqlalchemy import insert
    from sqlalchemy.exc import IntegrityError

    from everfit.store import jobs, utcnow

    ws = _user(store)["id"]
    store.create_job(ws, "evaluation", max_global_active=5, stale_after_seconds=300)
    with pytest.raises(IntegrityError), store.engine.begin() as conn:
        conn.execute(insert(jobs).values(id="dup", workspace_id=ws, kind="evaluation",
                                         status="running", created_at=utcnow()))


def test_finish_job_rejects_unknown_status(store):
    with pytest.raises(ValueError):
        store.finish_job("x", status="paused")


def test_production_model_must_belong_to_the_workspace(store):
    a, b = _user(store, "a@example.edu")["id"], _user(store, "b@example.edu")["id"]
    model = store.add_model_version(a, role="original_production", source="demo", uri="/m.pkl")
    with pytest.raises(StoreError):
        store.set_production_model(b, model["id"])
    assert store.get_model_version(b, model["id"]) is None
    assert store.get_model_version(a, None) is None


def test_heartbeat_and_incident_lookup(store):
    ws = _user(store)["id"]
    job = store.create_job(ws, "evaluation", max_global_active=5, stale_after_seconds=300)
    store.mark_job_running(job["id"])
    store.heartbeat(job["id"])
    store.finish_job(job["id"], status="done", result={"incident_id": "inc-1"})
    assert store.job_has_incident(ws, "inc-1") and not store.job_has_incident(ws, "inc-2")
    assert store.active_job(ws) is None


def test_get_store_creates_sqlite_tables(tmp_path, monkeypatch):
    set_store(None)
    monkeypatch.setenv("EVERFIT_DATABASE_URL", f"sqlite:///{tmp_path / 'auto.db'}")
    try:
        s = get_store()
        assert s.ping() and s.list_users() == [] and get_store() is s
    finally:
        set_store(None)


# ---------------------------------------------------------------- model storage
def test_local_model_store_never_overwrites(tmp_path):
    ms = model_store.ModelStore(str(tmp_path / "models"))
    uri = ms.put_bytes("ws", "m1", ".pkl", b"one")
    assert Path(uri).read_bytes() == b"one" and uri.endswith("ws/models/m1/model.pkl")
    with pytest.raises(FileExistsError):
        ms.put_bytes("ws", "m1", ".pkl", b"two")
    src = tmp_path / "demo.joblib"
    src.write_bytes(b"demo")
    copied = ms.copy_from("ws", "m2", str(src))
    assert Path(copied).read_bytes() == b"demo" and src.read_bytes() == b"demo"
    with pytest.raises(model_store.ModelStoreError):
        ms.copy_from("ws", "m2", str(src))


class _Blob:
    def __init__(self, bucket, name):
        self.bucket, self.name = bucket, name

    def upload_from_string(self, data, content_type=None, if_generation_match=None):
        self.bucket.client.calls.append(("upload", self.bucket.name, self.name, if_generation_match))
        self.bucket.client.objects[(self.bucket.name, self.name)] = data

    def download_as_bytes(self):
        return self.bucket.client.objects[(self.bucket.name, self.name)]


class _Bucket:
    def __init__(self, client, name):
        self.client, self.name = client, name

    def blob(self, name):
        return _Blob(self, name)

    def copy_blob(self, blob, dest_bucket, new_name, if_generation_match=None):
        self.client.calls.append(("copy", blob.bucket.name, blob.name, dest_bucket.name, new_name, if_generation_match))
        self.client.objects[(dest_bucket.name, new_name)] = self.client.objects[(blob.bucket.name, blob.name)]


class _Client:
    def __init__(self):
        self.calls, self.objects = [], {("training_request_bucket", "reference_model/model.pkl"): b"orig"}

    def bucket(self, name):
        return _Bucket(self, name)


def test_gcs_model_store_uses_create_only_writes_and_server_side_copies():
    client = _Client()
    ms = model_store.ModelStore("gs://training_request_bucket/everfit/workspaces", gcs_client_factory=lambda: client)

    uri = ms.copy_from("ws1", "m1", "gs://training_request_bucket/reference_model/model.pkl")
    up = ms.put_bytes("ws1", "m2", ".joblib", b"new")

    assert uri == "gs://training_request_bucket/everfit/workspaces/ws1/models/m1/model.pkl"
    assert client.calls[0][-1] == 0 and client.calls[1][-1] == 0       # if_generation_match=0
    assert client.objects[("training_request_bucket", "reference_model/model.pkl")] == b"orig"
    assert ms.read_bytes(up) == b"new"


def test_gcs_model_store_imports_local_files(tmp_path):
    client = _Client()
    ms = model_store.ModelStore("gs://b/p", gcs_client_factory=lambda: client)
    src = tmp_path / "m.pkl"
    src.write_bytes(b"local")
    assert ms.read_bytes(ms.copy_from("ws", "m", str(src))) == b"local"


@pytest.mark.parametrize("call", [
    lambda: model_store.ModelStore(""),
    lambda: model_store.split_gs("gs://bucket-only"),
    lambda: model_store.split_gs("s3://x/y"),
    lambda: model_store.model_extension("model.exe"),
    lambda: model_store.ModelStore("gs://b/p")._gcs(),
])
def test_model_store_errors(call):
    with pytest.raises(model_store.ModelStoreError):
        call()


# ---------------------------------------------------------------- run context
def test_run_context_requires_connection_and_model(store, tmp_path):
    key = Fernet.generate_key().decode()
    ws = _user(store)["id"]
    with pytest.raises(RunContextError):
        load_run_context("missing", store=store, encryption_key=key)
    job = store.create_job(ws, "evaluation", max_global_active=5, stale_after_seconds=300)
    with pytest.raises(RunContextError, match="database"):
        load_run_context(job["id"], store=store, encryption_key=key)
    store.set_connection(ws, url="https://abcdefghijklmnopqrst.supabase.co", table="Drift_Dataset",
                         key_ciphertext=encrypt_secret("k" * 30, key), key_fingerprint="f",
                         key_kind="anon", rows_checked=40)
    with pytest.raises(RunContextError, match="model"):
        load_run_context(job["id"], store=store, encryption_key=key)
    model = store.add_model_version(ws, role="original_production", source="demo", uri="/m.pkl")
    store.set_production_model(ws, model["id"])
    ctx = load_run_context(job["id"], store=store, encryption_key=key)
    assert ctx.supabase_key == "k" * 30 and ctx.table == "Drift_Dataset" and ctx.mode == "evaluation"


# ---------------------------------------------------------------- setup scripts
def _load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generate_secrets_adds_missing_values_without_printing_them(tmp_path, capsys):
    gen = _load_script("generate_secrets")
    env_file = tmp_path / "turbo.env"
    env_file.write_text("OPENAI_API_KEY=keep-me\nEVERFIT_SESSION_SECRET=\n", encoding="utf-8")

    gen.main(["--env-file", str(env_file)])
    first = env_file.read_text()
    gen.main(["--env-file", str(env_file)])

    out = capsys.readouterr().out
    values = dict(line.split("=", 1) for line in first.splitlines() if "=" in line)
    assert values["OPENAI_API_KEY"] == "keep-me"
    assert len(values["EVERFIT_SESSION_SECRET"]) >= 48
    Fernet(values["EVERFIT_ENCRYPTION_KEY"].encode())
    assert env_file.read_text() == first                                # never replaced
    assert values["EVERFIT_SESSION_SECRET"] not in out and values["EVERFIT_ENCRYPTION_KEY"] not in out
    assert oct(os.stat(env_file).st_mode)[-3:] == "600"


@pytest.fixture
def users_script(tmp_path, monkeypatch):
    for name in ("EVERFIT_DATABASE_URL", "EVERFIT_AUTHORIZED_EMAILS"):
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / "turbo.env"
    env_file.write_text(f"EVERFIT_DATABASE_URL=sqlite:///{tmp_path / 'u.db'}\n"
                        "EVERFIT_AUTHORIZED_EMAILS=one@example.edu,two@example.edu\n")
    script = _load_script("manage_users")
    return script, env_file, tmp_path


def test_manage_users_sets_hashed_passwords(users_script, capsys):
    script, env_file, tmp = users_script
    pw = "a long enough password"

    script.main(["--env-file", str(env_file), "set-password", "one@example.edu", "--trusted",
                 "--password-stdin"], stdin=io.StringIO(pw + "\n"))
    script.main(["--env-file", str(env_file), "list"])

    out = capsys.readouterr().out
    assert pw not in out and "$argon2" not in out and "one@example.edu" in out and "trusted=yes" in out
    user = Store(f"sqlite:///{tmp / 'u.db'}").get_user_by_email("one@example.edu")
    assert verify_password(user["password_hash"], pw) and pw not in user["password_hash"]


def test_manage_users_setup_all_and_disable(users_script):
    script, env_file, tmp = users_script
    script.main(["--env-file", str(env_file), "setup-all", "--password-stdin"],
                stdin=io.StringIO("first long password\nsecond long password\n"))
    script.main(["--env-file", str(env_file), "disable", "two@example.edu"])
    script.main(["--env-file", str(env_file), "check-db"])
    users = {u["email"]: u for u in Store(f"sqlite:///{tmp / 'u.db'}").list_users()}
    assert users["one@example.edu"]["trusted_presenter"] and not users["two@example.edu"]["active"]


@pytest.mark.parametrize("args, stdin, message", [
    (["set-password", "outsider@example.edu", "--password-stdin"], "a long enough password\n", "not in"),
    (["set-password", "one@example.edu", "--password-stdin"], "short\n", "12 characters"),
    (["set-password", "not-an-email", "--password-stdin"], "a long enough password\n", "email"),
    (["disable", "nobody@example.edu"], "", "No such account"),
])
def test_manage_users_refusals(users_script, args, stdin, message):
    script, env_file, _ = users_script
    with pytest.raises(SystemExit) as err:
        script.main(["--env-file", str(env_file), *args], stdin=io.StringIO(stdin))
    assert message in str(err.value)


def test_manage_users_needs_a_database_url(tmp_path, monkeypatch):
    monkeypatch.delenv("EVERFIT_DATABASE_URL", raising=False)
    script = _load_script("manage_users")
    with pytest.raises(SystemExit, match="EVERFIT_DATABASE_URL"):
        script.main(["--env-file", str(tmp_path / "none.env"), "list"])
