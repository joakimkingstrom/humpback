"""Broadcasts (humpback.broadcasts): starting, changing and stopping yours, and the routes a
listener's page uses without signing in: its line, and the playing track's sound, cover, curve,
lyrics, what's written about it, and asking for tracks (humpback.broadcasts)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from typing import Annotated, Any, get_args

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import Response as RawResponse
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import broadcasts, musicbrainz, sharing
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, StreamHttpDep, UserDep
from humpback.api.middleware import RateLimiter
from humpback.api.ratelimit import _client_key, rate_limit
from humpback.api.routes.libraries import connection_client, get_connection, playing_client
from humpback.api.routes.library.parts import _tags_for, about_for
from humpback.api.routes.player import lyrics_out, stream_converted, stream_file, track_lyrics
from humpback.api.routes.player_remote import SSE_HEADERS
from humpback.api.routes.sharing import PUBLIC
from humpback.api.schemas import (
    AboutTextOut,
    BroadcastAddedOut,
    BroadcastChange,
    BroadcastIn,
    BroadcastOut,
    BroadcastRequestOut,
    Can,
    LevelsOut,
    LyricsOut,
    OnAirAbout,
    OnAirAsk,
    OnAirFound,
    OnAirMember,
    OnAirOut,
    OnAirRequest,
    OnAirTrack,
    OnAirVote,
)
from humpback.api.schemas.broadcasts import AnyKey, PlainText
from humpback.api.schemas.player import PLAYER_ID
from humpback.artist_countries import ArtistKey, artist_country
from humpback.artist_flags import flag_of
from humpback.config import Settings
from humpback.db import get_sessionmaker, release
from humpback.db.models import (
    Artist,
    BandMembers,
    Broadcast,
    Library,
    LibraryConnection,
    NowPlaying,
    SimilarArtist,
    User,
)
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError
from humpback.library.queries import visible
from humpback.player import commands, transcode
from humpback.security.crypto import DecryptionError, TokenCipher
from humpback.server_stats.playing import metered
from humpback.sync.parse import normalise_artist

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/libraries/{library_id}/broadcast", tags=["broadcasts"])
public_router = APIRouter(
    prefix="/api/broadcast",
    tags=["broadcasts"],
    dependencies=[rate_limit("broadcast-public", limit=600, window=60)],
)

LINE_FOR_S = 600.0  # a line is closed after this long, and the page opens another
STILL_HERE_S = 20.0  # looked again, seen and something sent, at least this often
OUT_OF_STEP_MS = 1500  # the place moved by more than this: said again (a seek)
MOST_LINES = 200  # one broadcast's lines in this process, those waiting for a place included
SAVE_EVERY = 1_000_000  # bytes
# What one address may take, however many listeners it says it is: as much as a full room would
# (in lossless, looking ahead and back) in this long, in SAVE_EVERYs.
TAKE_S = 600
EACH_TAKES = 300

_lines: Counter[int] = Counter()
_here: Counter[str] = Counter()  # each listener's lines (a new one opens before an old one's gone)

GONE = "This broadcast has ended"


# --- yours ----------------------------------------------------------------------------------


async def _allowed(db: AsyncSession, settings: Settings) -> bool:
    on = await sharing.get_settings(db)
    return on.broadcasts and bool(sharing.link_addresses(settings))


async def _out(
    db: AsyncSession, settings: Settings, cipher: TokenCipher, cast: Broadcast, library_id: int
) -> BroadcastOut:
    links = sharing.link_addresses(settings)
    chosen = (await sharing.get_settings(db)).address
    try:
        token = sharing.open_token(cipher, cast.token_enc)
    except DecryptionError:  # (sealed with another APP_SECRET_KEY: stop it and start another)
        token = ""
    row = await db.get(NowPlaying, (cast.user_id, cast.player))
    conn = await db.get(LibraryConnection, cast.connection_id)
    waiting = await broadcasts.waiting(db, cast.id) if cast.can == "request" else []
    air = await broadcasts.on_air(db, cast, library_id)
    theirs = (
        await broadcasts.added(db, cast, air.queue_id, air.items[air.at + 1 :])
        if cast.can == "add"
        else []
    )
    keys = {w.item_key for w in waiting} | {k for _, k in theirs}
    found = await broadcasts.shown(db, cast, conn, keys) if conn else {}
    return BroadcastOut(
        token=token,
        address=chosen if chosen in links else (links[0] if links else None),
        player=cast.player,
        client=row.client if row else None,
        on_air=air.state != "off",
        listeners=await broadcasts.listeners(db, cast.id),
        show_queue=cast.show_queue,
        most=cast.most,
        quality=await _quality(db, cast),
        can=_can(cast),
        from_playlist=cast.from_playlist,
        auto_add=cast.auto_add,
        requests_open=cast.requests_open,
        requests=[
            BroadcastRequestOut(
                id=w.id,
                item_key=w.item_key,
                title=s.track.title,
                artist=s.artist,
                album=s.album.title if s.album else None,
                thumb=(s.album.thumb if s.album else None) or s.track.thumb,
                by=w.name,
                votes=w.votes,
            )
            for w in waiting
            if (s := found.get(w.item_key)) is not None
        ],
        added=[
            BroadcastAddedOut(
                item_id=row.item_id,
                item_key=key,
                title=s.track.title,
                artist=s.artist,
                album=s.album.title if s.album else None,
                thumb=(s.album.thumb if s.album else None) or s.track.thumb,
                by=row.name,
            )
            for row, key in theirs
            if (s := found.get(key)) is not None
        ],
        started_at=cast.started_at,
        expires_at=cast.expires_at,
    )


def _can(cast: Broadcast) -> Can:
    return "request" if cast.can == "request" else "add" if cast.can == "add" else "listen"


async def _quality(db: AsyncSession, cast: Broadcast) -> transcode.Quality:
    """The most listeners are sent: the broadcaster's choice, or the admin's when it's lower."""
    chosen = cast.quality if cast.quality in get_args(transcode.Quality) else "original"
    return transcode.lower(chosen, (await sharing.get_settings(db)).quality)  # type: ignore[arg-type]


async def _my_player(db: AsyncSession, user: User, library_id: int, player: str) -> str:
    """One of the person's players of this library, as it's said itself."""
    row = await db.get(NowPlaying, (user.id, player))
    if row is None or row.library_id != library_id or row.subsonic:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such player.")
    return player


@router.get("", response_model=BroadcastOut | None)
async def get_broadcast(
    library_id: int, db: DbDep, user: UserDep, settings: SettingsDep, cipher: CipherDep
) -> BroadcastOut | None:
    """Your broadcast, if one's on (from any of your players)."""
    conn = await get_connection(db, user, library_id)
    cast = await broadcasts.of(db, user.id)
    if cast is None or cast.connection_id != conn.id:
        return None
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.post("", response_model=BroadcastOut, status_code=status.HTTP_201_CREATED)
async def start_broadcast(
    library_id: int,
    body: BroadcastIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> BroadcastOut:
    """Broadcast what a player of yours plays, at a new link. One at a time: another of yours
    ends."""
    if not await _allowed(db, settings):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Broadcasts are off")
    conn = await get_connection(db, user, library_id)
    if await db.scalar(select(Library.kind).where(Library.id == conn.library_id)) != "own":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only Humpback's own libraries can be broadcast"
        )
    player = await _my_player(db, user, conn.library_id, body.player or x_humpback_player)
    await broadcasts.end(db, user.id)
    token = sharing.new_token()
    now = utcnow()
    cast = Broadcast(
        token_hash=sharing.token_hash(token),
        token_enc=sharing.seal_token(cipher, token),
        user_id=user.id,
        connection_id=conn.id,
        player=player,
        show_queue=body.show_queue,
        most=body.most,
        quality=body.quality,
        can=body.can,
        auto_add=body.auto_add,
        started_at=now,
        expires_at=None if body.lasts == "stop" else now + dt.timedelta(days=int(body.lasts)),
    )
    if body.from_playlist is not None:
        cast.from_playlist = await _my_playlist(db, cast, conn, body.from_playlist)
    db.add(cast)
    await commands.changed(db, user.id)
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


async def _my_playlist(db: AsyncSession, cast: Broadcast, conn: LibraryConnection, key: int) -> int:
    if await broadcasts.playlist_of(db, cast, conn.library_id, key) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such playlist.")
    return key


async def _mine(db: AsyncSession, user: User, conn: LibraryConnection) -> Broadcast:
    cast = await broadcasts.of(db, user.id)
    if cast is None or cast.connection_id != conn.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You aren't broadcasting")
    return cast


@router.patch("", response_model=BroadcastOut)
async def change_broadcast(
    library_id: int,
    body: BroadcastChange,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """Change what listeners see and can do, how many there's room for (fewer: nobody's sent
    away), or which player of yours it follows."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    if body.show_queue is not None:
        cast.show_queue = body.show_queue
    if body.most is not None:
        cast.most = body.most
    if body.player is not None:
        cast.player = await _my_player(db, user, conn.library_id, body.player)
    if body.quality is not None:
        cast.quality = body.quality
    if body.can is not None:
        cast.can = body.can
    if body.from_playlist is not None:
        key = body.from_playlist
        cast.from_playlist = await _my_playlist(db, cast, conn, key) if key else None
    if body.auto_add is not None:
        cast.auto_add = body.auto_add
    if body.requests_open is not None:
        cast.requests_open = body.requests_open
    await commands.changed(db, user.id)
    await db.commit()
    await _top_request(db, cast, conn)
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def stop_broadcast(library_id: int, db: DbDep, user: UserDep) -> Response:
    """Stop broadcasting: the link stops working at once."""
    await get_connection(db, user, library_id)
    await broadcasts.end(db, user.id)
    await commands.changed(db, user.id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _top_request(db: AsyncSession, cast: Broadcast, conn: LibraryConnection) -> None:
    """The request with the most votes goes in by itself, when that's on and there's room.
    (What it follows from is saved: it's no error of theirs if this can't be done.)"""
    try:
        await broadcasts.top_request(db, cast, conn.library_id)
        await db.commit()
    except Exception:
        log.exception("The top request of broadcast %s couldn't be added", cast.id)
        await db.rollback()
        await db.refresh(cast)
        await db.refresh(conn)


@router.post("/requests/{request_id}/add", response_model=BroadcastOut)
async def add_broadcast_request(
    library_id: int,
    request_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """Put a listener's request in the queue on air: at the end, or with a radio playing, after
    the tracks you've lined up yourself."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    if not await broadcasts.take(db, cast, conn.library_id, request_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Play something first, then add requests.")
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.delete("/requests/{request_id}", response_model=BroadcastOut)
async def remove_broadcast_request(
    library_id: int,
    request_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """Take a listener's request away."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    await broadcasts.turn_down(db, cast, request_id)
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.post("/requests/{request_id}/block", response_model=BroadcastOut)
async def block_broadcast_requester(
    library_id: int,
    request_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """No more requests or votes on this broadcast from whoever made this request: theirs
    go. They can still listen."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    await broadcasts.block(db, cast, request_id)
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.delete("/added/{item_id}", response_model=BroadcastOut)
async def remove_broadcast_added(
    library_id: int,
    item_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """Take a track a listener added out of the queue, if it hasn't played yet."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    await broadcasts.take_back(db, cast, conn.library_id, item_id)
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


@router.post("/added/{item_id}/block", response_model=BroadcastOut)
async def block_broadcast_adder(
    library_id: int,
    item_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BroadcastOut:
    """Take no more tracks from whoever added this one: theirs that haven't played go. They
    can still listen."""
    conn = await get_connection(db, user, library_id)
    cast = await _mine(db, user, conn)
    await broadcasts.take_back(db, cast, conn.library_id, item_id, block=True)
    await db.commit()
    return await _out(db, settings, cipher, cast, conn.library_id)


# --- a listener's page (no sign-in) -----------------------------------------------------------


async def _live(
    db: AsyncSession, settings: Settings, token: str
) -> tuple[Broadcast, LibraryConnection]:
    gone = HTTPException(status.HTTP_404_NOT_FOUND, GONE)
    if not await _allowed(db, settings):
        raise gone
    cast = await broadcasts.by_token(db, token)
    conn = await db.get(LibraryConnection, cast.connection_id) if cast else None
    maker = await db.get(User, cast.user_id) if cast else None
    if cast is None or conn is None or maker is None:
        raise gone
    return cast, conn


def _track(
    item: int, s: broadcasts.Shown, requested: bool = False, by: str | None = None
) -> OnAirTrack:
    return OnAirTrack(
        id=item,
        title=s.track.title,
        artist=s.artist,
        album=s.album.title if s.album else None,
        year=s.album.year if s.album else None,
        duration_ms=s.track.duration_ms,
        playable=s.playable,
        requested=requested,
        by=by,
    )


async def _now(
    db: AsyncSession, cast: Broadcast, conn: LibraryConnection, by: str, visitor: str | None = None
) -> OnAirOut:
    """What's on, as a listener (`visitor`) is told."""
    air = await broadcasts.on_air(db, cast, conn.library_id)
    count = await broadcasts.listeners(db, cast.id)
    off = OnAirOut(state="off", by=by, listeners=count)
    if air.state == "off":
        return off
    item, key = air.items[air.at]
    coming = air.coming()
    wanted = coming if cast.show_queue else coming[:1]
    can = _can(cast)
    asking = can != "listen"
    waiting = await broadcasts.waiting(db, cast.id, visitor) if can == "request" else []
    keys = {key, *(k for _, k in wanted), *(w.item_key for w in waiting)}
    found = await broadcasts.shown(db, cast, conn, keys)
    if key not in found:
        return off
    after = found.get(coming[0][1]) if coming else None
    # (Someone blocked just sees them closed.)
    taken = (
        asking
        and cast.requests_open
        and (visitor is None or not await broadcasts.blocked(db, cast.id, visitor))
    )
    look_in = None
    if asking and cast.from_playlist is not None:
        playlist = await broadcasts.playlist_of(db, cast, conn.library_id)
        look_in = playlist.title if playlist else "a playlist"
    names = (
        {row.item_id: row.name for row, _ in await broadcasts.added(db, cast, air.queue_id, coming)}
        if cast.show_queue
        else {}
    )
    next_id = coming[0][0] if after is not None and after.playable else None
    # (Said of the track that was next then: not when another is now.)
    handover = air.fades.get("handover")
    if handover is not None and handover["item_id"] != next_id:
        handover = None
    return OnAirOut(
        state=air.state,
        by=by,
        listeners=count,
        track=_track(item, found[key]),
        position_ms=air.position_ms,
        next_id=next_id,
        handover=handover,
        skipped=air.fades.get("skipped"),
        coming=[
            _track(i, found[k], i in air.requested, names.get(i)) for i, k in coming if k in found
        ]
        if cast.show_queue
        else None,
        quality=await _quality(db, cast),
        can=can,
        requests_open=taken,
        look_in=look_in,
        requests=[
            OnAirRequest(
                id=w.id,
                key=w.item_key,
                title=s.track.title,
                artist=s.artist,
                by=w.name,
                votes=w.votes,
                voted=w.voted,
            )
            for w in waiting
            if taken and (s := found.get(w.item_key)) is not None
        ],
    )


@public_router.get(
    "/{token}/line",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "model": OnAirOut,
            "description": "Server-sent events; the data of `now` is an OnAirOut.",
        }
    },
)
async def broadcast_line(
    token: str,
    db: DbDep,
    settings: SettingsDep,
    back: Annotated[
        PlainText | None, Query(max_length=64, description="Who you were, to keep your place.")
    ] = None,
    visitor: Annotated[
        str | None,
        Query(
            pattern=r"^[\w-]{16,64}$",
            description="An id this browser made up and keeps, so a vote is yours after the "
            "page is opened again.",
        ),
    ] = None,
) -> StreamingResponse:
    """A listener's line (server-sent events). First `hello` (`{"listener": …}`: who you are, to
    ask for the tracks with) once there's room, or `full` (`{"most": …}`) until there is; then
    `now` events (an OnAirOut), at first and as it changes: the track, its place when that
    jumps, pausing, what's coming up, how many listen. `over`: it has ended. Closed after ten
    minutes: the page opens another, saying who it was (`back`)."""
    cast, _ = await _live(db, settings, token)
    cast_id, user_id = cast.id, cast.user_id
    await db.close()  # (The line holds no database connection: each look takes one.)
    if _lines[cast_id] >= MOST_LINES:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many are waiting")
    sessions = get_sessionmaker()

    async def lines() -> AsyncIterator[str]:
        listener: str | None = None
        shown = ""
        started = 0.0
        full = False
        kept = False
        touched = utcnow()
        until = time.monotonic() + LINE_FOR_S
        _lines[cast_id] += 1
        try:
            # (As one of the person's players hears the others: woken by each timeline.)
            async with commands.hub.line(user_id, f"broadcast:{cast_id}") as woken:
                yield "retry: 3000\n\n"
                still_at = time.monotonic() + STILL_HERE_S
                while time.monotonic() < until:
                    woken.clear()
                    said: list[str] = []
                    async with sessions() as s:
                        try:
                            on, conn = await _live(s, settings, token)
                        except HTTPException:
                            yield "event: over\ndata: {}\n\n"
                            return
                        if listener is None:
                            listener = await broadcasts.let_in(s, cast_id, back, visitor)
                            # (Before it's saved: a line that closes while saving gives its
                            # place back too.)
                            touched = utcnow()
                            if listener is not None:
                                _here[listener] += 1
                            await s.commit()
                            if listener is not None:
                                said.append(f'event: hello\ndata: {{"listener": "{listener}"}}\n\n')
                            elif not full:
                                full = True
                                said.append(f'event: full\ndata: {{"most": {on.most}}}\n\n')
                        out = None
                        if listener is not None:
                            maker = await s.get(User, user_id)
                            out = await _now(
                                s,
                                on,
                                conn,
                                maker.username if maker else "Someone",
                                await broadcasts.visitor_of(s, cast_id, listener),
                            )
                    if out is not None:
                        # (Said again only when something changed: the place counts on by itself.)
                        key = out.model_dump_json(exclude={"position_ms"})
                        start = time.monotonic() * 1000 - out.position_ms
                        jumped = abs(start - started) > OUT_OF_STEP_MS and out.track is not None
                        if key != shown or (jumped and out.state == "playing"):
                            said.append(f"event: now\ndata: {out.model_dump_json()}\n\n")
                            shown, started = key, start
                    for line in said:
                        yield line
                    if (wait := still_at - time.monotonic()) > 0:
                        try:
                            await asyncio.wait_for(woken.wait(), wait)
                        except TimeoutError:
                            pass
                    if time.monotonic() >= still_at:
                        still_at = time.monotonic() + STILL_HERE_S
                        if listener is not None:
                            # (Noted before it's saved: a line that closes while saving would
                            # take that for another line's, and keep the place.)
                            touched = utcnow()
                            async with sessions() as s:
                                there = await broadcasts.still_here(s, listener, touched)
                                await s.commit()
                            if not there:  # (their place went: the page asks for another)
                                return
                        yield ": still here\n\n"
                kept = True  # (Closed here: their place is theirs for a while.)
        finally:
            _lines[cast_id] -= 1
            if _lines[cast_id] <= 0:
                del _lines[cast_id]
            if listener is not None:
                _here[listener] -= 1
                if _here[listener] <= 0:
                    del _here[listener]
                    if not kept:
                        await asyncio.shield(_left(listener, touched))

    return StreamingResponse(
        lines(), media_type="text/event-stream", headers={**SSE_HEADERS, **PUBLIC}
    )


async def _left(listener: str, touched: dt.datetime) -> None:
    async with get_sessionmaker()() as s:
        await broadcasts.gone(s, listener, touched)
        await s.commit()


async def _item(
    db: AsyncSession, settings: Settings, token: str, item: int, *, any_shown: bool = False
) -> tuple[Broadcast, LibraryConnection, broadcasts.Shown]:
    """The track at a place in the queue, when it's one listeners are given: the one playing or
    either side of it (`any_shown`: or coming up, when that's shown)."""
    cast, conn = await _live(db, settings, token)
    air = await broadcasts.on_air(db, cast, conn.library_id)
    given = air.near()
    if any_shown and cast.show_queue:
        given |= dict(air.coming())
    key = given.get(item)
    found = await broadcasts.shown(db, cast, conn, {key} if key is not None else set())
    if key is None or key not in found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That isn't on")
    return cast, conn, found[key]


@public_router.get("/{token}/tracks/{item}/stream", response_class=StreamingResponse)
async def broadcast_stream(
    token: str,
    item: int,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: StreamHttpDep,
    cipher: CipherDep,
    listener: Annotated[
        PlainText, Query(max_length=64, description="Who you are (the line's hello).")
    ],
    convert: Annotated[
        bool, Query(description="The browser can't play the file as it is: send it as AAC.")
    ] = False,
    quality: Annotated[
        transcode.Quality | None,
        Query(
            description="As `now` said it. Refused once that's changed: the rest of a track "
            "can't be in another quality than its start."
        ),
    ] = None,
) -> StreamingResponse:
    """The track playing, or the one either side of it, in ranges: only while your line's open."""
    cast, conn, found = await _item(db, settings, token, item)
    may = await broadcasts.may_take(db, cast.id, listener)
    if may is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You aren't listening")
    if not may:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's enough for now")
    if not found.playable:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "It plays from another server")
    most = await _quality(db, cast)
    if quality is not None and quality != most:
        raise HTTPException(status.HTTP_409_CONFLICT, "The quality has changed")
    target = transcode.capped(found.track, most)
    if convert and (target is None or not target.startswith("aac")):
        target = "aac256" if most in ("original", "cd", "320") else f"aac{most}"  # type: ignore[assignment]
    byte_range = request.headers.get("range")
    limiter: RateLimiter = request.app.state.rate_limiter
    sender = f"{cast.id} {_client_key(request)}"
    room = max(cast.most, 4) * EACH_TAKES

    def has_room() -> bool:
        return limiter.hit("broadcast-sent", sender, limit=room, window=TAKE_S)

    if not has_room():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's enough for now")
    client = playing_client(conn, cipher, settings, http)
    track = found.track
    await release(db)  # (converting can take a while)
    if target is not None:
        resp = await stream_converted(settings, client, track, target, byte_range)
    else:
        resp = await stream_file(client, track, byte_range, None)
    resp.body_iterator = metered(_counted(cast.id, listener, resp.body_iterator, has_room), None)
    resp.headers.update({"X-Robots-Tag": "noindex, nofollow", "Content-Disposition": "inline"})
    return resp


async def _counted(
    cast_id: int, listener: str, body: Any, has_room: Callable[[], bool]
) -> AsyncIterator[bytes]:
    """`body`, with what it sends counted to the listener, a megabyte at a time. It stops when
    they, or the address they're at (`has_room`), have been sent too much: looked at as it's
    sent, as many can be asked for at once."""
    unsaved = 0

    async def save() -> bool:
        """Whether they may be sent more."""
        nonlocal unsaved
        size, unsaved = unsaved, 0
        if not size:
            return True
        async with get_sessionmaker()() as db:
            await broadcasts.sent(db, listener, size)
            await db.commit()
            # (None: their line closed. They can have the rest of what they'd begun.)
            return await broadcasts.may_take(db, cast_id, listener) is not False

    try:
        async with aclosing(body):
            async for chunk in body:
                unsaved += len(chunk)
                if unsaved >= SAVE_EVERY and not (await save() and has_room()):
                    return
                yield chunk
    finally:
        await asyncio.shield(save())


@public_router.get(
    "/{token}/tracks/{item}/cover",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def broadcast_cover(
    token: str,
    item: int,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=64, le=1600)] = 800,
) -> RawResponse:
    _, conn, found = await _item(db, settings, token, item, any_shown=True)
    thumb = (found.album.thumb if found.album else None) or found.track.thumb
    return await _photo(conn, cipher, settings, http, thumb, size)


async def _photo(
    conn: LibraryConnection,
    cipher: TokenCipher,
    settings: Settings,
    http: Any,
    thumb: str | None,
    size: int,
) -> RawResponse:
    if not thumb:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    try:
        body, media_type = await connection_client(conn, cipher, settings, http).photo(thumb, size)
    except LibraryError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture") from exc
    # (Its address has its place in the queue, so it stays what it is for a while.)
    return RawResponse(
        body, media_type=media_type, headers={**PUBLIC, "Cache-Control": "private, max-age=3600"}
    )


@public_router.get("/{token}/tracks/{item}/levels", response_model=LevelsOut)
async def broadcast_levels(
    token: str,
    item: int,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> LevelsOut:
    """The track's loudness along it, for its curve."""
    _, conn, found = await _item(db, settings, token, item)
    response.headers.update(PUBLIC)
    if not found.playable:
        return LevelsOut(levels=[])
    try:
        got = await playing_client(conn, cipher, settings, http).levels(found.track.item_key)
    except LibraryError:
        got = None
    return LevelsOut(levels=got.levels if got else [])


@public_router.get("/{token}/tracks/{item}/lyrics", response_model=LyricsOut)
async def broadcast_lyrics(
    token: str, item: int, response: Response, db: DbDep, settings: SettingsDep
) -> LyricsOut:
    """The track's lyrics, as they're known here (a listener can't have them looked up)."""
    _, conn, found = await _item(db, settings, token, item)
    got = await track_lyrics(db, conn.library_id, found.track.item_key)
    response.headers.update(PUBLIC)
    return lyrics_out(got.kind, got.lines, instrumental=got.instrumental, credit=got.credit)


async def _artist_of(
    db: AsyncSession, cast: Broadcast, conn: LibraryConnection, found: broadcasts.Shown
) -> Artist | None:
    """The artist About is about: the track's own credit when it isn't its album's artist
    (a compilation's) and it's in the library by that name, else the album's."""
    state, cond, where = visible(Artist, cast.user_id, conn)
    credit = found.track.original_title
    if credit:
        own: Artist | None = await db.scalar(
            select(Artist)
            .join(state, cond)
            .where(*where, Artist.name_key == normalise_artist(credit))
            .limit(1)
        )
        if own is not None:
            return own
    artist: Artist | None = await db.scalar(
        select(Artist)
        .join(state, cond)
        .where(*where, Artist.item_key == found.track.artist_item_key)
    )
    return artist


def _own_text(text: str | None, looked_up: AboutTextOut | None) -> AboutTextOut | None:
    if text and text.strip():
        return AboutTextOut(text=text, source="", url=None, licence=None)
    return looked_up


@public_router.get("/{token}/tracks/{item}/about", response_model=OnAirAbout)
async def broadcast_about(
    token: str, item: int, response: Response, db: DbDep, settings: SettingsDep
) -> OnAirAbout:
    """What's written about the track's artist and album (`source` empty: the library's own
    text), as far as it's known here."""
    cast, conn, found = await _item(db, settings, token, item)
    response.headers.update(PUBLIC)
    out = OnAirAbout()
    artist = await _artist_of(db, cast, conn, found)
    if artist is not None:
        text, _ = await about_for(
            db, "artist", artist.mbid, artist.summary, (artist.library_id, artist.item_key)
        )
        out.artist = artist.title
        out.artist_text = _own_text(artist.summary, text)
        out.picture = bool(artist.art or artist.thumb)
        out.country = await artist_country(
            db,
            conn.library_id,
            ArtistKey(artist.item_key, artist.title, artist.mbid, artist.name_key),
        )
        out.flag = flag_of(artist.mbid)
        tags = await _tags_for(db, conn.library_id, artist.item_key)
        out.genres = [t.name for t in tags if t.kind == "genre"][:2]
        out.similar = list(
            await db.scalars(
                select(SimilarArtist.name)
                .where(
                    SimilarArtist.library_id == conn.library_id,
                    SimilarArtist.artist_item_key == artist.item_key,
                )
                .order_by(SimilarArtist.position)
                .limit(10)
            )
        )
        if artist.mbid and musicbrainz.MBID.fullmatch(artist.mbid):
            band = await db.get(BandMembers, artist.mbid)
            if band is not None and band.is_group:
                out.members = [
                    OnAirMember(
                        name=m["name"],
                        instruments=m.get("instruments") or [],
                        begin=m.get("begin"),
                        end=m.get("end"),
                        current=bool(m.get("current")),
                    )
                    for m in band.members
                ]
    if found.album is not None:
        album = found.album
        text, _ = await about_for(
            db, "album", album.mbid, album.summary, (album.library_id, album.item_key)
        )
        out.album, out.year = album.title, album.year
        out.album_text = _own_text(album.summary, text)
    return out


@public_router.get(
    "/{token}/tracks/{item}/artist",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def broadcast_artist_picture(
    token: str,
    item: int,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=64, le=1600)] = 900,
) -> RawResponse:
    """The artist's picture, for About."""
    cast, conn, found = await _item(db, settings, token, item)
    artist = await _artist_of(db, cast, conn, found)
    thumb = (artist.art or artist.thumb) if artist else None
    return await _photo(conn, cipher, settings, http, thumb, size)


# --- asking for tracks ------------------------------------------------------------------------


async def _asking(
    db: AsyncSession, settings: Settings, token: str, listener: str
) -> tuple[Broadcast, LibraryConnection, str]:
    """A broadcast that takes requests or tracks, and who's asking: someone with their line
    open."""
    cast, conn = await _live(db, settings, token)
    if cast.can == "listen":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This broadcast is only to listen to")
    visitor = await broadcasts.visitor_of(db, cast.id, listener)
    if visitor is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You aren't listening")
    return cast, conn, visitor


@public_router.get(
    "/{token}/search",
    response_model=list[OnAirFound],
    dependencies=[rate_limit("broadcast-search", limit=120, window=60)],
)
async def search_broadcast(
    token: str,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    listener: Annotated[PlainText, Query(max_length=64)],
    q: Annotated[PlainText, Query(min_length=1, max_length=100)],
) -> list[OnAirFound]:
    """Tracks to ask for, by title, artist, and album: of the library or the playlist, as the
    broadcaster chose."""
    cast, conn, visitor = await _asking(db, settings, token, listener)
    response.headers.update(PUBLIC)
    if not cast.requests_open or await broadcasts.blocked(db, cast.id, visitor):
        return []
    air = await broadcasts.on_air(db, cast, conn.library_id)
    playing = air.items[air.at][1] if air.items else None
    ahead = {k for _, k in air.items[air.at + 1 :]}
    return [
        OnAirFound(
            key=s.track.item_key,
            title=s.track.title,
            artist=s.artist,
            album=s.album.title if s.album else None,
            duration_ms=s.track.duration_ms,
            on="playing"
            if s.track.item_key == playing
            else "coming"
            if s.track.item_key in ahead
            else None,
        )
        for s in await broadcasts.search(db, cast, conn, q)
    ]


@public_router.post(
    "/{token}/requests",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("broadcast-ask", limit=120, window=3600)],
)
async def ask_broadcast(token: str, body: OnAirAsk, db: DbDep, settings: SettingsDep) -> Response:
    """Ask for a track (one that's been asked for already gets your vote), or where listeners
    add tracks themselves (`can`), put it in the queue. It's in the next `now` down your line."""
    cast, conn, visitor = await _asking(db, settings, token, body.listener)
    try:
        put = broadcasts.add if cast.can == "add" else broadcasts.ask
        await put(db, cast, conn, visitor, body.key, body.name)
    except broadcasts.Refused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    await _top_request(db, cast, conn)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=PUBLIC)


@public_router.put(
    "/{token}/requests/{request_id}/vote",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("broadcast-vote", limit=300, window=3600)],
)
async def vote_broadcast(
    token: str, request_id: AnyKey, body: OnAirVote, db: DbDep, settings: SettingsDep
) -> Response:
    """Your vote for a request, or taking it back (a request without votes goes)."""
    cast, conn, visitor = await _asking(db, settings, token, body.listener)
    try:
        await broadcasts.vote(db, cast, visitor, request_id, body.on)
    except broadcasts.Refused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    await _top_request(db, cast, conn)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=PUBLIC)


@public_router.get(
    "/{token}/found/{key}/cover",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def broadcast_found_cover(
    token: str,
    key: AnyKey,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=64, le=256)] = 128,
) -> RawResponse:
    """A small cover of a track that can be asked for, or that's waiting: while they're taken."""
    cast, conn = await _live(db, settings, token)
    may = (cast.can != "listen" and cast.requests_open) and (
        await broadcasts.may_ask_for(db, cast, conn, key)
        or key in {w.item_key for w in await broadcasts.waiting(db, cast.id)}
    )
    found = (await broadcasts.shown(db, cast, conn, {key})).get(key) if may else None
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    thumb = (found.album.thumb if found.album else None) or found.track.thumb
    return await _photo(conn, cipher, settings, http, thumb, size)
