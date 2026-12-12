"""Shared test setup: every test gets a temporary app database and its own storage."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for path in (HERE, HERE.parent, HERE.parents[2], HERE.parents[2] / "agentic_model_monitor"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


@pytest.fixture
def everfit_env(tmp_path, monkeypatch):
    """No Google Cloud, no real Supabase, no real agent: everything local and temporary."""
    from everfit.store import set_store
    from everfit_testkit import build_env

    env = build_env(tmp_path, monkeypatch)
    yield env
    set_store(None)
    env.store.dispose()


@pytest.fixture
def client(everfit_env):
    """A signed-in user with a connected database and a reference model."""
    return everfit_env.client()
