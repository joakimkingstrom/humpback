"""Telling one of a person's players what to do, from another of theirs: for now, to pause and
then stop when another carries on from it (`take_over`); in time, remote control.

A command is a row (PlayerCommand). The player hears of it at once on its open line (the route
GET …/player/commands, server-sent events), woken through Postgres (NOTIFY on CHANNEL) whichever
web process the line is open in (WEB_WORKERS); without a line open, in the answer to its next
timeline. It says when it's done one (`done`), and is told it again until then, for as long as
the command counts (FRESH).

A take-over: the new player says which it carried on from (`take_over`), which is told to pause
at once. Once the new one plays (its timeline, `played`), the old one is told to stop: it lets
the queue go. Should the new one not get going, the old one is only paused.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import logging
from collections.abc import AsyncIterator
from typing import Literal

import psycopg
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import PlayerCommand
from humpback.db.models.base import utcnow

log = logging.getLogger(__name__)

Command = Literal["pause", "stop"]

CHANNEL = "humpback_player_commands"
FRESH = dt.timedelta(minutes=2)  # not done by then: dropped, the moment's passed
FOLLOW_WITHIN = dt.timedelta(minutes=5)  # a take-over's stop: if the new one plays by then
KEPT = dt.timedelta(days=1)


async def send(
    db: AsyncSession,
    user_id: int,
    player: str,
    command: Command,
    *,
    by: str | None = None,
    by_client: str | None = None,
    take_over: bool = False,
) -> PlayerCommand:
    """Tell `player` to do `command`: it hears once the transaction is committed."""
    await db.execute(delete(PlayerCommand).where(PlayerCommand.made_at < utcnow() - KEPT))
    row = PlayerCommand(
        user_id=user_id,
        player=player,
        command=command,
        by_player=by,
        by_client=by_client,
        take_over=take_over,
        made_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    payload = json.dumps({"user": user_id, "player": player})
    await db.execute(select(func.pg_notify(CHANNEL, payload)))
    return row


async def waiting(
    db: AsyncSession, user_id: int, player: str, now: dt.datetime | None = None
) -> list[PlayerCommand]:
    """What `player` has been told and hasn't done yet, the oldest first."""
    rows = await db.scalars(
        select(PlayerCommand)
        .where(
            PlayerCommand.user_id == user_id,
            PlayerCommand.player == player,
            PlayerCommand.done_at.is_(None),
            PlayerCommand.made_at >= (now or utcnow()) - FRESH,
        )
        .order_by(PlayerCommand.id)
    )
    return list(rows)


async def done(db: AsyncSession, user_id: int, player: str, command_id: int) -> bool:
    """`player` has done what it was told: it isn't told it again. False: no such command."""
    row = await db.get(PlayerCommand, command_id)
    if row is None or row.user_id != user_id or row.player != player:
        return False
    if row.done_at is None:
        row.done_at = utcnow()
    return True


async def take_over(
    db: AsyncSession, user_id: int, player: str, from_player: str, client: str | None
) -> PlayerCommand:
    """`player` carries on from `from_player`: that one pauses now, and stops once this one
    plays (`played`)."""
    return await send(
        db, user_id, from_player, "pause", by=player, by_client=client, take_over=True
    )


async def played(db: AsyncSession, user_id: int, player: str) -> None:
    """`player` plays: each it carried on from lately (and hasn't been told to stop since) is
    told to stop now."""
    now = utcnow()
    rows = await db.scalars(
        select(PlayerCommand).where(
            PlayerCommand.user_id == user_id,
            PlayerCommand.by_player == player,
            PlayerCommand.take_over.is_(True),
            PlayerCommand.followed_at.is_(None),
            PlayerCommand.made_at >= now - FOLLOW_WITHIN,
        )
    )
    for row in list(rows):
        row.followed_at = now
        await send(db, user_id, row.player, "stop", by=player, by_client=row.by_client)


# --- the open lines: woken through Postgres --------------------------------------------------


class Hub:
    """The open lines in this process, and the one Postgres connection that listens for them:
    started with the first line, and kept (one connection) for as long as the process runs."""

    RETRY_S = 5.0

    def __init__(self, conninfo: str | None = None) -> None:
        self._conninfo = conninfo
        self._lines: dict[tuple[int, str], set[asyncio.Event]] = {}
        self._task: asyncio.Task[None] | None = None
        self.listening = asyncio.Event()

    @contextlib.asynccontextmanager
    async def line(self, user_id: int, player: str) -> AsyncIterator[asyncio.Event]:
        """A line open for `player`: the event is set when it's been told something (and when
        the listening starts again after a break, in case it was told meanwhile)."""
        woken = asyncio.Event()
        key = (user_id, player)
        self._lines.setdefault(key, set()).add(woken)
        self._start()
        try:
            yield woken
        finally:
            lines = self._lines.get(key)
            if lines is not None:
                lines.discard(woken)
                if not lines:
                    del self._lines[key]

    def wake(self, user_id: int, player: str) -> None:
        for woken in self._lines.get((user_id, player), ()):
            woken.set()

    def _wake_all(self) -> None:
        for lines in self._lines.values():
            for woken in lines:
                woken.set()

    def _start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._listen())

    async def _listen(self) -> None:
        while True:
            try:
                conninfo = self._conninfo
                if conninfo is None:
                    from humpback.config import get_settings

                    conninfo = get_settings().libpq_url
                async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self.listening.set()
                    # (What was said while nothing listened: each line looks again.)
                    self._wake_all()
                    async for note in conn.notifies():
                        try:
                            said = json.loads(note.payload)
                            self.wake(int(said["user"]), str(said["player"]))
                        except ValueError, KeyError, TypeError:
                            continue
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("Not listening for player commands; trying again", exc_info=True)
            self.listening.clear()
            await asyncio.sleep(self.RETRY_S)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        self.listening.clear()


hub = Hub()
