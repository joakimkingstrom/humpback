"""Listening history: imports, Plex plays, listen counts, deleting scrobbles, ListenBrainz,
music requests' downloads, and the address database."""

from __future__ import annotations

import datetime as dt
import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    LibraryConnection,
    ListenBrainzLink,
    ListenImport,
    ScrobbleTarget,
    UserSectionSync,
)
from humpback.history import deleting, home_address
from humpback.history.geo import update_database as update_geoip_database
from humpback.history.lastfm_import import run_lastfm_import
from humpback.history.listen_counts import refresh_listen_counts
from humpback.history.listenbrainz import submit_pending
from humpback.history.listenbrainz_import import run_listenbrainz_import
from humpback.history.listenbrainz_send import run_listenbrainz_send
from humpback.history.maloja_import import run_maloja_import
from humpback.history.places import fill_places, refresh_public_addresses
from humpback.history.plex_capture import capture_plays
from humpback.history.scrobblers import submit_targets
from humpback.library_client import CONNECTION as OWN
from humpback.worker.base import app

log = logging.getLogger(__name__)

__all__ = [
    "capture_connections",
    "capture_plex_plays",
    "check_music_request_downloads",
    "delete_scrobbles",
    "deleting_scrobbles",
    "enqueue_delete_scrobbles",
    "enqueue_listen_counts",
    "enqueue_listen_import",
    "enqueue_listenbrainz",
    "import_lastfm",
    "import_listenbrainz",
    "import_maloja",
    "retry_listenbrainz",
    "schedule_play_capture",
    "send_listenbrainz_history",
    "submit_listenbrainz",
    "update_geoip",
    "update_listen_counts",
]


# --- listening history ------------------------------------------------------------------


@app.task(name="humpback.worker.import_lastfm", queue="imports")
async def import_lastfm(import_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_lastfm_import(db, http, get_settings(), import_id)
    await _after_import(import_id)


@app.task(name="humpback.worker.import_listenbrainz", queue="imports")
async def import_listenbrainz(import_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_listenbrainz_import(db, http, get_settings(), import_id)
    await _after_import(import_id)


@app.task(name="humpback.worker.import_maloja", queue="imports")
async def import_maloja(import_id: int) -> None:
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    async with httpx.AsyncClient() as http, get_sessionmaker()() as db:
        await run_maloja_import(db, http, token_cipher(settings), import_id)
    await _after_import(import_id)


@app.task(name="humpback.worker.send_listenbrainz_history", queue="imports")
async def send_listenbrainz_history(import_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_listenbrainz_send(db, http, get_settings(), import_id)


async def _after_import(import_id: int) -> None:
    async with get_sessionmaker()() as db:
        job = await db.get(ListenImport, import_id)
    if job is not None and job.status in ("succeeded", "failed"):  # stopped ones too
        await enqueue_listen_counts([job.user_id])


async def enqueue_listen_import(db: AsyncSession, job: ListenImport) -> None:
    """Queue a (new or resumed) import. One import per user runs at a time."""
    task = {
        "listenbrainz": import_listenbrainz,
        "maloja": import_maloja,
        "lb_send": send_listenbrainz_history,
    }.get(job.source, import_lastfm)  # (Last.fm's, and Libre.fm's)
    try:
        await task.configure(
            lock=f"import-user-{job.user_id}", queueing_lock=f"import-{job.id}"
        ).defer_async(import_id=job.id)
    except AlreadyEnqueued:
        pass  # already waiting to run


async def capture_connections(db: AsyncSession) -> list[LibraryConnection]:
    """Connections to read Plex play history through (after each sync of a Plex server, so
    its plays are here when the library is brought over).

    Per server, the owner's connection sees every account's plays, so it's the only one
    used when the owner has connected. Otherwise each user's own connection is read. A
    connection waits until its libraries have had a full sync (names come from there).
    """
    connections = [
        conn
        for conn in await db.scalars(select(LibraryConnection))
        if conn.music_section_keys and conn.connection_kind != OWN
    ]
    synced: dict[int, set[str]] = {}
    for row in await db.scalars(
        select(UserSectionSync).where(UserSectionSync.last_full_sync_at.is_not(None))
    ):
        synced.setdefault(row.connection_id, set()).add(row.section_key)
    by_server: dict[int, list[LibraryConnection]] = {}
    for conn in connections:
        by_server.setdefault(conn.library_id, []).append(conn)
    chosen = []
    for group in by_server.values():
        owners = [conn for conn in group if conn.is_owner]
        for conn in owners or group:
            if set(conn.music_section_keys) <= synced.get(conn.id, set()):
                chosen.append(conn)
    return chosen


@app.task(name="humpback.worker.capture_plex_plays", queue="history")
async def capture_plex_plays(connection_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        conn = await db.get(LibraryConnection, connection_id)
        if conn is None or not conn.music_section_keys:
            return
        result = await capture_plays(db, http, get_settings(), conn)
        await db.commit()
    if result.added:
        log.info("captured %d Plex plays via connection %s", result.added, connection_id)
        await enqueue_listenbrainz(list(result.earliest))
        await enqueue_listen_counts(list(result.earliest))
    for section, error in result.errors.items():
        log.warning("play history of section %s via %s: %s", section, connection_id, error)


@app.task(name="humpback.worker.update_listen_counts", queue="history")
async def update_listen_counts(user_id: int) -> None:
    """Re-match a user's listens to the library (see history.listen_counts)."""
    async with get_sessionmaker()() as db:
        await refresh_listen_counts(db, user_id)
        await db.commit()


@app.task(name="humpback.worker.delete_scrobbles", queue="history")
async def delete_scrobbles(user_id: int, source: str | None) -> None:
    """Delete a user's scrobbles from one source, or all of them (see history.store)."""
    async with get_sessionmaker()() as db:
        deleted = await deleting.delete_scrobbles(db, user_id, source)
    log.info("deleted %d scrobbles (%s) of user %s", deleted, source or "all", user_id)


def _deleting(user_id: int) -> str:
    return f"delete-scrobbles-{user_id}"


async def enqueue_delete_scrobbles(user_id: int, source: str | None) -> bool:
    """Queue deleting a user's scrobbles. False if a deletion of theirs is already waiting."""
    try:
        await delete_scrobbles.configure(
            lock=_deleting(user_id), queueing_lock=_deleting(user_id)
        ).defer_async(user_id=user_id, source=source)
    except AlreadyEnqueued:
        return False
    return True


async def deleting_scrobbles(db: AsyncSession, user_id: int) -> bool:
    """Whether a deletion of the user's scrobbles is waiting or under way."""
    found = await db.scalar(
        text(
            "SELECT 1 FROM procrastinate_jobs WHERE lock = :lock"
            " AND status IN ('todo', 'doing') LIMIT 1"
        ),
        {"lock": _deleting(user_id)},
    )
    return found is not None


async def enqueue_listen_counts(user_ids: list[int]) -> None:
    for user_id in set(user_ids):
        try:
            await update_listen_counts.configure(
                lock=f"listen-counts-{user_id}", queueing_lock=f"listen-counts-{user_id}"
            ).defer_async(user_id=user_id)
        except AlreadyEnqueued:
            pass  # one is already waiting and will see the latest listens


async def schedule_play_capture() -> int:
    """Queue a play-history read for every connection that should be read. Returns count."""
    async with get_sessionmaker()() as db:
        connections = await capture_connections(db)
    queued = 0
    for conn in connections:
        try:
            await capture_plex_plays.configure(
                lock=f"capture-server-{conn.library_id}", queueing_lock=f"capture-us-{conn.id}"
            ).defer_async(connection_id=conn.id)
            queued += 1
        except AlreadyEnqueued:
            pass
    return queued


@app.task(name="humpback.worker.submit_listenbrainz", queue="history")
async def submit_listenbrainz(user_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        result = await submit_pending(db, http, get_settings(), user_id)
        # The other scrobble services (Maloja, Koito, Libre.fm…), each on its own.
        others = await submit_targets(db, http, get_settings(), user_id)
    if result.sent or result.skipped:
        log.info(
            "ListenBrainz: sent %d, skipped %d for user %s", result.sent, result.skipped, user_id
        )
    if result.error:
        log.warning("ListenBrainz submission for user %s: %s", user_id, result.error)
    for target_id, other in others.items():
        if other.error:
            log.warning("Scrobble target %s for user %s: %s", target_id, user_id, other.error)


async def enqueue_listenbrainz(user_ids: list[int] | None = None) -> int:
    """Queue scrobbling (ListenBrainz and the other services) for these users (default:
    everyone with somewhere to send plays)."""
    async with get_sessionmaker()() as db:
        query = select(ListenBrainzLink.user_id).where(ListenBrainzLink.paused.is_(False))
        others = select(ScrobbleTarget.user_id).where(ScrobbleTarget.paused.is_(False))
        if user_ids is not None:
            query = query.where(ListenBrainzLink.user_id.in_(user_ids))
            others = others.where(ScrobbleTarget.user_id.in_(user_ids))
        linked = sorted(set(await db.scalars(query)) | set(await db.scalars(others)))
    for user_id in linked:
        try:
            await submit_listenbrainz.configure(
                lock=f"listenbrainz-user-{user_id}", queueing_lock=f"listenbrainz-{user_id}"
            ).defer_async(user_id=user_id)
        except AlreadyEnqueued:
            pass
    return len(linked)


@app.periodic(cron="7-59/15 * * * *", periodic_id="music-request-downloads")
@app.task(
    name="humpback.worker.check_music_request_downloads",
    queue="maintenance",
    queueing_lock="music-request-downloads",
)
async def check_music_request_downloads(timestamp: int | None = None) -> None:
    """Every 15 minutes: approved albums Lidarr has downloaded (see
    humpback.music_requests.check_downloads)."""
    from humpback import music_requests

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        done = await music_requests.check_downloads(
            db, http, get_settings(), dt.datetime.now(dt.UTC)
        )
    if done:
        log.info("%d requested albums downloaded", done)


@app.periodic(cron="*/15 * * * *", periodic_id="retry-listenbrainz")
@app.task(
    name="humpback.worker.retry_listenbrainz",
    queue="maintenance",
    queueing_lock="retry-listenbrainz",
)
async def retry_listenbrainz(timestamp: int) -> None:
    """Every 15 minutes: send anything a failed submission left behind."""
    await enqueue_listenbrainz()


@app.periodic(cron="40 * * * *", periodic_id="update-geoip")
@app.task(name="humpback.worker.update_geoip", queue="maintenance", queueing_lock="update-geoip")
async def update_geoip(timestamp: int) -> None:
    """Hourly check (a no-op while the copy is fresh): fetch the IP location database when
    it's missing or a month old, so a new install has locations within the hour."""
    settings = get_settings()
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await update_geoip_database(http, settings)
        # Places for the listens map: the servers' own locations (for home-network plays),
        # then any plays not placed yet.
        await refresh_public_addresses(db, http, settings)
        await home_address.refresh(db, http)
        await fill_places(db, settings)
