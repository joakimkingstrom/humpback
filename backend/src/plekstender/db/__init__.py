"""Database engine and session management."""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from plekstender.config import get_settings

_statement_timeout_s = 0


def limit_statements(seconds: int) -> None:
    """From here on, this process's new connections stop a statement that has run for
    `seconds` (0: never). The web app calls it before it first connects; the worker doesn't,
    since a first sync or a clean-up takes as long as it needs."""
    global _statement_timeout_s
    _statement_timeout_s = seconds


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    # Set on our own connections, so they hold whatever Postgres is used and however it's
    # set up. No JIT: compiling a query costs more than it saves at these sizes (it was a
    # third of the Tracks page's time, and half of an Albums query's).
    options = "-c jit=off"
    if _statement_timeout_s:
        options += f" -c statement_timeout={_statement_timeout_s * 1000}"
    return create_async_engine(
        settings.sqlalchemy_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_overflow,
        connect_args={"options": options},
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, committed by the route handler. It ends
    when the handler returns (see `DbDep`), not when the response has been sent."""
    async with get_sessionmaker()() as session:
        yield session


async def release(db: AsyncSession) -> None:
    """Gives the session's connection back to the pool (its transaction ends, anything
    pending is saved): for a handler that has read what it needs and now waits on something
    slow, such as Plex or ffmpeg. The rows it loaded stay usable, and a later query takes a
    connection again."""
    await db.commit()
