"""Shared test helpers: temporary SQLite app database, test accounts, signed-in clients,
a fake Supabase project and local model storage. No network, no cloud, no real accounts."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

TEST_PASSWORD = "correct horse battery staple"
GOOD_URL = "https://abcdefghijklmnopqrst.supabase.co"
OTHER_URL = "https://tsrqponmlkjihgfedcba.supabase.co"
GOOD_KEY = "test-anon-key-0123456789abcdef"
PUBLIC_IP = ["104.18.38.10"]


def sample_records(n: int = 40, **overrides) -> list[dict]:
    rows = []
    for i in range(n):
        row = {
            "id": i + 1,
            "created_at": f"2026-01-{(i % 28) + 1:02d}T00:00:{i % 60:02d}Z",
            "sales_quantity": float(10 + i % 7),
            "sell_price": 2.5 + (i % 3) * 0.25,
            "wday": i % 7 + 1,
            "month": 1,
            "day_of_month": (i % 28) + 1,
            "event_name_1": None,
            "event_type_1": None,
            "event_name_2": None,
            "event_type_2": None,
            "lag_features": {f"Sales_Quantity_lag{k}": float(i + k) for k in range(1, 4)}
            | {f"sell_price_lag{k}": 2.5 for k in range(1, 4)},
        }
        row.update(overrides)
        rows.append(row)
    return rows


class FakeSupabase:
    """Plays the role of fetch_monitoring_records for many projects at once."""

    def __init__(self):
        # (url, key, table) -> records or an exception to raise
        self.projects: dict[tuple[str, str, str], object] = {}
        self.calls: list[tuple[str, str]] = []

    def add(self, url=GOOD_URL, key=GOOD_KEY, table="Drift_Dataset", records=None):
        self.projects[(url, key, table)] = sample_records() if records is None else records

    def fetch(self, url, key, table="Drift_Dataset", limit=1000, timeout=None):
        self.calls.append((url, table))
        value = self.projects.get((url, key, table))
        if value is not None:
            if isinstance(value, Exception):
                raise value
            return value
        if any(u == url and k == key for (u, k, _t) in self.projects):
            raise RuntimeError("{'code': 'PGRST205', 'message': 'Could not find the table'}")
        if any(u == url for (u, _k, _t) in self.projects):
            raise RuntimeError("{'message': 'Invalid API key', 'code': 401}")
        raise RuntimeError("ConnectError: name or service not known")


@dataclass
class Env:
    turbo_api: object
    store: object
    supabase: FakeSupabase
    tmp: Path

    def add_user(self, email: str, trusted: bool = True, password: str = TEST_PASSWORD) -> dict:
        from everfit.security import hash_password

        return self.store.upsert_user(email, hash_password(password), trusted_presenter=trusted)

    def client(self, email: str = "alice@example.edu", *, trusted: bool = True,
               connected: bool = True, with_model: bool = True, login: bool = True) -> TestClient:
        if self.store.get_user_by_email(email) is None:
            self.add_user(email, trusted=trusted)
        client = TestClient(self.turbo_api.app, headers={"X-EverFit-Request": "1"})
        if login:
            response = client.post("/auth/login", json={"email": email, "password": TEST_PASSWORD})
            assert response.status_code == 200, response.text
        if connected:
            key = f"{GOOD_KEY}-{email.split('@')[0]}"
            self.supabase.add(key=key)
            response = client.post("/connection", json={"url": GOOD_URL, "key": key})
            assert response.status_code == 200, response.text
        if connected and with_model:
            response = client.post("/models/demo")
            assert response.status_code == 200, response.text
        return client


def build_env(tmp_path: Path, monkeypatch) -> Env:
    import turbo_api
    from everfit import auth, connections
    from everfit.store import Store, set_store

    monkeypatch.setenv("EVERFIT_SESSION_SECRET", "s" * 48)
    monkeypatch.setenv("EVERFIT_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("EVERFIT_COOKIE_SECURE", "0")
    monkeypatch.delenv("EVERFIT_AUTHORIZED_EMAILS", raising=False)
    monkeypatch.delenv("EVERFIT_TRUST_PROXY", raising=False)

    store = Store(f"sqlite:///{tmp_path / 'everfit.db'}")
    store.create_all()
    set_store(store)
    auth.throttle.reset()

    artifacts = tmp_path / "artifacts"
    demo = tmp_path / "demo" / "model.pkl"
    demo.parent.mkdir(parents=True)
    demo.write_bytes(b"trusted demo model bytes")
    monkeypatch.setattr(turbo_api, "ARTIFACTS_DIR", artifacts)
    monkeypatch.setattr(turbo_api, "MODEL_STORE_URI", str(tmp_path / "model_store"))
    monkeypatch.setattr(turbo_api, "DEMO_MODEL_URI", str(demo))
    monkeypatch.setattr(turbo_api, "GS_BUCKET", "")
    monkeypatch.setattr(turbo_api, "LOCAL_DEV_UPLOADS", False)
    # Most endpoint tests use fake model bytes: isolate their version/storage behavior
    # from the real prediction preflight, which has its own dedicated tests.
    monkeypatch.setattr(turbo_api, "_preflight_upload_model", lambda workspace, data, ext: None)

    supabase = FakeSupabase()

    def fake_probe(url, key, table, resolver=None, fetch=None):
        return connections.probe_connection(url, key, table, resolver=lambda host: PUBLIC_IP,
                                            fetch=supabase.fetch)

    monkeypatch.setattr(turbo_api, "probe_connection", fake_probe)
    return Env(turbo_api=turbo_api, store=store, supabase=supabase, tmp=tmp_path)


def wait_for_job(client, job_id, timeout=5.0):
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("The job did not finish in time.")
