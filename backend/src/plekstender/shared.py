"""What Plekstender's processes share by way of the database: there can be several web
processes (WEB_WORKERS) beside the worker, and some things must happen in one of them at a
time, or be counted by all of them together.

- `lock(name)`: one holder at a time, whichever process it's in (a Postgres advisory lock).
- `gate(name, interval)`: turns at an outside service that allows a request every `interval`
  seconds, handed out so that all the processes together keep to it.
- `leading(name)`: whether this process is the one that does what only one should (the
  start-up chores); it stays so for as long as it runs.

What stays each process's own, on purpose: the caches (each fills its own, and they expire),
the rate limits on the API's routes (guards against runaway use, not exact quotas: with W web
processes someone can make up to W times as many requests of a kind), and how many
conversions run at once (two in each process).
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from plekstender.db import get_engine, get_sessionmaker


def _key(name: str) -> int:
    """A name as the 64-bit number Postgres's advisory locks go by."""
    digest = hashlib.blake2b(name.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


@asynccontextmanager
async def lock(name: str) -> AsyncIterator[None]:
    """Hold `name` (waiting for whoever has it): one holder at a time across every process.
    It takes a database connection for as long as it's held, and is let go of when the block
    ends, however it ends (the lock belongs to the block's transaction)."""
    async with get_engine().begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _key(name)})
        yield


async def gate(name: str, interval: float) -> None:
    """Wait for this caller's turn at `name`: a service that allows one request every
    `interval` seconds. Each caller is given the next free moment by the database (and it's
    taken), then sleeps until it. No interval: no waiting, and the database isn't asked."""
    if interval <= 0:
        return
    async with get_sessionmaker()() as db:
        wait = await db.scalar(
            text(
                """
                INSERT INTO rate_gates (name, next_at)
                VALUES (:name, clock_timestamp() + make_interval(secs => :interval))
                ON CONFLICT (name) DO UPDATE
                SET next_at = greatest(rate_gates.next_at, clock_timestamp())
                              + make_interval(secs => :interval)
                RETURNING extract(epoch FROM next_at - make_interval(secs => :interval)
                                  - clock_timestamp())
                """
            ),
            {"name": name, "interval": interval},
        )
        await db.commit()
    if wait is not None and wait > 0:
        await asyncio.sleep(float(wait))


_leading: dict[str, AsyncConnection] = {}


async def leading(name: str) -> bool:
    """Whether this process is `name`'s one: the first to ask is, until it stops (its
    connection holds the claim; the others are told no). Asked again, the answer stays."""
    if name in _leading:
        return True
    conn = await get_engine().connect()
    won = await conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": _key(name)})
    await conn.commit()  # (the claim is the connection's, not this transaction's)
    if not won:
        await conn.close()
        return False
    _leading[name] = conn  # (kept open: closing it gives the claim up)
    return True


async def stop_leading() -> None:
    """Give up what this process leads (as it stops)."""
    for name, conn in _leading.items():
        # (Unlocked by hand: closing only hands the connection back, still holding it.)
        await conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _key(name)})
        await conn.commit()
        await conn.close()
    _leading.clear()
