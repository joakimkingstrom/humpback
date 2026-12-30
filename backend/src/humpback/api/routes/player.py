"""The player (Play mode): tracks streamed through Humpback, and its play queues.

Files come through here, with byte ranges for seeking. Each browser is a player of its own
(`player`, an id the browser makes and keeps), and what it reports as it plays is where plays
are counted.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import logging
import re
import time
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from humpback import broadcasts, music_folders, own_collections, own_plays, own_queues
from humpback.api.deps import (
    CipherDep,
    DbDep,
    HttpDep,
    SettingsDep,
    StreamHttpDep,
    UserDep,
)
from humpback.api.routes import shared_libraries, tracks
from humpback.api.routes.libraries import get_connection, playing_client
from humpback.api.routes.library.parts import _cover_of, _originals, cover_rows, credited
from humpback.api.routes.player_remote import command_out, player_name
from humpback.api.routes.previews import visible_track
from humpback.api.schemas import (
    PLAYER_ID,
    AlbumNeighbourOut,
    CloseEnoughOut,
    CoverOf,
    DescribedOut,
    DescribeIn,
    ElsewhereOut,
    HubItemOut,
    LatePlaysIn,
    LevelsOut,
    LyricLineOut,
    LyricsOut,
    LyricWordOut,
    MoarOut,
    PlayerSettings,
    QueueAdd,
    QueueCreate,
    QueueDjIn,
    QueueItemOut,
    QueueMoarOut,
    QueueMove,
    QueueOut,
    QueueShuffle,
    QueueStationOut,
    StationTune,
    TimelineIn,
    TimelineOut,
)
from humpback.config import Settings, get_settings
from humpback.db import release
from humpback.db.models import (
    Album,
    AlbumColour,
    Artist,
    Library,
    LibraryConnection,
    Listen,
    MediaFile,
    Peer,
    SharedItem,
    Track,
    TrackAnalysis,
    TrackLyrics,
    User,
)
from humpback.errors import LibraryError
from humpback.federation import shared
from humpback.history.duplicates import mark_duplicates
from humpback.levels import Measured
from humpback.library.queries import by_artist, visible
from humpback.library_client import LibraryClient
from humpback.player import commands, queue_djs, radio, talk_edges, transcode
from humpback.player.lyrics import Kind as LyricsKind
from humpback.player.lyrics import Line as LyricLine
from humpback.player.lyrics import from_files as lyrics_from_files
from humpback.player.lyrics import from_lyricsfile as lyrics_from_lyricsfile
from humpback.player.lyrics import parse as parse_lyrics
from humpback.player.queues import (
    Queue,
    insert_in_order,
    library_uri,
    queue_item,
    queue_lock,
    queue_of,
    songs_uri,
)
from humpback.plugins import store as plugin_store
from humpback.security.crypto import TokenCipher
from humpback.server_stats import counting
from humpback.server_stats import playing as now_playing
from humpback.tags import lyrics as tag_lyrics

router = APIRouter(prefix="/api/libraries/{library_id}/player", tags=["player"])

RECENT_DAYS = 90  # how far back Play home's Recently played looks
log = logging.getLogger(__name__)

RANGE = re.compile(r"^bytes=\d*-\d*$")
AUDIO_TYPES = {
    "flac": "audio/flac",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "wav": "audio/wav",
    "aif": "audio/aiff",
    "aiff": "audio/aiff",
}


async def _client(
    db: DbDep,
    user: UserDep,
    library_id: int,
    settings: SettingsDep,
    http: HttpDep,
    cipher: TokenCipher,
) -> tuple[LibraryConnection, LibraryClient]:
    conn = await get_connection(db, user, library_id)
    return conn, playing_client(conn, cipher, settings, http)


def _library_failed(exc: LibraryError) -> HTTPException:
    if exc.status == 404:
        return HTTPException(status.HTTP_404_NOT_FOUND, "Not on the server")
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "The library couldn't do that")


async def _queue_out(db: AsyncSession, conn: LibraryConnection, queue: Queue) -> QueueOut:
    """The queue, each song with its album's year, its album cover's accent where it's been
    worked out (for the app's colours from what's playing), and whose song it is when it's a
    cover."""
    albums = {i.album_item_key for i in queue.items if i.album_item_key is not None}
    colours: dict[int, str] = {}
    years: dict[int, int] = {}
    if albums:
        rows = await db.execute(
            select(Album.item_key, Album.year, AlbumColour.accent)
            .outerjoin(
                AlbumColour,
                and_(
                    AlbumColour.library_id == Album.library_id,
                    AlbumColour.item_key == Album.item_key,
                ),
            )
            .where(Album.library_id == conn.library_id, Album.item_key.in_(albums))
        )
        for key, year, hex_ in rows.all():
            if hex_:
                colours[key] = hex_
            if year:
                years[key] = year
    covers: dict[int, CoverOf] = {}
    if queue.items:
        found = await cover_rows(db, conn.library_id, {i.item_key for i in queue.items})
        # (Where the original is in the library, as album pages have it: Now playing links there.)
        originals = await _originals(
            db, conn.user_id, conn, {(by, c.original_title) for _, by, c in found if by and c}
        )
        covers = {
            key: _cover_of(by, c, originals.get((by, c.original_title)) if by and c else None)
            for key, by, c in found
        }
    friends = await _friends_of(db, conn.library_id, {i.item_key for i in queue.items})
    by = await credited(
        db, conn.user_id, conn, {(i.artist, i.artist_item_key) for i in queue.items}
    )
    talk = await _talk_of(db, conn.library_id, {i.item_key: i.duration_ms for i in queue.items})
    return QueueOut(
        queue_id=queue.queue_id,
        version=queue.version,
        selected_item_id=queue.selected_item_id,
        total=queue.total,
        shuffled=queue.shuffled,
        items=[
            QueueItemOut(
                **{
                    **asdict(i),
                    "start_ramp": [list(p) for p in i.start_ramp],
                    "end_ramp": [list(p) for p in i.end_ramp],
                    "colour": colours.get(i.album_item_key or 0),
                    "year": years.get(i.album_item_key or 0),
                    "cover_of": covers.get(i.item_key),
                    "friend": friends.get(i.item_key),
                    "artist_parts": by.get((i.artist, i.artist_item_key), []),
                    "music_from": talk.get(i.item_key, (None, None))[0],
                    "music_until": talk.get(i.item_key, (None, None))[1],
                }
            )
            for i in queue.items
        ],
        station=QueueStationOut.model_validate(queue.station) if queue.station else None,
        dj=queue.dj,
        close=[CloseEnoughOut(after=a, next=b) for a, b in queue.close],
    )


async def _talk_of(
    db: AsyncSession, library_id: int, durations: dict[int, int | None]
) -> dict[int, tuple[float | None, float | None]]:
    """Talk at the edges of these tracks, to skip (humpback.player.talk_edges): where the music
    starts and where talk at the end begins, for those with any."""
    if not durations:
        return {}
    rows = await db.execute(
        select(TrackAnalysis.item_key, TrackAnalysis.measures).where(
            TrackAnalysis.library_id == library_id,
            TrackAnalysis.item_key.in_(durations),
            TrackAnalysis.measures.has_key("talk_share"),
        )
    )
    out: dict[int, tuple[float | None, float | None]] = {}
    for key, measures in rows.all():
        found = talk_edges.music_between(measures or {}, (durations[key] or 0) / 1000)
        if found != (None, None):
            out[key] = found
    return out


async def _friends_of(db: AsyncSession, library_id: int, keys: set[int]) -> dict[int, str]:
    """The paired server each of these tracks plays from, for those from a friend's library
    (none of our own): the player says so."""
    if not keys:
        return {}
    rows = await db.execute(
        select(Track.item_key, Peer.name)
        .join(
            SharedItem,
            (SharedItem.library_id == Track.library_id) & (SharedItem.item_key == Track.item_key),
        )
        .join(Peer, Peer.id == SharedItem.peer_id)
        .where(
            Track.library_id == library_id,
            Track.item_key.in_(keys),
            Track.section_key.in_(shared.FRIENDS),
        )
        .order_by(Track.item_key, Peer.name)
    )
    found: dict[int, str] = {}
    for key, name in rows.all():
        found.setdefault(key, name)
    return found


# --- the stream -------------------------------------------------------------------------


@router.get("/tracks/{item_key}/stream", response_class=StreamingResponse)
async def stream(
    library_id: int,
    item_key: int,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: StreamHttpDep,
    cipher: CipherDep,
    player: Annotated[str, Query(pattern=PLAYER_ID)],
    t: Annotated[
        transcode.Target | None,
        Query(
            description="Converted to this first (the player's quality, or a format the "
            "browser can't play); the file as it is without."
        ),
    ] = None,
) -> StreamingResponse:
    """A track's file as it is (FLAC, MP3, …), or converted, with byte ranges for seeking."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    track = await visible_track(db, user, conn, item_key)
    if not track.part_key and conn.server.kind == "own":
        # A track a paired server shares: played straight from there (converted there too).
        return await shared_libraries.redirect(db, http, cipher, user, track, t)  # type: ignore[return-value]
    await now_playing.streaming(db, user.id, player, item_key, t)
    await db.commit()
    await release(db)  # (converting, and Plex answering, can take a while)
    if t is not None:
        resp = await stream_converted(settings, client, track, t, request.headers.get("range"))
    else:
        resp = await stream_file(client, track, request.headers.get("range"), player)
    resp.body_iterator = now_playing.metered(resp.body_iterator, user.id)
    return resp


async def stream_converted(
    settings: Settings,
    client: LibraryClient,
    track: Track,
    target: transcode.Target,
    byte_range: str | None,
) -> StreamingResponse:
    """A track converted to `target` (made the first time, then from the cache), in ranges."""
    if byte_range and not RANGE.match(byte_range):
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Bad range")
    try:
        path = await transcode.transcoded(settings, client, track, target)
    except transcode.TranscodeError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return await serve_file(path, transcode.media_type(target), byte_range)


async def serve_file(path: Path, media_type: str, byte_range: str | None) -> StreamingResponse:
    """A file on disk in byte ranges (one range: what audio elements ask for)."""
    size = (await asyncio.to_thread(path.stat)).st_size
    start, end, code = 0, size - 1, status.HTTP_200_OK
    if byte_range:
        first, _, last = byte_range.removeprefix("bytes=").partition("-")
        if first:
            start, end = int(first), min(int(last), size - 1) if last else size - 1
        elif last:  # (the last N bytes)
            start = max(0, size - int(last))
        if start >= size or start > end:
            raise HTTPException(
                status.HTTP_416_RANGE_NOT_SATISFIABLE,
                "Bad range",
                headers={"Content-Range": f"bytes */{size}"},
            )
        code = status.HTTP_206_PARTIAL_CONTENT
    length = end - start + 1

    async def body() -> Any:
        left = length
        with path.open("rb") as file:
            await asyncio.to_thread(file.seek, start)
            while left > 0:
                chunk = await asyncio.to_thread(file.read, min(64 * 1024, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk

    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-transform",
        "Content-Length": str(length),
    }
    if code == status.HTTP_206_PARTIAL_CONTENT:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(body(), status_code=code, headers=headers, media_type=media_type)


async def stream_file(
    client: LibraryClient, track: Track, byte_range: str | None, player: str | None
) -> StreamingResponse:
    """A track's file as it is, with byte ranges for seeking."""
    item_key = track.item_key
    if not track.part_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This track has no file")
    if byte_range and not RANGE.match(byte_range):
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Bad range")
    # Opened twice if need be: a connection Plex has closed while it was kept for reuse fails
    # the first request on it at once (the songs skipped "at random"); a fresh one works.
    for attempt in (1, 2):
        try:
            cm = client.stream_part(track.part_key, byte_range=byte_range, player=player)
        except LibraryError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "This track has no file") from exc
        try:
            asked = time.perf_counter()
            resp: httpx.Response = await cm.__aenter__()
            counting.took("media", (time.perf_counter() - asked) * 1000)
            reading = counting.file_open()
            reading.__enter__()
            break
        except httpx.HTTPError as exc:
            log.warning("Streaming song %s: %s (try %s)", item_key, type(exc).__name__, attempt)
            if attempt == 2:
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY, "Plex couldn't be reached"
                ) from exc

    closed = False

    async def close() -> None:
        nonlocal closed
        if not closed:
            closed = True
            reading.__exit__(None, None, None)
            await cm.__aexit__(None, None, None)

    if resp.status_code not in (200, 206):
        log.warning("Streaming track %s: the media service answered %s", item_key, resp.status_code)
        await close()
        if resp.status_code == 416:
            raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Bad range")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"The file couldn't be read (HTTP {resp.status_code})"
        )

    async def body() -> Any:
        try:
            async for chunk in resp.aiter_raw(64 * 1024):
                yield chunk
        finally:
            await close()

    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-transform"}
    for name in ("content-length", "content-range"):
        if name in resp.headers:
            headers[name] = resp.headers[name]
    suffix = PurePosixPath(track.part_key).suffix.lstrip(".").lower()
    media_type = AUDIO_TYPES.get(suffix) or resp.headers.get("content-type", "audio/mpeg")
    return StreamingResponse(
        body(),
        status_code=resp.status_code,
        headers=headers,
        media_type=media_type,
        background=BackgroundTask(close),  # (also when the browser goes before it starts)
    )


@router.get("/albums/{item_key}/neighbour", response_model=AlbumNeighbourOut)
async def album_neighbour(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    direction: Annotated[str, Query(pattern="^(next|previous)$")] = "next",
    wrap: bool = False,
) -> AlbumNeighbourOut:
    """The artist's album after (or before) this one, by release date (else year): what
    autoplay plays when an album ends. `wrap`: after the newest, the oldest (before the
    oldest, the newest), as long as it's another album. 404: none, or the album has no
    date."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Album, user.id, conn)
    album = await db.scalar(
        select(Album).join(state, cond).where(*where, Album.item_key == item_key)
    )
    when = func.coalesce(Album.released, func.make_date(Album.year, 1, 1))
    if album is None or album.artist_item_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if album.released is None and album.year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This album has no date")
    its_when = await db.scalar(
        select(when).where(Album.library_id == conn.library_id, Album.item_key == item_key)
    )
    after = direction == "next"
    order = tuple_(when, Album.item_key)
    artists = (
        select(Album)
        .join(state, cond)
        .where(*where, by_artist(album.artist_item_key), when.is_not(None))
        .order_by(*((when, Album.item_key) if after else (when.desc(), Album.item_key.desc())))
        .limit(1)
    )
    found = await db.scalar(
        artists.where(
            order > tuple_(its_when, item_key) if after else order < tuple_(its_when, item_key)
        )
    )
    if found is None and wrap:
        # Round again: the first one that way (the oldest, or the newest).
        found = await db.scalar(artists.where(Album.item_key != item_key))
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No album there")
    return AlbumNeighbourOut(item_key=found.item_key, title=found.title, year=found.year)


@router.get("/recent", response_model=list[HubItemOut])
async def recently_played(
    library_id: int,
    db: DbDep,
    user: UserDep,
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
) -> list[HubItemOut]:
    """The albums played lately, the latest first: from the listening history (every play,
    from Humpback or anywhere else that reports its plays, radios and all), each album once."""
    conn = await get_connection(db, user, library_id)
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=RECENT_DAYS)
    latest = (
        select(Track.album_item_key.label("album"), func.max(Listen.listened_at).label("at"))
        .join(
            Track,
            and_(Track.library_id == Listen.library_id, Track.item_key == Listen.item_key),
        )
        .where(
            Listen.user_id == user.id,
            Listen.library_id == conn.library_id,
            Listen.listened_at >= since,
            Listen.duplicate_of.is_(None),
            Track.album_item_key.is_not(None),
        )
        .group_by(Track.album_item_key)
        .subquery()
    )
    state, cond, where = visible(Album, user.id, conn)
    rows = await db.execute(
        select(Album, Artist.title)
        .join(state, cond)
        .join(latest, latest.c.album == Album.item_key)
        .outerjoin(
            Artist,
            and_(Artist.library_id == Album.library_id, Artist.item_key == Album.artist_item_key),
        )
        .where(*where)
        .order_by(latest.c.at.desc())
        .limit(limit)
    )
    return [
        HubItemOut(kind="album", item_key=a.item_key, title=a.title, subtitle=by, thumb=a.thumb)
        for a, by in rows.all()
    ]


# A song's levels and ramps, by (server, song): they don't change, and every now playing asks.
_levels: dict[tuple[int, int], Measured] = {}


@router.get("/tracks/{item_key}/levels", response_model=LevelsOut)
async def levels(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> LevelsOut:
    """A track's loudness along it, and how its intro and ending go, read from the file
    itself (the first time it's asked for, then kept)."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    await visible_track(db, user, conn, item_key)
    key = (conn.library_id, item_key)
    if key not in _levels:
        try:
            found = await client.levels(item_key)
        except LibraryError as exc:
            raise _library_failed(exc) from exc
        if len(_levels) > 2000:  # (the oldest go)
            for old in list(_levels)[:500]:
                del _levels[old]
        if not found:
            return LevelsOut(levels=[])  # (not remembered: the file may be readable next time)
        _levels[key] = found
    found = _levels[key]
    return LevelsOut(levels=found.levels, start_ramp=found.start, end_ramp=found.end)


@router.post("/tracks/{item_key}/levels/again", response_model=LevelsOut, include_in_schema=False)
async def measure_levels_again(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> LevelsOut:
    """Dev mode (see private/dev-mode.md): a track's levels and ramps read from its file again,
    what was kept of them let go first. Left out of the API's description on purpose."""
    if settings.mode.strip().lower() != "dev":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    await visible_track(db, user, conn, item_key)
    _levels.pop((conn.library_id, item_key), None)
    try:
        found = await client.levels(item_key, again=True)
    except LibraryError as exc:
        raise _library_failed(exc) from exc
    if not found:
        return LevelsOut(levels=[])
    _levels[(conn.library_id, item_key)] = found
    return LevelsOut(levels=found.levels, start_ramp=found.start, end_ramp=found.end)


@router.get("/tracks/{item_key}/lyrics", response_model=LyricsOut)
async def lyrics(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> LyricsOut:
    """A track's lyrics, timed by the word or the line, or plain: from its own files, or else
    what was found for it on LRCLIB and not written to them yet."""
    conn, _ = await _client(db, user, library_id, settings, http, cipher)
    await visible_track(db, user, conn, item_key)
    found = await track_lyrics(db, conn.library_id, item_key)
    return lyrics_out(
        found.kind,
        found.lines,
        instrumental=found.instrumental,
        look_up=found.look_up,
        credit=found.credit,
    )


@dataclasses.dataclass(frozen=True)
class TrackLyricsFound:
    """A track's lyrics. With none: whether LRCLIB lists it as instrumental, and whether
    LRCLIB is worth asking about it now (`look_up`)."""

    kind: LyricsKind
    lines: list[LyricLine]
    instrumental: bool = False
    look_up: bool = False
    credit: str | None = None  # a plugin found them: its attribution


async def _credit(db: AsyncSession, source: str | None) -> str | None:
    """A plugin's attribution, for what it found (None: LRCLIB, or a plugin gone since)."""
    return (await plugin_store.attributions(db)).get(source) if source else None


async def track_lyrics(db: AsyncSession, library_id: int, item_key: int) -> TrackLyricsFound:
    """The track's lyrics from its own files, or else what was found for it on LRCLIB or by a
    lyrics plugin."""
    found = await _media_file(db, library_id, item_key)
    if found is None:
        return TrackLyricsFound("none", [])
    media, root = found
    kind, lines = await asyncio.to_thread(lyrics_from_files, root, media.path)
    if kind != "none":
        return TrackLyricsFound(kind, lines)
    row = await db.get(TrackLyrics, media.id)
    if row is not None:
        kind, lines = _found_lyrics(row.lyricsfile, row.word_synced, row.synced, row.plain)
        if kind != "none" or row.status == "instrumental":
            return TrackLyricsFound(
                kind, lines, instrumental=kind == "none", credit=await _credit(db, row.source)
            )
    # Not asked yet, asked when LRCLIB failed, or asked a while ago and it had none.
    due = (
        row is None
        or row.status == "error"
        or dt.datetime.now(dt.UTC) - row.looked_up_at > tag_lyrics.LOOK_AGAIN_AFTER
    )
    asked = await tag_lyrics.sources(db, get_settings())
    return TrackLyricsFound("none", [], look_up=due and asked.any)


@router.post("/tracks/{item_key}/lyrics/search", response_model=LyricsOut)
async def search_lyrics(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> LyricsOut:
    """Look up a track's lyrics now: on LRCLIB, then with the lyrics plugins that are on.
    What's found is kept: the track shows it from then on, and writing lyrics to the files
    (Edit → Lyrics) writes it too."""
    conn, _ = await _client(db, user, library_id, settings, http, cipher)
    await visible_track(db, user, conn, item_key)
    asked = await tag_lyrics.sources(db, settings)
    if not asked.any:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "LRCLIB is turned off (Settings → Services → Music)."
        )
    found = await _media_file(db, conn.library_id, item_key)
    if found is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lyrics can only be looked up for tracks in the music folder (Settings → Library).",
        )
    media, root = found
    row, failed = await tag_lyrics.look_up(http, settings, root, media, db=db, asked=asked)
    if failed:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"LRCLIB: {row['error']}")
    if row["status"] == "untagged":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "It has no artist or title in its tags to look up its lyrics by.",
        )
    await tag_lyrics.keep(db, row)
    await db.commit()
    return lyrics_out(
        *_found_lyrics(row["lyricsfile"], row["word_synced"], row["synced"], row["plain"]),
        instrumental=row["status"] == "instrumental",
        credit=await _credit(db, row["source"]),
    )


async def _media_file(
    db: AsyncSession, library_id: int, item_key: int
) -> tuple[MediaFile, Path] | None:
    """The track's file and its music folder, when the music folder is mapped and the file is
    known."""
    server = await db.get(Library, library_id)
    if server is None or not server.local_path_prefix:
        return None
    media = await db.scalar(
        select(MediaFile)
        .where(MediaFile.library_id == library_id, MediaFile.item_key == item_key)
        .order_by(MediaFile.id)
        .limit(1)
    )
    root = (await music_folders.roots(db, server)).get(media.folder_id) if media else None
    if media is None or root is None:
        return None
    return media, Path(root)


def _found_lyrics(
    lyricsfile: str | None, word_synced: bool, synced: str | None, plain: str | None
) -> tuple[LyricsKind, list[LyricLine]]:
    """Lyrics found on LRCLIB, made into lines: timed by the word when it has that, else by
    the line, else plain."""
    if word_synced and lyricsfile and (got := lyrics_from_lyricsfile(lyricsfile))[0] != "none":
        return got
    for text in (synced, plain):
        if text and (got := parse_lyrics(text))[0] != "none":
            return got
    return "none", []


def lyrics_out(
    kind: LyricsKind,
    lines: list[LyricLine],
    *,
    instrumental: bool = False,
    look_up: bool = False,
    credit: str | None = None,
) -> LyricsOut:
    return LyricsOut(
        kind=kind,
        credit=credit if kind != "none" or instrumental else None,
        lines=[
            LyricLineOut(
                time_ms=line.time_ms,
                text=line.text,
                words=[
                    LyricWordOut(time_ms=w.time_ms, text=w.text, end_ms=w.end_ms)
                    for w in line.words
                ],
            )
            for line in lines
        ],
        instrumental=instrumental and kind == "none",
        look_up=look_up and kind == "none",
    )


# --- play queues ------------------------------------------------------------------------


def _source_uri(conn: LibraryConnection, body: QueueCreate) -> str:
    machine = conn.server.machine_identifier
    if body.kind == "songs":
        if not body.item_keys:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No tracks")
        return songs_uri(machine, body.item_keys)
    if body.key is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which one?")
    if body.kind == "playlist":
        return library_uri(machine, f"/playlists/{body.key}/items")
    return library_uri(machine, f"/library/metadata/{body.key}")


@router.post("/queues", response_model=QueueOut)
async def create_queue(
    library_id: int,
    body: QueueCreate,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    background: BackgroundTasks,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    """Start a play queue (with each track's loudness ramps). A station's goes on as it plays
    (the server keeps it ten tracks ahead), with its own DJ; anything else starts without a
    DJ, unless one is asked for (`dj`)."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    djs = _djs(conn, client, user, settings)
    try:
        if body.kind == "station":
            if body.station is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which radio?")
            made = await queue_djs.start_station(
                db, djs, body.station, body.item_keys, conn.server.machine_identifier
            )
            if made is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"{body.station.name} has nothing to play (is everything left out?)",
                )
            _warm(background, user, conn)
            container = await client.play_queue(made, player=x_humpback_player)
            return await _queue_out(db, conn, queue_of(container))
        if body.kind == "collection":
            keys = await own_collections.play_keys(db, conn, body.key or 0)
            if not keys:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing in it to play")
            source = songs_uri(conn.server.machine_identifier, keys)
        elif body.kind == "tracks":
            if body.tracks is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which tracks?")
            keys = await tracks.play_keys(
                db,
                user,
                library_id,
                body.tracks,
                start=body.start_item_key,
                shuffle=body.shuffle,
            )
            if not keys:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing to play")
            source = songs_uri(conn.server.machine_identifier, keys)
        else:
            source = _source_uri(conn, body)
        container = await client.create_play_queue(
            source,
            shuffle=body.shuffle,
            start_key=body.start_item_key,
            player=x_humpback_player,
        )
        if dj := body.dj:
            queue_id = int(container["playQueueID"])
            await queue_djs.play_along(db, djs, queue_id, dj)
            container = await client.play_queue(queue_id, player=x_humpback_player)
        return await _queue_out(db, conn, queue_of(container))
    except LibraryError as exc:
        raise _library_failed(exc) from exc


DESCRIBED_MOST = 3000


@router.post("/tracks/described", response_model=DescribedOut)
async def describe_tracks(
    library_id: int,
    body: DescribeIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> DescribedOut:
    """The tracks of an album, playlist, artist or given ones, each as a queue has it, for
    keeping on a device to play with no connection. The first 3000 at most."""
    conn, _ = await _client(db, user, library_id, settings, http, cipher)
    source = _source_uri(conn, QueueCreate(kind=body.kind, item_keys=body.item_keys, key=body.key))
    try:
        keys = await own_queues.tracks_of(db, conn.library_id, user.id, source)
    except LibraryError as exc:
        raise _library_failed(exc) from exc
    keys = keys[:DESCRIBED_MOST]
    described = await own_queues.describe(db, conn.library_id, user.id, list(enumerate(keys, 1)))
    items = [queue_item(d) for d in described]
    queue = Queue(
        queue_id=0, version=0, selected_item_id=None, total=len(items), shuffled=False, items=items
    )
    return DescribedOut(items=(await _queue_out(db, conn, queue)).items)


@router.get("/queues/{queue_id}", response_model=QueueOut)
async def get_queue(
    library_id: int,
    queue_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
    center: int | None = None,
    window: Annotated[int, Query(ge=1, le=100)] = 30,
) -> QueueOut:
    """Part of a queue: `window` songs either side of item `center` (or the selected one)."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        container = await client.play_queue(
            queue_id, center=center, window=window, player=x_humpback_player
        )
        return await _queue_out(db, conn, queue_of(container))
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.post("/queues/{queue_id}/items", response_model=QueueOut)
async def add_to_queue(
    library_id: int,
    queue_id: int,
    body: QueueAdd,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    """Put songs into the queue, in exactly this order (after an item, or at the end)."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        added = await insert_in_order(
            client,
            str(conn.library_id),
            conn.server.machine_identifier,
            queue_id,
            body.item_keys,
            after=body.after_item_id,
            player=x_humpback_player,
        )
        container = await client.play_queue(
            queue_id, center=added[0], window=len(added) + 5, player=x_humpback_player
        )
        return await _queue_out(db, conn, queue_of(container))
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.post("/queues/{queue_id}/items/{item_id}/move", response_model=QueueOut)
async def move_in_queue(
    library_id: int,
    queue_id: int,
    item_id: int,
    body: QueueMove,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        async with queue_lock(str(conn.library_id), queue_id):
            container = await client.play_queue_move(
                queue_id, item_id, after=body.after_item_id, player=x_humpback_player
            )
        return await _queue_out(db, conn, queue_of(container))
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.post("/queues/{queue_id}/shuffle", response_model=QueueOut)
async def shuffle_queue(
    library_id: int,
    queue_id: int,
    body: QueueShuffle,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    """Shuffle what's after the playing song, or put the queue back in its order."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        async with queue_lock(str(conn.library_id), queue_id):
            container = await client.play_queue_shuffle(
                queue_id, body.shuffle, player=x_humpback_player
            )
        return await _queue_out(db, conn, queue_of(container))
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.delete("/queues/{queue_id}/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_queue(
    library_id: int,
    queue_id: int,
    item_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> None:
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        async with queue_lock(str(conn.library_id), queue_id):
            await client.play_queue_remove(queue_id, item_id, player=x_humpback_player)
    except LibraryError as exc:
        raise _library_failed(exc) from exc


# --- what's playing -----------------------------------------------------------------------


@router.post("/timeline", response_model=TimelineOut)
async def timeline(
    library_id: int,
    body: TimelineIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    request: Request,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> TimelineOut:
    """What the player is doing (as it changes, and about every 15 s while playing): where
    plays are counted, and what the person's other players hear of it (their lines).
    With history off (the player's settings) nothing is: no play in the history, and nothing
    scrobbled. As a track starts, the DJs see to it (humpback.player.queue_djs): the answer
    is the queue's version after, to read it again when it's newer."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    await now_playing.told(
        db,
        settings,
        user.id,
        x_humpback_player,
        conn.library_id,
        item_key=body.item_key,
        state=body.state,
        position_ms=body.time_ms,
        duration_ms=body.duration_ms,
        where=own_plays.Where(
            client=player_name(request),
            address=request.client.host if request.client else None,
        ),
        queue_id=body.queue_id,
        item_id=body.item_id,
        remote=now_playing.Remote(
            volume=body.volume,
            muted=body.muted,
            can_start=body.can_start,
            queue_version=body.queue_version,
            kind=own_plays.kind_of(request.headers.get("user-agent")),
        ),
        fades=body.model_dump(include={"handover", "skipped"}, exclude_none=True) or None,
    )
    if body.state == "playing":
        await commands.played(db, user.id, x_humpback_player)
    await commands.changed(db, user.id)
    told = await commands.waiting(db, user.id, x_humpback_player)
    await db.commit()
    if _prefs(user).history:
        await _count(client, body, request, x_humpback_player)
    version: int | None = body.queue_version
    if body.state in ("playing", "buffering"):
        try:
            version = await queue_djs.started(
                db, _djs(conn, client, user, settings), body.queue_id, body.item_id
            )
        except Exception:  # (the music plays on without the DJ's tracks)
            log.exception("The DJs couldn't see to queue %s", body.queue_id)
            await db.rollback()
        # (Their broadcast's top request goes in when little is lined up.)
        try:
            cast = await broadcasts.of(db, user.id)
            if cast is not None and cast.player == x_humpback_player:
                added = await broadcasts.top_request(db, cast, conn.library_id, tell=False)
                await db.commit()
                version = added or version
        except Exception:
            log.exception("The top request couldn't be added to queue %s", body.queue_id)
            await db.rollback()
    return TimelineOut(queue_version=version, commands=[command_out(c) for c in told])


@router.post("/plays", status_code=status.HTTP_204_NO_CONTENT)
async def late_plays(
    library_id: int,
    body: LatePlaysIn,
    db: DbDep,
    user: UserDep,
    request: Request,
) -> None:
    """Plays with no connection, told once there is one: in the history from when they
    started, and scrobbled. One that's there already is left as it is, so they can be sent
    again when the answer was lost. A track that's gone (or hidden) is passed over, and with
    history off (the player's settings) all of them are."""
    conn = await get_connection(db, user, library_id)
    if not _prefs(user).history:
        return
    state, cond, where = visible(Track, user.id, conn)
    rows = await db.execute(
        select(Track.item_key, Track.duration_ms)
        .join(state, cond)
        .where(*where, Track.item_key.in_({p.item_key for p in body.plays}))
    )
    lengths = {key: ms for key, ms in rows.all()}
    # (Not where: the address is where it's told from, which may be somewhere else by now.)
    heard_at = {"client": player_name(request)}
    now = dt.datetime.now(dt.UTC)
    first: dt.datetime | None = None
    for play in sorted(body.plays, key=lambda p: p.started_at):
        key, at = play.item_key, min(play.started_at, now)  # (a phone's clock can be ahead)
        if key not in lengths or await own_plays.counted_already(
            db, conn.library_id, user.id, key, at, lengths[key]
        ):
            continue
        ref = f"late:{key}:{int(at.timestamp())}"
        if await own_plays.heard(db, conn.library_id, user.id, key, at, ref, heard_at):
            first = first or at
    await db.commit()
    if first is None:
        return
    await mark_duplicates(db, user.id, first)
    await db.commit()
    from humpback.worker import enqueue_listen_counts, enqueue_listenbrainz

    await enqueue_listenbrainz([user.id])
    await enqueue_listen_counts([user.id])


@router.get("/elsewhere", response_model=list[ElsewhereOut])
async def elsewhere(
    library_id: int,
    db: DbDep,
    user: UserDep,
    x_humpback_player: Annotated[str | None, Header(pattern=PLAYER_ID)] = None,
) -> list[ElsewhereOut]:
    """What your other players are playing, or were last (for a day), the latest first: to
    carry on here from where one is, in the same queue."""
    conn = await get_connection(db, user, library_id)
    rows = await now_playing.elsewhere(db, user.id, conn.library_id, x_humpback_player)
    if not rows:
        return []
    found = await db.execute(
        select(Track, Album, Artist.title)
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(
            Track.library_id == conn.library_id,
            Track.item_key.in_({r.item_key for r in rows}),
        )
    )
    tracks = {t.item_key: (t, album, artist) for t, album, artist in found.all()}
    now = dt.datetime.now(dt.UTC)
    out: list[ElsewhereOut] = []
    for row in rows:
        if row.item_key not in tracks or row.queue_id is None or row.item_id is None:
            continue
        track, album, artist = tracks[row.item_key]
        out.append(
            ElsewhereOut(
                player=row.player,
                client=row.client,
                playing=row.state in ("playing", "buffering") and now_playing.still(row, now),
                queue_id=row.queue_id,
                item_id=row.item_id,
                item_key=track.item_key,
                title=track.title,
                artist=track.original_title or artist,
                album=album.title if album else None,
                thumb=(album.thumb if album else None) or track.thumb,
                position_ms=now_playing.left_at(row, now),
                duration_ms=row.duration_ms or track.duration_ms,
                reported_at=row.reported_at,
            )
        )
    return out


async def _count(client: LibraryClient, body: TimelineIn, request: Request, player: str) -> None:
    """Where the play is counted (humpback.own_plays)."""
    client.where = own_plays.Where(  # (kept with the play)
        client=player_name(request),
        address=request.client.host if request.client else None,
    )
    params = {
        "state": body.state,
        "time": body.time_ms,
        "duration": body.duration_ms,
        "ratingKey": body.item_key,
        "key": f"/library/metadata/{body.item_key}",
        "playQueueID": body.queue_id,
        "playQueueItemID": body.item_id,
        "playQueueVersion": body.queue_version,
        "containerKey": f"/playQueues/{body.queue_id}",
        "hasMDE": 1,
    }
    try:
        await client.timeline(params, player=player)
    except LibraryError as exc:
        raise _library_failed(exc) from exc


def _prefs(user: User) -> PlayerSettings:
    return PlayerSettings.model_validate((user.preferences or {}).get("player") or {})


def _djs(
    conn: LibraryConnection, client: LibraryClient, user: User, settings: Settings
) -> queue_djs.Djs:
    prefs = _prefs(user)
    return queue_djs.Djs(
        client=client,
        conn=conn,
        user_id=user.id,
        bridge=(prefs.bridge_min, prefs.bridge_max),
        data_dir=settings.data_dir,
        ahead=max(queue_djs.AHEAD, prefs.tracks_ahead, prefs.tracks_ahead_mobile),
    )


def _warm(background: BackgroundTasks, user: User, conn: LibraryConnection) -> None:
    """The library's songs made ready again for stations, after the response, when they're
    getting old (humpback.player.radio.warm), so the station's next tracks don't wait."""
    background.add_task(
        radio.warm, user.id, conn.id, conn.library_id, list(conn.music_section_keys)
    )


async def _playing(
    db: AsyncSession, conn: LibraryConnection, client: LibraryClient, queue_id: int, player: str
) -> QueueOut:
    """The queue around the playing track."""
    return await _queue_out(db, conn, queue_of(await client.play_queue(queue_id, player=player)))


# --- the DJs ------------------------------------------------------------------------------


@router.put("/queues/{queue_id}/dj", response_model=QueueOut)
async def set_queue_dj(
    library_id: int,
    queue_id: int,
    body: QueueDjIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    """The DJ on what's playing: it starts with the track playing. A different DJ (or none)
    first takes out the last one's tracks still to come. One put on is kept for the person,
    on every device, as the DJ they chose last (what a DJ button turns on); none leaves that
    be. Anything new starts without a DJ."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    if body.dj is not None:
        prefs = (user.preferences or {}).get("player") or {}
        user.preferences = {**(user.preferences or {}), "player": {**prefs, "guest_dj": body.dj}}
        await db.commit()
    try:
        await queue_djs.set_dj(db, _djs(conn, client, user, settings), queue_id, body.dj)
        return await _playing(db, conn, client, queue_id, x_humpback_player)
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.post("/queues/{queue_id}/station", response_model=QueueOut)
async def tune_station(
    library_id: int,
    queue_id: int,
    body: StationTune,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    background: BackgroundTasks,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueOut:
    """Turn the playing station's dials or change its DJ (only what's sent changes). Dials: the
    tracks it picked after the next one go, and new ones come, leaning the new way. Just the
    DJ: only the last DJ's tracks still to come go (all of them for the energy arc, which is in
    what the station picks). 409: the queue isn't a station's."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    try:
        if not await queue_djs.tune(db, _djs(conn, client, user, settings), queue_id, body):
            raise HTTPException(status.HTTP_409_CONFLICT, "No radio is playing this queue")
        _warm(background, user, conn)
        return await _playing(db, conn, client, queue_id, x_humpback_player)
    except LibraryError as exc:
        raise _library_failed(exc) from exc


@router.post("/queues/{queue_id}/moar", response_model=QueueMoarOut)
async def queue_moar(
    library_id: int,
    queue_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    x_humpback_player: Annotated[str, Header(pattern=PLAYER_ID)],
) -> QueueMoarOut:
    """MOAR!: one more track like the playing one (by the person's MOAR! settings), right
    after it and MOAR!'s before it. It's remembered, and left out for 30 days. 404: nothing
    new to add."""
    conn, client = await _client(db, user, library_id, settings, http, cipher)
    prefs = _prefs(user)
    try:
        found = await queue_djs.add_moar(
            db, _djs(conn, client, user, settings), queue_id, prefs.moar_mode, prefs.moar_pick
        )
        if found is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "MOAR! has nothing new to add for this one"
            )
        return QueueMoarOut(
            queue=await _playing(db, conn, client, queue_id, x_humpback_player),
            added=MoarOut(item_key=found.item_key, title=found.title, artist=found.artist),
        )
    except LibraryError as exc:
        raise _library_failed(exc) from exc
