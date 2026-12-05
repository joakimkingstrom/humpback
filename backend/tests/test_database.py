"""How Plekstender connects to Postgres: the pool's size from the settings, no JIT, and the
web app's statements stopped when they run for too long."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from plekstender import db
from plekstender.config import get_settings

pytestmark = pytest.mark.db


@pytest.fixture
async def fresh_engine(monkeypatch: pytest.MonkeyPatch, migrated_db: None) -> AsyncIterator[None]:
    """An engine made by this test (and gone after it), as a process starting up makes it."""
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    monkeypatch.setattr(db, "_statement_timeout_s", 0)
    yield
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    get_settings.cache_clear()


async def test_pool_size_and_no_jit(fresh_engine: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_POOL_SIZE", "3")
    monkeypatch.setenv("DB_POOL_OVERFLOW", "1")
    get_settings.cache_clear()
    pool = db.get_engine().sync_engine.pool
    assert (pool.size(), pool._max_overflow) == (3, 1)  # type: ignore[attr-defined]
    async with db.get_sessionmaker()() as session:
        assert await session.scalar(text("SHOW jit")) == "off"
        # A job (not the web app): no limit.
        assert await session.scalar(text("SHOW statement_timeout")) == "0"


async def test_the_web_app_stops_long_statements(fresh_engine: None) -> None:
    db.limit_statements(1)
    async with db.get_sessionmaker()() as session:
        assert await session.scalar(text("SHOW statement_timeout")) == "1s"
        with pytest.raises(OperationalError, match="statement timeout"):
            await session.execute(text("SELECT pg_sleep(3)"))


def test_defaults() -> None:
    settings = get_settings()
    assert (settings.db_pool_size, settings.db_pool_overflow) == (10, 20)
    assert settings.db_statement_timeout == 60
