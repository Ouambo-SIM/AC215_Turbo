"""Shared application state in the existing Supabase PostgreSQL database.

All tables live in the `everfit_app` schema, separate from the monitoring datasets in
`public` (sales_records, Drift_Dataset). The schema is created by db/everfit_app_schema.sql
(run once in the Supabase SQL editor). Tests and offline local runs use SQLite, where
the schema name is dropped.

Every workspace-owned read takes the workspace id as a filter, so a caller can only see
rows of the workspace derived from its own session.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    create_engine,
    event,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError

SCHEMA = "everfit_app"
ACTIVE_JOB_STATUSES = ("queued", "running")
_JOB_LOCK_KEY = 815_215_001          # pg_advisory_xact_lock key for job admission

metadata = MetaData(schema=SCHEMA)
_json = JSON().with_variant(JSONB(), "postgresql")
_bigint_pk = BigInteger().with_variant(Integer(), "sqlite")

users = Table(
    "users", metadata,
    Column("id", String(36), primary_key=True),
    Column("email", String(320), nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("trusted_presenter", Boolean, nullable=False, default=False),
    Column("active", Boolean, nullable=False, default=True),
    Column("failed_logins", Integer, nullable=False, default=0),
    Column("locked_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

workspaces = Table(
    "workspaces", metadata,
    Column("id", String(36), primary_key=True),
    Column("user_id", String(36), ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
           nullable=False, unique=True),
    Column("db_url", Text),
    Column("db_table", String(63)),
    Column("db_key_ciphertext", Text),
    Column("db_key_fingerprint", String(16)),
    Column("db_key_kind", String(32)),
    Column("db_rows_checked", Integer),
    Column("db_connected_at", DateTime(timezone=True)),
    Column("production_model_id", String(36)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

model_versions = Table(
    "model_versions", metadata,
    Column("id", String(36), primary_key=True),
    Column("workspace_id", String(36), ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="CASCADE"),
           nullable=False),
    Column("role", String(32), nullable=False),      # original_production | candidate | recovered_baseline
    Column("source", String(32), nullable=False),    # demo | upload | promotion
    Column("uri", Text, nullable=False),
    Column("filename", Text),
    Column("sha256", String(64)),
    Column("parent_id", String(36)),
    Column("details", _json),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("model_versions_workspace_idx", model_versions.c.workspace_id, model_versions.c.created_at)

jobs = Table(
    "jobs", metadata,
    Column("id", String(32), primary_key=True),
    Column("workspace_id", String(36), ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="CASCADE"),
           nullable=False),
    Column("kind", String(16), nullable=False),        # evaluation | experiment
    Column("status", String(16), nullable=False),      # queued | running | done | error
    Column("source_incident_id", String(64)),
    Column("model_version_id", String(36)),
    Column("runner", String(16)),          # local | cloudrun | simulated
    Column("execution_name", Text),        # Cloud Run execution (for operators)
    Column("result", _json),
    Column("error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True)),
    Column("heartbeat_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
)
Index("jobs_workspace_idx", jobs.c.workspace_id, jobs.c.created_at)
# At most one queued/running job per workspace, even with many backend replicas.
Index(
    "jobs_one_active_per_workspace", jobs.c.workspace_id, unique=True,
    postgresql_where=jobs.c.status.in_(ACTIVE_JOB_STATUSES),
    sqlite_where=jobs.c.status.in_(ACTIVE_JOB_STATUSES),
)

audit_events = Table(
    "audit_events", metadata,
    Column("id", _bigint_pk, primary_key=True, autoincrement=True),
    Column("workspace_id", String(36), ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="CASCADE"),
           nullable=False),
    Column("event", String(48), nullable=False),
    Column("details", _json),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("audit_events_workspace_idx", audit_events.c.workspace_id, audit_events.c.created_at)


class StoreError(RuntimeError):
    pass


class JobAdmissionError(StoreError):
    """A job cannot start now (workspace already busy or global limit reached)."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def normalize_database_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _row(result) -> dict | None:
    row = result.mappings().first()
    return dict(row) if row is not None else None


def _fix_times(row: dict | None) -> dict | None:
    if row is None:
        return None
    for key, value in row.items():
        if isinstance(value, datetime):
            row[key] = aware(value)
    return row


class Store:
    def __init__(self, database_url: str, pool_size: int = 3, max_overflow: int = 2):
        url = normalize_database_url(database_url)
        if not url:
            raise StoreError("EVERFIT_DATABASE_URL is not set.")
        self.is_sqlite = url.startswith("sqlite")
        self._sqlite_lock = threading.RLock()
        if self.is_sqlite:
            engine = create_engine(url, connect_args={"check_same_thread": False})

            @event.listens_for(engine, "connect")
            def _fk_on(dbapi_conn, _record):
                dbapi_conn.execute("PRAGMA foreign_keys=ON")

            self.engine = engine.execution_options(schema_translate_map={SCHEMA: None})
        else:
            # prepare_threshold=None keeps psycopg compatible with Supabase's poolers.
            self.engine = create_engine(
                url, pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow,
                pool_recycle=300, pool_timeout=10, connect_args={"prepare_threshold": None},
            )

    # ------------------------------------------------------------ setup
    def create_all(self) -> None:
        """Create tables (SQLite tests/offline only; Postgres uses the SQL migration)."""
        metadata.create_all(self.engine)

    def dispose(self) -> None:
        """Close pooled connections (tests, scripts and shutdown)."""
        self.engine.dispose()

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

    # ------------------------------------------------------------ users
    def get_user_by_email(self, email: str) -> dict | None:
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(
                select(users).where(users.c.email == email.strip().lower()))))

    def get_user(self, user_id: str) -> dict | None:
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(select(users).where(users.c.id == user_id))))

    def upsert_user(self, email: str, password_hash: str, trusted_presenter: bool) -> dict:
        """Create the account and its workspace, or replace the password of an existing one."""
        email = email.strip().lower()
        now = utcnow()
        with self.engine.begin() as conn:
            existing = _row(conn.execute(select(users).where(users.c.email == email)))
            if existing:
                user_id = existing["id"]
                conn.execute(update(users).where(users.c.id == user_id).values(
                    password_hash=password_hash, trusted_presenter=trusted_presenter,
                    active=True, failed_logins=0, locked_until=None, updated_at=now))
            else:
                user_id = str(uuid.uuid4())
                conn.execute(insert(users).values(
                    id=user_id, email=email, password_hash=password_hash,
                    trusted_presenter=trusted_presenter, active=True, failed_logins=0,
                    created_at=now, updated_at=now))
            if not _row(conn.execute(select(workspaces.c.id).where(workspaces.c.user_id == user_id))):
                conn.execute(insert(workspaces).values(
                    id=user_id, user_id=user_id, created_at=now, updated_at=now))
        return self.get_user(user_id)

    def set_user_active(self, email: str, active: bool) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(update(users).where(users.c.email == email.strip().lower())
                               .values(active=active, updated_at=utcnow()))
            return res.rowcount > 0

    def list_users(self) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(users.c.email, users.c.trusted_presenter, users.c.active,
                                       users.c.locked_until, users.c.created_at)
                                .order_by(users.c.email)).mappings().all()
        return [_fix_times(dict(r)) for r in rows]

    def record_failed_login(self, user_id: str, max_failures: int, lock_minutes: int) -> None:
        now = utcnow()
        with self.engine.begin() as conn:
            row = _row(conn.execute(select(users.c.failed_logins).where(users.c.id == user_id)))
            failures = (row or {}).get("failed_logins", 0) + 1
            values = {"failed_logins": failures, "updated_at": now}
            if failures >= max_failures:
                values.update(failed_logins=0, locked_until=now + timedelta(minutes=lock_minutes))
            conn.execute(update(users).where(users.c.id == user_id).values(**values))

    def record_successful_login(self, user_id: str, new_hash: str | None = None) -> None:
        values = {"failed_logins": 0, "locked_until": None, "updated_at": utcnow()}
        if new_hash:
            values["password_hash"] = new_hash
        with self.engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == user_id).values(**values))

    # ------------------------------------------------------------ workspaces
    def get_workspace(self, workspace_id: str) -> dict | None:
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(
                select(workspaces).where(workspaces.c.id == workspace_id))))

    def set_connection(self, workspace_id: str, *, url: str, table: str, key_ciphertext: str,
                       key_fingerprint: str, key_kind: str, rows_checked: int) -> None:
        now = utcnow()
        with self.engine.begin() as conn:
            conn.execute(update(workspaces).where(workspaces.c.id == workspace_id).values(
                db_url=url, db_table=table, db_key_ciphertext=key_ciphertext,
                db_key_fingerprint=key_fingerprint, db_key_kind=key_kind,
                db_rows_checked=rows_checked, db_connected_at=now, updated_at=now))

    def clear_connection(self, workspace_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(workspaces).where(workspaces.c.id == workspace_id).values(
                db_url=None, db_table=None, db_key_ciphertext=None, db_key_fingerprint=None,
                db_key_kind=None, db_rows_checked=None, db_connected_at=None,
                updated_at=utcnow()))

    def set_production_model(self, workspace_id: str, model_id: str) -> None:
        with self.engine.begin() as conn:
            owned = _row(conn.execute(select(model_versions.c.id).where(and_(
                model_versions.c.id == model_id, model_versions.c.workspace_id == workspace_id))))
            if not owned:
                raise StoreError("Model version does not belong to this workspace.")
            conn.execute(update(workspaces).where(workspaces.c.id == workspace_id).values(
                production_model_id=model_id, updated_at=utcnow()))

    def promote_model_version(self, workspace_id: str, *, expected_model_id: str | None,
                              model_id: str, uri: str, sha256: str | None,
                              details: dict) -> dict | None:
        """Register and activate a candidate atomically, only if production is unchanged."""
        with self.engine.begin() as conn:
            conn.execute(insert(model_versions).values(
                id=model_id, workspace_id=workspace_id, role="candidate",
                source="promotion", uri=uri, filename=None, sha256=sha256,
                parent_id=expected_model_id, details=details, created_at=utcnow()))
            # The conditional UPDATE is evaluated by the database, not a Python lock.
            updated = conn.execute(update(workspaces).where(and_(
                workspaces.c.id == workspace_id,
                workspaces.c.production_model_id == expected_model_id,
            )).values(production_model_id=model_id, updated_at=utcnow()))
            if updated.rowcount != 1:
                # Roll back registration as well as the failed activation.
                conn.rollback()
                return None
        return self.get_model_version(workspace_id, model_id)

    # ------------------------------------------------------------ model versions
    def add_model_version(self, workspace_id: str, *, role: str, source: str, uri: str,
                          filename: str | None = None, sha256: str | None = None,
                          parent_id: str | None = None, details: dict | None = None,
                          model_id: str | None = None) -> dict:
        model_id = model_id or str(uuid.uuid4())
        with self.engine.begin() as conn:
            conn.execute(insert(model_versions).values(
                id=model_id, workspace_id=workspace_id, role=role, source=source, uri=uri,
                filename=filename, sha256=sha256, parent_id=parent_id, details=details or {},
                created_at=utcnow()))
        return self.get_model_version(workspace_id, model_id)

    def get_model_version(self, workspace_id: str, model_id: str | None) -> dict | None:
        if not model_id:
            return None
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(select(model_versions).where(and_(
                model_versions.c.id == model_id, model_versions.c.workspace_id == workspace_id)))))

    def list_model_versions(self, workspace_id: str, limit: int = 50) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(model_versions)
                                .where(model_versions.c.workspace_id == workspace_id)
                                .order_by(model_versions.c.created_at.desc()).limit(limit)
                                ).mappings().all()
        return [_fix_times(dict(r)) for r in rows]

    # ------------------------------------------------------------ jobs
    def expire_stale_jobs(self, stale_after_seconds: int) -> int:
        """Mark queued/running jobs whose heartbeat stopped as failed (never silently lost)."""
        cutoff = utcnow() - timedelta(seconds=stale_after_seconds)
        with self.engine.begin() as conn:
            return self._expire_stale(conn, cutoff)

    @staticmethod
    def _expire_stale(conn, cutoff: datetime) -> int:
        last_seen = func.coalesce(jobs.c.heartbeat_at, jobs.c.started_at, jobs.c.created_at)
        res = conn.execute(update(jobs).where(and_(
            jobs.c.status.in_(ACTIVE_JOB_STATUSES), last_seen < cutoff)).values(
            status="error", finished_at=utcnow(),
            error="The run stopped reporting progress (its worker was restarted or stopped). "
                  "Start it again."))
        return res.rowcount or 0

    def create_job(self, workspace_id: str, kind: str, *, max_global_active: int,
                   stale_after_seconds: int, source_incident_id: str | None = None,
                   model_version_id: str | None = None) -> dict:
        job_id = uuid.uuid4().hex[:16]
        now = utcnow()
        lock = self._sqlite_lock if self.is_sqlite else _NullLock()
        with lock:
            try:
                with self.engine.begin() as conn:
                    if not self.is_sqlite:
                        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _JOB_LOCK_KEY})
                    self._expire_stale(conn, now - timedelta(seconds=stale_after_seconds))
                    mine = conn.execute(select(func.count()).select_from(jobs).where(and_(
                        jobs.c.workspace_id == workspace_id,
                        jobs.c.status.in_(ACTIVE_JOB_STATUSES)))).scalar_one()
                    if mine:
                        raise JobAdmissionError(
                            "Your workspace is already running an evaluation or experiment. "
                            "Wait for it to finish.")
                    active = conn.execute(select(func.count()).select_from(jobs).where(
                        jobs.c.status.in_(ACTIVE_JOB_STATUSES))).scalar_one()
                    if active >= max_global_active:
                        raise JobAdmissionError(
                            "EverFit.ai is busy with other users' runs right now. "
                            "Try again in a few minutes.")
                    conn.execute(insert(jobs).values(
                        id=job_id, workspace_id=workspace_id, kind=kind, status="queued",
                        source_incident_id=source_incident_id, model_version_id=model_version_id,
                        created_at=now, heartbeat_at=now))
            except IntegrityError:
                raise JobAdmissionError(
                    "Your workspace is already running an evaluation or experiment.") from None
        return self.get_job_unscoped(job_id)

    def get_job(self, workspace_id: str, job_id: str) -> dict | None:
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(select(jobs).where(and_(
                jobs.c.id == job_id, jobs.c.workspace_id == workspace_id)))))

    def get_job_unscoped(self, job_id: str) -> dict | None:
        """For the trusted job runner / agent process only (never for request handlers)."""
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(select(jobs).where(jobs.c.id == job_id))))

    def active_job(self, workspace_id: str) -> dict | None:
        with self.engine.connect() as conn:
            return _fix_times(_row(conn.execute(select(jobs).where(and_(
                jobs.c.workspace_id == workspace_id,
                jobs.c.status.in_(ACTIVE_JOB_STATUSES))).limit(1))))

    def set_job_runner(self, job_id: str, runner: str, execution_name: str | None = None) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(jobs).where(jobs.c.id == job_id)
                         .values(runner=runner, execution_name=execution_name))

    def find_incident_result(self, workspace_id: str, incident_id: str) -> dict | None:
        """The agent decision a finished job of this workspace produced for this incident."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(jobs.c.result).where(and_(
                jobs.c.workspace_id == workspace_id, jobs.c.status == "done"))
                .order_by(jobs.c.created_at.desc()).limit(200)).scalars().all()
        return next((r for r in rows if isinstance(r, dict) and r.get("incident_id") == incident_id), None)

    def mark_job_running(self, job_id: str) -> None:
        now = utcnow()
        with self.engine.begin() as conn:
            conn.execute(update(jobs).where(and_(jobs.c.id == job_id, jobs.c.status == "queued"))
                         .values(status="running", started_at=now, heartbeat_at=now))

    def heartbeat(self, job_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(jobs).where(and_(
                jobs.c.id == job_id, jobs.c.status.in_(ACTIVE_JOB_STATUSES)))
                .values(heartbeat_at=utcnow()))

    def finish_job(self, job_id: str, *, status: str, result: dict | None = None,
                   error: str | None = None) -> bool:
        if status not in ("done", "error"):
            raise ValueError("status must be done or error")
        with self.engine.begin() as conn:
            res = conn.execute(update(jobs).where(and_(
                jobs.c.id == job_id, jobs.c.status.in_(ACTIVE_JOB_STATUSES))).values(
                status=status, result=result, error=error, finished_at=utcnow()))
            return bool(res.rowcount)

    def job_has_incident(self, workspace_id: str, incident_id: str) -> bool:
        """True if a finished job of this workspace produced this incident id."""
        return self.find_incident_result(workspace_id, incident_id) is not None

    # ------------------------------------------------------------ audit
    def add_event(self, workspace_id: str, event_name: str, details: dict | None = None) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(audit_events).values(
                workspace_id=workspace_id, event=event_name, details=details or {},
                created_at=utcnow()))

    def list_events(self, workspace_id: str, limit: int = 50) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(audit_events)
                                .where(audit_events.c.workspace_id == workspace_id)
                                .order_by(audit_events.c.id.desc()).limit(limit)).mappings().all()
        return [_fix_times(dict(r)) for r in rows]


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


_store: Store | None = None
_store_lock = threading.Lock()


def get_store(database_url: str | None = None) -> Store:
    """Process-wide store built from EVERFIT_DATABASE_URL (created once, lazily)."""
    import os

    global _store
    with _store_lock:
        if _store is None:
            _store = Store(
                database_url or os.getenv("EVERFIT_DATABASE_URL", ""),
                pool_size=int(os.getenv("EVERFIT_DB_POOL_SIZE", "3")),
                max_overflow=int(os.getenv("EVERFIT_DB_MAX_OVERFLOW", "2")),
            )
            if _store.is_sqlite and os.getenv("EVERFIT_SQLITE_CREATE", "1") == "1":
                _store.create_all()
        return _store


def set_store(store: Store | None) -> None:
    """Tests: install (or reset) the process-wide store."""
    global _store
    with _store_lock:
        if _store is not None and _store is not store:
            _store.dispose()
        _store = store
