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


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().sqlalchemy_url, pool_pre_ping=True)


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
