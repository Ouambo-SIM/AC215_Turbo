"""Exercise the actual atomic store method against a real SQL database (offline)."""
import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Column, DateTime, JSON, MetaData, String, Table, and_, create_engine, insert, select, update


@pytest.fixture
def registry(tmp_path):
    metadata = MetaData()
    workspaces = Table("workspaces", metadata,
                       Column("id", String, primary_key=True),
                       Column("production_model_id", String),
                       Column("updated_at", DateTime))
    versions = Table("model_versions", metadata,
                     Column("id", String, primary_key=True),
                     Column("workspace_id", String), Column("role", String),
                     Column("source", String), Column("uri", String),
                     Column("filename", String), Column("sha256", String),
                     Column("parent_id", String), Column("details", JSON),
                     Column("created_at", DateTime))
    engine = create_engine(f"sqlite:///{tmp_path / 'registry.sqlite'}")
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(insert(workspaces), [{"id": "w", "production_model_id": "old"},
                                          {"id": "other", "production_model_id": "other-old"}])
        conn.execute(insert(versions), [{"id": "old", "workspace_id": "w"},
                                       {"id": "other-old", "workspace_id": "other"}])
    tree = ast.parse(Path("src/app/api/everfit/store.py").read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == "promote_model_version")
    ns = {"workspaces": workspaces, "model_versions": versions,
          "and_": and_, "insert": insert, "update": update,
          "utcnow": lambda: datetime.now(timezone.utc)}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<atomic promotion>", "exec"), ns)

    def get_model_version(workspace_id, model_id):
        with engine.connect() as conn:
            row = conn.execute(select(versions).where(and_(versions.c.id == model_id,
                               versions.c.workspace_id == workspace_id))).mappings().first()
            return dict(row) if row else None

    store = SimpleNamespace(engine=engine, get_model_version=get_model_version)

    def promote(model_id, expected="old", workspace="w"):
        return ns["promote_model_version"](store, workspace, expected_model_id=expected,
            model_id=model_id, uri=f"gs://test/{model_id}", sha256="a" * 64,
            details={"experiment_id": "test"})

    def active(workspace="w"):
        with engine.connect() as conn:
            return conn.execute(select(workspaces.c.production_model_id).where(
                workspaces.c.id == workspace)).scalar_one()

    def ids():
        with engine.connect() as conn:
            return set(conn.execute(select(versions.c.id)).scalars())

    try:
        yield promote, active, ids
    finally:
        engine.dispose()


def test_promotion_records_parent_and_preserves_original(registry):
    promote, active, ids = registry
    model = promote("new")
    assert model["parent_id"] == "old"
    assert model["source"] == "promotion"
    assert active() == "new"
    assert active("other") == "other-old"
    assert ids() == {"old", "other-old", "new"}


def test_stale_reference_rolls_back_registration(registry):
    promote, active, ids = registry
    assert promote("first") is not None
    assert promote("stale") is None
    assert active() == "first"
    assert "stale" not in ids()


def test_simultaneous_approvals_only_one_wins(registry):
    promote, active, ids = registry
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(promote, ["candidate-a", "candidate-b"]))
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    assert active() == winners[0]["id"]
    assert ids() == {"old", "other-old", winners[0]["id"]}


def test_wrong_workspace_reference_does_not_promote(registry):
    promote, active, ids = registry
    assert promote("wrong", expected="other-old") is None
    assert active() == "old"
    assert active("other") == "other-old"
    assert "wrong" not in ids()
