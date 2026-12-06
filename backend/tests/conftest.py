"""Shared fixtures.

- ``tmp_settings``: settings pointing at a fresh temp data dir (raw store, secret,
  ``app.db``); the global engine is reset so ``session_scope()`` uses the temp DB.
- ``db_engine``: engine for that temp SQLite DB with all tables created.
- ``db_session``: a Session on ``db_engine`` (closed after the test).
- ``seeded_session``: ``db_session`` with the project's seeds/*.yaml loaded.
"""
from __future__ import annotations

import pytest

from orechain.core import config, db
from orechain.models import Base


@pytest.fixture
def tmp_settings(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("ORECHAIN_DATA_DIR", str(data))
    monkeypatch.setenv("ORECHAIN_DATABASE_URL", f"sqlite:///{(data / 'app.db').as_posix()}")
    monkeypatch.delenv("ORECHAIN_RAW_DIR", raising=False)
    monkeypatch.delenv("ORECHAIN_SESSION_SECRET", raising=False)
    config.reset_settings()
    db.reset_engine()
    yield config.get_settings()
    db.reset_engine()
    config.reset_settings()


@pytest.fixture
def db_engine(tmp_settings):
    engine = db.get_engine()
    Base.metadata.create_all(engine)
    yield engine


@pytest.fixture
def db_session(db_engine):
    session = db.get_sessionmaker()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def seeded_session(db_session):
    from orechain.seeding import load_seeds
    load_seeds(db_session, config.ROOT_DIR / "seeds")
    db_session.commit()
    return db_session
