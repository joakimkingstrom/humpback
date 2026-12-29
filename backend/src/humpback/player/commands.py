"""Telling one of a person's players what to do, from another of theirs (remote control), or
from a script with a token: play, pause, stop, next, previous, a place in the track, the
volume, an item of its queue, that its queue changed, or to carry on a queue from a place.

A command is a row (PlayerCommand). The player hears of it at once on its open line (GET
…/player/line, server-sent events), woken through Postgres (NOTIFY on
CHANNEL) whichever web process the line is open in (WEB_WORKERS); without a line open, in the
answer to its next timeline. It says when it's done one (`done`), with what it's doing then,
or why it couldn't ("needs a click": a browser tab nobody has clicked can't start sound), and
is told it again until then, for as long as the command counts (`fresh_for`): a play that
comes a minute late would be a surprise. Quick presses of the same kind make one command, the
last (MERGED), so a slow player doesn't replay every step of a volume slider.

The same NOTIFY carries a player's changes to the person's other lines (`changed`): what it
plays, where, its volume, and whether its line is open (`line_seen_at`: what makes a player
one you can choose). And a track's rating, as it's given or undone (`rated`): every line of the
person's hears it, so each player's stars follow, and its remote's for the one it controls. A
line that's down meanwhile misses it (its queue says, the next time it's read).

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
from typing import Any, Literal, get_args

import psycopg
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import PlayerCommand
from humpback.db.models.base import utcnow

log = logging.getLogger(__name__)

Command = Literal[
    "play", "pause", "stop", "next", "previous", "seek", "volume", "jump", "queue", "carry_on"
]
COMMANDS: frozenset[str] = frozenset(get_args(Command))

CHANNEL = "humpback_player_commands"
FRESH = dt.timedelta(minutes=2)  # the longest any command counts: a take-over's pause, a stop
MOVE_FRESH = dt.timedelta(seconds=10)  # play, pause, next, previous, seek, volume, jump
QUEUE_FRESH = dt.timedelta(seconds=30)  # the queue changed; carry on from here
MOVES = frozenset({"play", "pause", "next", "previous", "seek", "volume", "jump"})
# A new command of a kind replaces those of these kinds not done yet (a stop never does).
MERGED: dict[str, frozenset[str]] = {
    "play": frozenset({"play", "pause"}),
    "pause": frozenset({"play", "pause"}),
    "seek": frozenset({"seek"}),
    "volume": frozenset({"volume"}),
    "queue": frozenset({"queue"}),
}
REPLACED = "replaced"  # `failed` of a command a newer one took the place of
FOLLOW_WITHIN = dt.timedelta(minutes=5)  # a take-over's stop: if the new one plays by then
KEPT = dt.timedelta(days=1)


def fresh_for(command: str, take_over: bool = False) -> dt.timedelta:
    """How long a command counts: not done by then, it's dropped (the moment's passed)."""
    if command == "stop" or take_over:
        return FRESH
    if command in MOVES:
        return MOVE_FRESH
    return QUEUE_FRESH


async def _notify(db: AsyncSession, user_id: int, player: str | None, **said: Any) -> None:
    """Wakes the lines of `player` (None: every line of the person's) once committed."""
    payload = json.dumps({"user": user_id, "player": player, **said})
    await db.execute(select(func.pg_notify(CHANNEL, payload)))


async def changed(db: AsyncSession, user_id: int) -> None:
    """One of the person's players changed (what it plays, its volume, its line): each of
    their lines looks again, once the transaction is committed."""
    await _notify(db, user_id, None)


async def wake(db: AsyncSession, user_id: int, player: str) -> None:
    """One line of the person's looks again, once the transaction is committed."""
    await _notify(db, user_id, player)


async def rated(db: AsyncSession, user_id: int, item_key: int, rating: float | None) -> None:
    """The person rated a track (None: no rating now): each of their lines says so, once the
    transaction is committed."""
    await _notify(db, user_id, None, rated={"item_key": item_key, "user_rating": rating})


async def send(
    db: AsyncSession,
    user_id: int,
    player: str,
    command: Command,
    *,
    args: dict[str, Any] | None = None,
    by: str | None = None,
    by_client: str | None = None,
    take_over: bool = False,
) -> PlayerCommand:
    """Tell `player` to do `command`: it hears once the transaction is committed. One of a
    kind that merges takes the place of those not done yet."""
    now = utcnow()
    await db.execute(delete(PlayerCommand).where(PlayerCommand.made_at < now - KEPT))
    if command in MERGED and not take_over:
        await db.execute(
            update(PlayerCommand)
            .where(
                PlayerCommand.user_id == user_id,
                PlayerCommand.player == player,
                PlayerCommand.done_at.is_(None),
                PlayerCommand.take_over.is_(False),
                PlayerCommand.command.in_(MERGED[command]),
            )
            .values(done_at=now, failed=REPLACED)
        )
    row = PlayerCommand(
        user_id=user_id,
        player=player,
        command=command,
        args=args or {},
        by_player=by,
        by_client=by_client,
        take_over=take_over,
        made_at=now,
    )
    db.add(row)
    await db.flush()
    await _notify(db, user_id, player)
    return row


async def waiting(
    db: AsyncSession, user_id: int, player: str, now: dt.datetime | None = None
) -> list[PlayerCommand]:
    """What `player` has been told and hasn't done yet, while it counts, the oldest first."""
    now = now or utcnow()
    rows = await db.scalars(
        select(PlayerCommand)
        .where(
            PlayerCommand.user_id == user_id,
            PlayerCommand.player == player,
            PlayerCommand.done_at.is_(None),
            PlayerCommand.made_at >= now - FRESH,
        )
        .order_by(PlayerCommand.id)
    )
    return [r for r in rows if r.made_at >= now - fresh_for(r.command, r.take_over)]


async def done(
    db: AsyncSession, user_id: int, player: str, command_id: int, failed: str | None = None
) -> PlayerCommand | None:
    """`player` has done what it was told (or couldn't: `failed`): it isn't told it again, and
    the player that asked hears. None: no such command for this player."""
    row = await db.get(PlayerCommand, command_id)
    if row is None or row.user_id != user_id or row.player != player:
        return None
    if row.done_at is None:
        row.done_at = utcnow()
        row.failed = failed
        if row.by_player is not None:
            await _notify(db, user_id, row.by_player)
    return row


async def answered(
    db: AsyncSession, user_id: int, by: str, since: dt.datetime
) -> list[PlayerCommand]:
    """What `by` asked of others that's been done (or couldn't be) since `since`, the oldest
    first: for its line. Those a newer one took the place of are left out."""
    rows = await db.scalars(
        select(PlayerCommand)
        .where(
            PlayerCommand.user_id == user_id,
            PlayerCommand.by_player == by,
            PlayerCommand.done_at > since,
            PlayerCommand.failed.is_distinct_from(REPLACED),
        )
        .order_by(PlayerCommand.done_at)
    )
    return list(rows)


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
        # (Ratings heard for each line, still to be said down it.)
        self._rated: dict[asyncio.Event, list[dict[str, Any]]] = {}
        self._task: asyncio.Task[None] | None = None
        self.listening = asyncio.Event()

    @contextlib.asynccontextmanager
    async def line(self, user_id: int, player: str) -> AsyncIterator[asyncio.Event]:
        """A line open for `player`: the event is set when it's been told something, when another
        of the person's players changed or answered it (and when the listening starts again
        after a break, in case of something meanwhile)."""
        woken = asyncio.Event()
        key = (user_id, player)
        self._lines.setdefault(key, set()).add(woken)
        self._rated[woken] = []
        self._start()
        try:
            yield woken
        finally:
            self._rated.pop(woken, None)
            lines = self._lines.get(key)
            if lines is not None:
                lines.discard(woken)
                if not lines:
                    del self._lines[key]

    def wake(self, user_id: int, player: str | None) -> None:
        """Wakes `player`'s lines; None: every line of the person's."""
        for (user, line_player), lines in self._lines.items():
            if user == user_id and (player is None or line_player == player):
                for woken in lines:
                    woken.set()

    def heard_rated(self, user_id: int, rating: dict[str, Any]) -> None:
        """A track the person rated: kept for each of their lines to say, which are woken."""
        for (user, _), lines in self._lines.items():
            if user == user_id:
                for woken in lines:
                    self._rated.setdefault(woken, []).append(rating)
                    woken.set()

    def ratings(self, woken: asyncio.Event) -> list[dict[str, Any]]:
        """The ratings a line has heard since it last asked (`woken`: the line's)."""
        heard = self._rated.get(woken) or []
        self._rated[woken] = []
        return heard

    def open_here(self, user_id: int, player: str) -> int:
        """How many lines `player` has open in this process."""
        return len(self._lines.get((user_id, player), ()))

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
                            player = said.get("player")
                            if isinstance(rating := said.get("rated"), dict):
                                self.heard_rated(int(said["user"]), rating)
                            self.wake(int(said["user"]), None if player is None else str(player))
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
