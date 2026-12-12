"""Shared test configuration."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

for path in (
    ROOT / "src",
    ROOT / "src" / "agentic_model_monitor",
    ROOT / "src" / "app" / "api",
    ROOT / "src" / "app" / "api" / "tests",
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


@pytest.fixture
def everfit_env(tmp_path, monkeypatch):
    """Temporary app database, local model storage and a fake Supabase (no cloud calls)."""
    from everfit.store import set_store
    from everfit_testkit import build_env

    env = build_env(tmp_path, monkeypatch)
    yield env
    set_store(None)
    env.store.dispose()


@pytest.fixture
def client(everfit_env):
    """A signed-in user whose workspace is connected to a database and has a reference model."""
    return everfit_env.client()
