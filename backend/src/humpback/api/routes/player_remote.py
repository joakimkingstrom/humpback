"""Remote control between a person's players (humpback.player.commands): which of them there
are, telling one what to do, and the line each keeps open, down which it hears what it's told,
what the others are doing and the answers to what it asked. Also carrying on from another
player (`take-over`), which tells that one to pause, then stop.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
from collections.abc import AsyncIterator, Iterable
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_plays
from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas.player import (
    PLAYER_ID,
    CommandAnswerOut,
    PlayerCommandDoneIn,
    PlayerCommandIn,
    PlayerCommandOut,
    PlayerOut,
    TakeOverIn,
)
from humpback.db import get_sessionmaker
from humpback.db.models import Album, Artist, NowPlaying, PlayerCommand, Track
from humpback.db.models.base import utcnow
from humpback.player import commands
from humpback.server_stats import playing as now_playing

router = APIRouter(prefix="/api/libraries/{library_id}/player", tags=["player"])

LINE_FOR_S = 600.0  # a line is closed after this long, and the player opens another
STILL_HERE_S = 20.0  # something down the line at least this often, so proxies keep it open
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
PlayerHeader = Annotated[str, Header(pattern=PLAYER_ID)]


def player_name(request: Request) -> str | None:
    """What the player is, for people to read (humpback.own_plays.player_of)."""
    return own_plays.player_of(
        request.headers.get("user-agent"), request.headers.get("x-humpback-device")
    )


def command_out(row: PlayerCommand) -> PlayerCommandOut:
    args = row.args or {}
    return PlayerCommandOut(
        id=row.id,
        command=row.command,
        by=row.by_client,
        by_player=row.by_player,
        take_over=row.take_over,
        **{k: args.get(k) for k in PlayerCommandOut.model_fields if k in args},
    )


def _answer_out(row: PlayerCommand) -> CommandAnswerOut:
    return CommandAnswerOut(
        id=row.id,
        player=row.player,
        command=row.command,
        failed=row.failed,
    )


async def _players_out(
    db: AsyncSession, rows: Iterable[NowPlaying], library_id: int, now: dt.datetime
) -> list[PlayerOut]:
    rows = list(rows)
    keys = {r.item_key for r in rows if r.item_key is not None}
    tracks: dict[int, tuple[Track, Album | None, str | None]] = {}
    if keys:
        found = await db.execute(
            select(Track, Album, Artist.title)
            .outerjoin(
                Album,
                and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Track.library_id,
                    Artist.item_key == Track.artist_item_key,
                ),
            )
            .where(Track.library_id == library_id, Track.item_key.in_(keys))
        )
        tracks = {t.item_key: (t, album, artist) for t, album, artist in found.all()}
    out: list[PlayerOut] = []
    for row in rows:
        track, album, artist = tracks.get(row.item_key or -1, (None, None, None))
        kind = row.kind if row.kind in ("browser", "desktop", "phone") else "browser"
        out.append(
            PlayerOut(
                player=row.player,
                client=row.client,
                kind=kind,
                there=now_playing.there(row, now),
                state=row.state,
                playing=row.state in ("playing", "buffering") and now_playing.still(row, now),
                can_start=row.can_start is not False,
                volume=row.volume,
                muted=row.muted,
                queue_id=row.queue_id,
                queue_version=row.queue_version,
                item_id=row.item_id,
                item_key=track.item_key if track else None,
                title=track.title if track else None,
                artist=(track.original_title or artist) if track else None,
                album=album.title if album else None,
                thumb=((album.thumb if album else None) or track.thumb) if track else None,
                position_ms=now_playing.left_at(row, now) if track else 0,
                duration_ms=(row.duration_ms or track.duration_ms) if track else None,
                reported_at=row.reported_at,
            )
        )
    return out


@router.get("/players", response_model=list[PlayerOut])
async def players(
    library_id: int,
    db: DbDep,
    user: UserDep,
    x_humpback_player: Annotated[str | None, Header(pattern=PLAYER_ID)] = None,
) -> list[PlayerOut]:
    """Your other players of this library, the open ones first: those you can tell what to do
    (`there`), and those that played lately (kept a day). The line (GET …/player/line) says
    as they change."""
    conn = await get_connection(db, user, library_id)
    rows = await now_playing.players(db, user.id, conn.library_id)
    mine = [r for r in rows if r.player != x_humpback_player]
    return await _players_out(db, mine, conn.library_id, utcnow())


@router.post("/players/{player}/commands", response_model=PlayerCommandOut)
async def send_command(
    library_id: int,
    player: str,
    body: PlayerCommandIn,
    db: DbDep,
    user: UserDep,
    request: Request,
    x_humpback_player: Annotated[str | None, Header(pattern=PLAYER_ID)] = None,
) -> PlayerCommandOut:
    """Tell another of your players what to do (remote control): it hears at once on its line,
    and its answer comes down yours (an `answer` event). Only a player that's open (`there`)
    can be told; quick presses of the same kind make one command, the last."""
    conn = await get_connection(db, user, library_id)
    if player == x_humpback_player:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That's this player.")
    row = await db.get(NowPlaying, (user.id, player))
    if row is None or row.library_id != conn.library_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such player.")
    if not now_playing.there(row):
        raise HTTPException(status.HTTP_409_CONFLICT, "That player isn't open.")
    sent = await commands.send(
        db,
        user.id,
        player,
        body.command,
        args=body.args(),
        by=x_humpback_player,
        by_client=player_name(request),
    )
    out = command_out(sent)
    await db.commit()
    return out


@router.post("/take-over", status_code=status.HTTP_204_NO_CONTENT)
async def take_over(
    library_id: int,
    body: TakeOverIn,
    db: DbDep,
    user: UserDep,
    request: Request,
    x_humpback_player: PlayerHeader,
) -> None:
    """This player carries on from another of yours (one from GET …/player/elsewhere): that
    one pauses at once, and stops (lets the queue go) once this one plays."""
    await get_connection(db, user, library_id)
    if body.player == x_humpback_player:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That's this player.")
    await commands.take_over(db, user.id, x_humpback_player, body.player, player_name(request))
    await db.commit()


@router.post("/commands/{command_id}/done", status_code=status.HTTP_204_NO_CONTENT)
async def player_command_done(
    library_id: int,
    command_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    request: Request,
    x_humpback_player: PlayerHeader,
    body: PlayerCommandDoneIn | None = None,
) -> None:
    """This player has done what it was told (or couldn't: `failed`): it isn't told it again,
    and the player that asked hears, with what this one's doing now (`timeline`)."""
    conn = await get_connection(db, user, library_id)
    body = body or PlayerCommandDoneIn()
    row = await commands.done(db, user.id, x_humpback_player, command_id, body.failed)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such command for this player.")
    if (t := body.timeline) is not None:
        await now_playing.told(
            db,
            settings,
            user.id,
            x_humpback_player,
            conn.library_id,
            item_key=t.item_key,
            state=t.state,
            position_ms=t.time_ms,
            duration_ms=t.duration_ms,
            queue_id=t.queue_id,
            item_id=t.item_id,
            remote=now_playing.Remote(
                volume=t.volume,
                muted=t.muted,
                can_start=t.can_start,
                queue_version=t.queue_version,
            ),
        )
        await commands.changed(db, user.id)
    await db.commit()


def _shown(out: PlayerOut) -> str:
    """What a player event says, but for the place counted on (which changes every look)."""
    return out.model_dump_json(exclude={"position_ms"})


@router.get(
    "/line",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events."}},
)
async def player_line(
    library_id: int,
    db: DbDep,
    user: UserDep,
    request: Request,
    x_humpback_player: PlayerHeader,
    can_start: Annotated[
        bool | None,
        Query(
            description="Whether this player can start sound without a click (a browser tab "
            "nobody has clicked can't): kept for it, as its timelines' `can_start` is. A tab "
            "opens another line once someone clicks in it."
        ),
    ] = None,
) -> StreamingResponse:
    """This player's line (server-sent events), open while it is: what makes it one the
    others can choose. Down it come `command` events (a PlayerCommandOut: what it's told, the
    ones not done yet first), `player` events (a PlayerOut: another of your players, each at
    first and again as it changes: what it plays, its volume, whether it's open), `answer`
    events (a CommandAnswerOut: a command this player sent has been done) and `rated` events
    (`{"item_key": …, "user_rating": …}`, 0 to 10 or null: you rated a track, here or on
    another of your players or pages). Closed after ten
    minutes: the player opens another."""
    conn = await get_connection(db, user, library_id)
    user_id, library, me = user.id, conn.library_id, x_humpback_player
    client = player_name(request)
    kind = own_plays.kind_of(request.headers.get("user-agent"))
    # (The line holds no database connection: each look takes one for a moment.)
    await db.close()
    sessions = get_sessionmaker()

    async def seen(opening: bool) -> None:
        async with sessions() as s:
            await now_playing.line_open(
                s, user_id, me, library, client, kind, can_start if opening else None
            )
            if opening:
                await commands.changed(s, user_id)
            await s.commit()

    async def lines() -> AsyncIterator[str]:
        sent: set[int] = set()
        shown: dict[str, str] = {}
        since = utcnow()
        until = time.monotonic() + LINE_FOR_S
        async with commands.hub.line(user_id, me) as woken:
            await seen(opening=True)
            try:
                yield "retry: 3000\n\n"
                # (Seen, and something sent, on a clock of their own: the others' timelines
                # wake the line more often than this while they play, every 15 seconds.)
                still_at = time.monotonic() + STILL_HERE_S
                while time.monotonic() < until:
                    woken.clear()
                    now = utcnow()
                    async with sessions() as s:
                        told = await commands.waiting(s, user_id, me, now)
                        answers = await commands.answered(s, user_id, me, since)
                        rows = await now_playing.players(s, user_id, library)
                        others = await _players_out(
                            s, (r for r in rows if r.player != me), library, now
                        )
                    for row in told:
                        if row.id not in sent:
                            sent.add(row.id)
                            data = command_out(row).model_dump_json()
                            yield f"id: {row.id}\nevent: command\ndata: {data}\n\n"
                    for answer in answers:
                        if answer.done_at is not None:
                            since = max(since, answer.done_at)
                        yield f"event: answer\ndata: {_answer_out(answer).model_dump_json()}\n\n"
                    for rating in commands.hub.ratings(woken):
                        yield f"event: rated\ndata: {json.dumps(rating)}\n\n"
                    for out in others:
                        if shown.get(out.player) != (key := _shown(out)):
                            shown[out.player] = key
                            yield f"event: player\ndata: {out.model_dump_json()}\n\n"
                    if (wait := still_at - time.monotonic()) > 0:
                        try:
                            await asyncio.wait_for(woken.wait(), wait)
                        except TimeoutError:
                            pass
                    if time.monotonic() >= still_at:
                        still_at = time.monotonic() + STILL_HERE_S
                        await seen(opening=False)
                        yield ": still here\n\n"
            finally:
                if commands.hub.open_here(user_id, me) <= 1:
                    async with sessions() as s:
                        await now_playing.line_closed(s, user_id, me)
                        await commands.changed(s, user_id)
                        await s.commit()

    return StreamingResponse(lines(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get(
    "/commands",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events."}},
)
async def player_commands(
    library_id: int,
    db: DbDep,
    user: UserDep,
    x_humpback_player: PlayerHeader,
) -> StreamingResponse:
    """A line open to this player down which it's told what to do (server-sent events): each
    a `command` event, its data a PlayerCommandOut. Kept while the players move to GET
    …/player/line, which says this and more."""
    await get_connection(db, user, library_id)
    user_id = user.id
    await db.close()

    async def lines() -> AsyncIterator[str]:
        sent: set[int] = set()
        until = time.monotonic() + LINE_FOR_S
        async with commands.hub.line(user_id, x_humpback_player) as woken:
            yield "retry: 3000\n\n"
            while time.monotonic() < until:
                woken.clear()
                async with get_sessionmaker()() as s:
                    told = await commands.waiting(s, user_id, x_humpback_player)
                for row in told:
                    if row.id in sent:
                        continue
                    sent.add(row.id)
                    data = command_out(row).model_dump_json()
                    yield f"id: {row.id}\nevent: command\ndata: {data}\n\n"
                try:
                    await asyncio.wait_for(woken.wait(), STILL_HERE_S)
                except TimeoutError:
                    yield ": still here\n\n"

    return StreamingResponse(lines(), media_type="text/event-stream", headers=SSE_HEADERS)
