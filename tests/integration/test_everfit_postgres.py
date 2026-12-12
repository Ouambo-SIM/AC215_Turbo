"""The application store on a real PostgreSQL database with the Supabase migration applied.

Skipped unless EVERFIT_TEST_DATABASE_URL points at a DISPOSABLE database, e.g.
    EVERFIT_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/everfit_test
Never point it at the real Supabase project: the tests delete their own rows.
"""
import os
import threading
import uuid
from pathlib import Path

import pytest
from everfit.security import hash_password
from everfit.store import JobAdmissionError, Store

ROOT = Path(__file__).resolve().parents[2]
URL = os.getenv("EVERFIT_TEST_DATABASE_URL", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="EVERFIT_TEST_DATABASE_URL not set (needs a disposable Postgres)"),
]


@pytest.fixture(scope="module")
def pg():
    from sqlalchemy import text

    store = Store(URL)
    raw = store.engine.raw_connection()
    try:                                     # run the migration exactly as the SQL editor would
        raw.driver_connection.execute((ROOT / "db" / "everfit_app_schema.sql").read_text())
        raw.driver_connection.commit()
    finally:
        raw.close()
    with store.engine.begin() as conn:
        conn.execute(text("delete from everfit_app.users where email like '%@pg-test.example'"))
    yield store
    with store.engine.begin() as conn:
        conn.execute(text("delete from everfit_app.users where email like '%@pg-test.example'"))
    store.dispose()


def _ws(pg, name):
    return pg.upsert_user(f"{name}-{uuid.uuid4().hex[:6]}@pg-test.example",
                          hash_password("a long enough password"), trusted_presenter=True)["id"]


def test_users_workspaces_models_and_json(pg):
    ws = _ws(pg, "a")
    model = pg.add_model_version(ws, role="original_production", source="demo", uri="gs://b/m.pkl",
                                 details={"nested": {"x": [1, 2]}})
    pg.set_production_model(ws, model["id"])

    assert pg.get_workspace(ws)["production_model_id"] == model["id"]
    assert pg.get_model_version(ws, model["id"])["details"] == {"nested": {"x": [1, 2]}}
    assert pg.get_model_version(ws, model["id"])["created_at"].tzinfo is not None


def test_one_active_job_per_workspace_across_replicas(pg):
    ws = _ws(pg, "b")
    replicas = [Store(URL), Store(URL)]
    results, barrier = [], threading.Barrier(8)

    def admit(i):
        barrier.wait()
        try:
            replicas[i % 2].create_job(ws, "evaluation", max_global_active=50, stale_after_seconds=300)
            results.append("ok")
        except JobAdmissionError:
            results.append("busy")

    threads = [threading.Thread(target=admit, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    [r.dispose() for r in replicas]

    assert results.count("ok") == 1 and results.count("busy") == 7


def test_global_limit_holds_under_concurrency(pg):
    from sqlalchemy import text

    with pg.engine.begin() as conn:          # start from no active jobs in this disposable DB
        conn.execute(text("update everfit_app.jobs set status='error' where status in ('queued','running')"))
    workspaces = [_ws(pg, f"c{i}") for i in range(6)]
    replicas = [Store(URL), Store(URL)]
    results, barrier = [], threading.Barrier(6)

    def admit(i):
        barrier.wait()
        try:
            replicas[i % 2].create_job(workspaces[i], "evaluation", max_global_active=2, stale_after_seconds=300)
            results.append("ok")
        except JobAdmissionError:
            results.append("busy")

    threads = [threading.Thread(target=admit, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    [r.dispose() for r in replicas]

    assert results.count("ok") == 2


def test_job_lifecycle_and_stale_detection(pg):
    ws = _ws(pg, "d")
    job = pg.create_job(ws, "experiment", max_global_active=50, stale_after_seconds=300)
    pg.mark_job_running(job["id"])
    pg.heartbeat(job["id"])
    assert pg.expire_stale_jobs(stale_after_seconds=3600) == 0
    assert pg.expire_stale_jobs(stale_after_seconds=-1) >= 1
    assert pg.get_job(ws, job["id"])["status"] == "error"
    assert pg.get_job(_ws(pg, "e"), job["id"]) is None              # other workspace: invisible


def test_audit_events(pg):
    ws = _ws(pg, "f")
    pg.add_event(ws, "login", {"ip": "x"})
    assert pg.list_events(ws)[0]["event"] == "login"
