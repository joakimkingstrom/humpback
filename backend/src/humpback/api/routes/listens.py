"""Listening history: the user's listens and their Last.fm import."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select, tuple_

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.schemas import (
    DeletingOut,
    DeletionOut,
    ImportStatusOut,
    LastFmImportIn,
    LibreFmImportIn,
    ListenBrainzImportIn,
    ListenBrainzStatusOut,
    ListenBrainzTokenIn,
    ListenImportOut,
    ListenOut,
    ListenPage,
    ListenSource,
    ListenSummary,
    MalojaImportIn,
    PlexCaptureOut,
)
from humpback.db import get_sessionmaker
from humpback.db.instance import get_lastfm_api_key
from humpback.db.models import (
    HistoryCursor,
    LibraryConnection,
    Listen,
    ListenBrainzLink,
    ListenImport,
    User,
)
from humpback.history.duplicates import mark_duplicates
from humpback.history.file_import import FileImportError, read_apple, read_spotify
from humpback.history.lastfm import LastFmClient, LastFmError
from humpback.history.lastfm_import import client_for, next_window_start
from humpback.history.listenbrainz import (
    TOKEN_PURPOSE,
    ListenBrainzClient,
    ScrobbleServiceError,
    count_pending,
    listen_payload,
)
from humpback.history.listenbrainz_import import ListenBrainzImportError, listen_count
from humpback.history.listenbrainz_send import SOURCE as SEND_SOURCE
from humpback.history.listenbrainz_send import count_candidates
from humpback.history.maloja_import import KEY_PURPOSE as MALOJA_KEY
from humpback.history.maloja_import import MalojaError, check_server, server_address
from humpback.history.stats import StatsError
from humpback.history.stats import zone as stats_zone
from humpback.history.store import insert_listens, scrobble_row
from humpback.worker import (
    ACTIVE,
    deleting_scrobbles,
    enqueue_delete_scrobbles,
    enqueue_listen_counts,
    enqueue_listen_import,
    enqueue_listenbrainz,
)

router = APIRouter(prefix="/api/listens", tags=["listens"])


def listen_out(listen: Listen) -> ListenOut:
    return ListenOut(
        id=listen.id,
        listened_at=listen.listened_at,
        source=listen.source,
        artist_name=listen.artist_name,
        album_name=listen.album_name,
        track_name=listen.track_name,
        duplicate=listen.duplicate_of is not None,
        client=listen.client,
        address=listen.address,
        network=listen.network if listen.network in ("lan", "wan") else None,
        location=listen.location,
    )


def import_out(job: ListenImport | None) -> ListenImportOut | None:
    return None if job is None else ListenImportOut.model_validate(job, from_attributes=True)


async def active_import(db: DbDep, user: User) -> ListenImport | None:
    return await db.scalar(
        select(ListenImport)
        .where(ListenImport.user_id == user.id, ListenImport.status.in_(ACTIVE))
        .order_by(ListenImport.id.desc())
        .limit(1)
    )


@router.get("", response_model=ListenPage)
async def list_listens(
    db: DbDep,
    user: UserDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    start: Annotated[dt.datetime | None, Query(description="From this time (inclusive).")] = None,
    end: Annotated[dt.datetime | None, Query(description="Before this time.")] = None,
    weekday: Annotated[int | None, Query(ge=1, le=7, description="1 = Monday, in `tz`.")] = None,
    hour: Annotated[int | None, Query(ge=0, le=23, description="Hour of day, in `tz`.")] = None,
    tz: Annotated[str, Query(max_length=64)] = "UTC",
    artist: Annotated[list[str] | None, Query(max_length=20, description="Artist keys.")] = None,
    album: Annotated[str | None, Query(max_length=500, description="Album key.")] = None,
    counted: Annotated[bool, Query(description="Leave out duplicates (as stats do).")] = False,
) -> ListenPage:
    """The user's listens, newest first, optionally narrowed down (e.g. a chart's bar)."""
    conditions = [Listen.user_id == user.id]
    if start is not None:
        conditions.append(Listen.listened_at >= start)
    if end is not None:
        conditions.append(Listen.listened_at < end)
    if weekday is not None or hour is not None:
        try:
            zone = stats_zone(tz)
        except StatsError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        local = func.timezone(zone.key, Listen.listened_at)
        if weekday is not None:
            conditions.append(func.extract("isodow", local) == weekday)
        if hour is not None:
            conditions.append(func.extract("hour", local) == hour)
    if artist:
        conditions.append(Listen.artist_key.in_(artist))
    if album is not None:
        conditions.append(Listen.album_key == album)
    if counted:
        conditions.append(Listen.duplicate_of.is_(None))
    total = await db.scalar(select(func.count()).where(*conditions)) or 0
    rows = await db.scalars(
        select(Listen)
        .where(*conditions)
        .order_by(Listen.listened_at.desc(), Listen.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return ListenPage(items=[listen_out(r) for r in rows], total=total)


@router.get("/summary", response_model=ListenSummary)
async def listen_summary(db: DbDep, user: UserDep) -> ListenSummary:
    counted = (Listen.user_id == user.id, Listen.duplicate_of.is_(None))
    total, first_at, last_at = (
        await db.execute(
            select(func.count(), func.min(Listen.listened_at), func.max(Listen.listened_at)).where(
                *counted
            )
        )
    ).one()
    by_source = dict(
        (
            await db.execute(
                select(Listen.source, func.count()).where(*counted).group_by(Listen.source)
            )
        ).all()
    )
    return ListenSummary(total=total, first_at=first_at, last_at=last_at, by_source=by_source)


@router.get(
    "/export.jsonl",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
async def export_listens(user: UserDep) -> StreamingResponse:
    """All your listens (duplicates left out), oldest first, as ListenBrainz JSON lines."""
    user_id = user.id

    async def lines() -> AsyncIterator[str]:
        # Own session: the request's is closed once streaming starts.
        async with get_sessionmaker()() as db:
            after: tuple[dt.datetime, int] | None = None
            while True:
                query = select(Listen).where(
                    Listen.user_id == user_id, Listen.duplicate_of.is_(None)
                )
                if after is not None:
                    query = query.where(tuple_(Listen.listened_at, Listen.id) > after)
                batch = list(
                    await db.scalars(query.order_by(Listen.listened_at, Listen.id).limit(1000))
                )
                if not batch:
                    return
                for listen in batch:
                    yield json.dumps(listen_payload(listen), ensure_ascii=False) + "\n"
                after = (batch[-1].listened_at, batch[-1].id)

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="humpback-listens.jsonl"'},
    )


@router.delete("", response_model=DeletingOut, status_code=status.HTTP_202_ACCEPTED)
async def delete_listens(
    db: DbDep, user: UserDep, source: ListenSource | None = None
) -> DeletingOut:
    """Delete the user's scrobbles from one source, or all of them. A few hundred thousand
    take a while, so the worker does it: `GET /api/listens/deleting` says when it's done."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait for the running import to finish.")
    mine = [Listen.user_id == user.id] + ([Listen.source == source] if source else [])
    count = await db.scalar(select(func.count()).select_from(Listen).where(*mine)) or 0
    if not await enqueue_delete_scrobbles(user.id, source):
        raise HTTPException(status.HTTP_409_CONFLICT, "Scrobbles are already being deleted.")
    return DeletingOut(deleting=count)


@router.get("/deleting", response_model=DeletionOut)
async def deleting(db: DbDep, user: UserDep) -> DeletionOut:
    """Whether a deletion of your scrobbles is under way."""
    return DeletionOut(deleting=await deleting_scrobbles(db, user.id))


@router.delete("/{listen_id:int}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_listen(listen_id: int, db: DbDep, user: UserDep) -> Response:
    result = await db.execute(
        delete(Listen).where(Listen.id == listen_id, Listen.user_id == user.id)
    )
    if not getattr(result, "rowcount", 0):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listen not found")
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Plex plays ----------------------------------------------------------------------------


@router.get("/plex", response_model=list[PlexCaptureOut])
async def plex_capture_status(db: DbDep, user: UserDep) -> list[PlexCaptureOut]:
    """How Plex play history is read for each of the user's servers."""
    own = list(
        await db.scalars(
            select(LibraryConnection)
            .where(LibraryConnection.user_id == user.id)
            .order_by(LibraryConnection.id)
        )
    )
    counts = dict(
        (
            await db.execute(
                select(Listen.library_id, func.count())
                .where(Listen.user_id == user.id, Listen.source.in_(("plex", "own")))
                .group_by(Listen.library_id)
            )
        ).all()
    )
    out = []
    for conn in own:
        owner = (
            conn
            if conn.is_owner
            else await db.scalar(
                select(LibraryConnection).where(
                    LibraryConnection.library_id == conn.library_id,
                    LibraryConnection.is_owner.is_(True),
                )
            )
        )
        reader = owner or conn
        cursors = list(
            await db.scalars(select(HistoryCursor).where(HistoryCursor.connection_id == reader.id))
        )
        sections = set(reader.music_section_keys)
        current = [c for c in cursors if c.section_key in sections]
        complete = bool(sections) and len(current) == len(sections)
        out.append(
            PlexCaptureOut(
                library_id=conn.library_id,
                server_name=conn.server.name,
                via_owner=owner is not None,
                checked_at=(
                    min((c.last_run_at for c in current if c.last_run_at), default=None)
                    if complete
                    else None
                ),
                backfilled=complete and all(c.backfilled_at for c in current),
                error=next((c.last_error for c in current if c.last_error), None),
                listens=counts.get(conn.library_id, 0),
            )
        )
    return out


# --- Last.fm import ------------------------------------------------------------------------


async def import_status(db: DbDep, user: User, source: str, available: bool) -> ImportStatusOut:
    recent = list(
        await db.scalars(
            select(ListenImport)
            .where(ListenImport.user_id == user.id, ListenImport.source == source)
            .order_by(ListenImport.id.desc())
            .limit(5)
        )
    )
    active = next((j for j in recent if j.status in ACTIVE), None)
    last = next((j for j in recent if j.status not in ACTIVE), None)
    return ImportStatusOut(
        available=available,
        username=recent[0].username if recent else None,
        active=import_out(active),
        last=import_out(last),
    )


@router.get("/lastfm", response_model=ImportStatusOut)
async def lastfm_status(db: DbDep, user: UserDep, settings: SettingsDep) -> ImportStatusOut:
    api_key, _ = await get_lastfm_api_key(db, settings)
    return await import_status(db, user, "lastfm", api_key is not None)


@router.post(
    "/lastfm",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("lastfm-import", limit=10, window=60)],
)
async def start_lastfm_import(
    body: LastFmImportIn, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> ListenImportOut:
    """Import the user's Last.fm scrobbles (only newer ones if imported before)."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    api_key, _ = await get_lastfm_api_key(db, settings)
    if api_key is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Last.fm import isn't set up on this instance: an admin needs to add an API key.",
        )
    try:
        info = await LastFmClient(http, api_key, settings.lastfm_api_url).user_info(body.username)
    except LastFmError as exc:
        code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
        raise HTTPException(code, str(exc)) from exc

    job = ListenImport(
        user_id=user.id,
        source="lastfm",
        username=info.name,
        status="queued",
        window_from=await next_window_start(db, user.id, info.name),
        window_to=dt.datetime.now(dt.UTC),
        progress={"total": info.playcount},
        stats={},
    )
    db.add(job)
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


@router.post("/imports/{import_id}/resume", response_model=ListenImportOut)
async def resume_import(import_id: int, db: DbDep, user: UserDep) -> ListenImportOut:
    """Continue a failed import from the last page it stored."""
    job = await db.get(ListenImport, import_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Import not found")
    if job.status != "failed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed imports can be resumed.")
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    job.status = "queued"
    job.error = None
    job.finished_at = None
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


# --- ListenBrainz import -------------------------------------------------------------------


@router.get("/imports/listenbrainz", response_model=ImportStatusOut)
async def listenbrainz_import_status(db: DbDep, user: UserDep) -> ImportStatusOut:
    return await import_status(db, user, "listenbrainz", True)


@router.post(
    "/imports/listenbrainz",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("listenbrainz-import", limit=10, window=60)],
)
async def start_listenbrainz_import(
    body: ListenBrainzImportIn, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> ListenImportOut:
    """Import a ListenBrainz user's public listens (only newer ones if imported before)."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    username = body.username.strip()
    try:
        total = await listen_count(http, settings, username)
    except ListenBrainzImportError as exc:
        code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
        raise HTTPException(code, str(exc)) from exc
    job = ListenImport(
        user_id=user.id,
        source="listenbrainz",
        username=username,
        status="queued",
        window_from=await next_window_start(db, user.id, username, "listenbrainz"),
        window_to=dt.datetime.now(dt.UTC),
        progress={"total": total},
        stats={},
    )
    db.add(job)
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


# --- Libre.fm, Maloja, and Spotify's and Apple Music's files -------------------------------

FILE_PART = 1000  # listens inserted at a time
MAX_FILE = 256 * 1024 * 1024


@router.get("/imports/{source}", response_model=ImportStatusOut)
async def other_import_status(
    source: Literal["librefm", "maloja", "spotify", "applemusic"], db: DbDep, user: UserDep
) -> ImportStatusOut:
    return await import_status(db, user, source, True)


@router.post(
    "/imports/librefm",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("librefm-import", limit=10, window=60)],
)
async def start_librefm_import(
    body: LibreFmImportIn, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> ListenImportOut:
    """Import a Libre.fm user's scrobbles (only newer ones if imported before)."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    try:
        client = await client_for(db, http, settings, "librefm")
        info = await client.user_info(body.username.strip())
    except LastFmError as exc:
        code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
        raise HTTPException(code, str(exc)) from exc
    job = ListenImport(
        user_id=user.id,
        source="librefm",
        username=info.name,
        status="queued",
        window_from=await next_window_start(db, user.id, info.name, "librefm"),
        window_to=dt.datetime.now(dt.UTC),
        progress={"total": info.playcount},
        stats={},
    )
    db.add(job)
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


@router.post(
    "/imports/maloja",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("maloja-import", limit=10, window=60)],
)
async def start_maloja_import(
    body: MalojaImportIn, db: DbDep, user: UserDep, cipher: CipherDep, http: HttpDep
) -> ListenImportOut:
    """Import the scrobbles on a Maloja server (only newer ones if imported from it before)."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    key = (body.key or "").strip() or None
    try:
        server = server_address(body.address)
        await check_server(http, server, key)
    except MalojaError as exc:
        code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
        raise HTTPException(code, str(exc)) from exc
    job = ListenImport(
        user_id=user.id,
        source="maloja",
        username=server,
        secret_enc=cipher.encrypt(key, purpose=MALOJA_KEY) if key else None,
        status="queued",
        window_from=await next_window_start(db, user.id, server, "maloja"),
        window_to=dt.datetime.now(dt.UTC),
        progress={},
        stats={},
    )
    db.add(job)
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


@router.post(
    "/imports/{source}/file",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("file-import", limit=10, window=60)],
    openapi_extra={"requestBody": {"content": {"application/octet-stream": {}}, "required": True}},
)
async def import_file(
    source: Literal["spotify", "applemusic"],
    request: Request,
    db: DbDep,
    user: UserDep,
    name: Annotated[str, Query(max_length=255)] = "upload",
) -> ListenImportOut:
    """Import plays from a data export (the raw file as the request body: a zip, or the
    JSON or CSV in it). Read now: what's in it is there when this answers."""
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import is already running.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_FILE:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Files can be up to 256 MB.")
    no_artist = 0
    try:
        if source == "spotify":
            plays = read_spotify(name, bytes(data))
        else:
            plays, no_artist = read_apple(name, bytes(data))
    except FileImportError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    now = dt.datetime.now(dt.UTC)
    job = ListenImport(
        user_id=user.id,
        source=source,
        username=name.rsplit("/", 1)[-1] or "upload",
        status="running",
        window_from=None,
        window_to=now,
        started_at=now,
        progress={"done": 0, "total": len(plays)},
        stats={},
    )
    db.add(job)
    await db.flush()
    added = 0
    for at in range(0, len(plays), FILE_PART):
        rows = []
        for scrobble, ms in plays[at : at + FILE_PART]:
            row = scrobble_row(user.id, job.id, source, scrobble)
            row["duration_ms"] = ms
            rows.append(row)
        added += await insert_listens(db, rows)
    await mark_duplicates(db, user.id)
    job.status = "succeeded"
    job.progress = {"done": len(plays), "total": len(plays)}
    job.stats = {"added": added, "existing": len(plays) - added, "no_artist": no_artist}
    job.finished_at = job.updated_at = dt.datetime.now(dt.UTC)
    await db.commit()
    await enqueue_listen_counts([user.id])
    return ListenImportOut.model_validate(job, from_attributes=True)


# --- sending the whole history to ListenBrainz ---------------------------------------------


@router.get("/listenbrainz/send", response_model=ImportStatusOut)
async def listenbrainz_send_status(db: DbDep, user: UserDep) -> ImportStatusOut:
    link = await db.get(ListenBrainzLink, user.id)
    return await import_status(db, user, SEND_SOURCE, link is not None and not link.paused)


@router.post(
    "/listenbrainz/send",
    response_model=ListenImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("listenbrainz-send", limit=5, window=60)],
)
async def send_history_to_listenbrainz(db: DbDep, user: UserDep) -> ListenImportOut:
    """Send every listen (all sources, each play once) to the connected ListenBrainz
    account, leaving out what's already there."""
    link = await db.get(ListenBrainzLink, user.id)
    if link is None or link.paused:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Connect your ListenBrainz account first.")
    if await active_import(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An import or send is already running.")
    now = dt.datetime.now(dt.UTC)
    job = ListenImport(
        user_id=user.id,
        source=SEND_SOURCE,
        username=link.username,
        status="queued",
        window_from=None,
        window_to=now,
        progress={"total": await count_candidates(db, user.id, now)},
        stats={},
    )
    db.add(job)
    await db.commit()
    await enqueue_listen_import(db, job)
    return ListenImportOut.model_validate(job, from_attributes=True)


# --- ListenBrainz -----------------------------------------------------------------------


async def listenbrainz_out(db: DbDep, link: ListenBrainzLink | None) -> ListenBrainzStatusOut:
    if link is None:
        return ListenBrainzStatusOut(
            connected=False,
            username=None,
            enabled_at=None,
            sent=0,
            pending=0,
            last_submitted_at=None,
            paused=False,
            error=None,
        )
    return ListenBrainzStatusOut(
        connected=True,
        username=link.username,
        enabled_at=link.enabled_at,
        sent=link.sent_count,
        pending=await count_pending(db, link),
        last_submitted_at=link.last_submitted_at,
        paused=link.paused,
        error=link.last_error,
    )


@router.get("/listenbrainz", response_model=ListenBrainzStatusOut)
async def listenbrainz_status(db: DbDep, user: UserDep) -> ListenBrainzStatusOut:
    return await listenbrainz_out(db, await db.get(ListenBrainzLink, user.id))


@router.put(
    "/listenbrainz",
    response_model=ListenBrainzStatusOut,
    dependencies=[rate_limit("listenbrainz-token", limit=10, window=60)],
)
async def connect_listenbrainz(
    body: ListenBrainzTokenIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> ListenBrainzStatusOut:
    """Start (or resume, with a new token) scrobbling new Plex plays to ListenBrainz."""
    try:
        username = await ListenBrainzClient(
            http, settings.listenbrainz_api_url, body.token
        ).validate()
    except ScrobbleServiceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    if username is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "ListenBrainz didn't accept this token.")

    token_enc = cipher.encrypt(body.token, purpose=TOKEN_PURPOSE)
    link = await db.get(ListenBrainzLink, user.id)
    if link is None or link.username.lower() != username.lower():
        if link is not None:
            await db.delete(link)
            await db.flush()
        link = ListenBrainzLink(
            user_id=user.id,
            token_enc=token_enc,
            username=username,
            enabled_at=dt.datetime.now(dt.UTC),
            submitted_through_id=0,
            sent_count=0,
            paused=False,
        )
        db.add(link)
    else:  # same account, new token: keep going where it stopped
        link.token_enc = token_enc
        link.paused = False
        link.last_error = None
    await db.commit()
    await enqueue_listenbrainz([user.id])
    return await listenbrainz_out(db, link)


@router.delete("/listenbrainz", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_listenbrainz(db: DbDep, user: UserDep) -> Response:
    await db.execute(delete(ListenBrainzLink).where(ListenBrainzLink.user_id == user.id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
