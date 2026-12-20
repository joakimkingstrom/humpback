"""Syncs, music news, today in music, sonic neighbours and our own analysis's results, libraries
paired servers share, and pictures brought over from Plex."""

from __future__ import annotations

import asyncio
import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import select

from humpback import __version__
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    LibraryConnection,
    SyncRun,
)
from humpback.sync.runner import run_sync
from humpback.worker.base import app
from humpback.worker.history import enqueue_listen_counts, schedule_play_capture

log = logging.getLogger(__name__)

__all__ = [
    "bring_plex_pictures",
    "enqueue_news_refresh",
    "enqueue_plex_pictures",
    "enqueue_shared_library",
    "enqueue_sonic_file",
    "enqueue_sonic_scans",
    "enqueue_sonic_settings",
    "enqueue_today_refresh",
    "enqueue_track_neighbours",
    "harvest_track_neighbours",
    "read_sonic_file",
    "refresh_news",
    "refresh_shared_library",
    "refresh_today",
    "scan_sonic_neighbours",
    "sync_library",
    "write_sonic_settings",
]


# --- sync -------------------------------------------------------------------------------


@app.task(name="humpback.worker.sync_library", queue="sync")
async def sync_library(run_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_sync(db, http, get_settings(), run_id)
        run = await db.get(SyncRun, run_id, populate_existing=True)
        conn = await db.get(LibraryConnection, run.connection_id) if run else None
    if run is not None and run.status == "succeeded" and conn is not None:
        await enqueue_listen_counts([conn.user_id])  # new or changed items to match
        await enqueue_sonic_scans([conn.library_id], only_new=True)  # (a first one, at once)
        await schedule_play_capture()  # Plex's play history, for the import


# --- music news --------------------------------------------------------------------------


@app.periodic(cron="13 * * * *", periodic_id="news")
@app.task(name="humpback.worker.refresh_news", queue="maintenance", queueing_lock="news")
async def refresh_news(timestamp: int | None = None) -> None:
    """Every hour (while news is on): the feeds' new stories (humpback.news)."""
    from humpback import news

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        added = await news.refresh(db, http)
    if added:
        log.info("news: %s new stories", added)


async def enqueue_news_refresh() -> None:
    """Fetch the feeds now (a feed added, or news switched on)."""
    try:
        await refresh_news.defer_async()
    except AlreadyEnqueued:
        pass


# --- today in music ----------------------------------------------------------------------


@app.periodic(cron="23 4 * * *", periodic_id="today")
@app.task(name="humpback.worker.refresh_today", queue="maintenance", queueing_lock="today")
async def refresh_today(timestamp: int | None = None, days: list[str] | None = None) -> None:
    """Each night (while anyone has the widget): Today in music's events, films, number ones
    and artists' days, what's due of them (humpback.today)."""
    from humpback import today

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        done = await today.refresh(db, http, days)
    if any(done.values()):
        log.info("today in music: %s", done)


async def enqueue_today_refresh(days: list[str] | None = None) -> None:
    """Fetch what the widget is missing now (`days`: "MM-DD", the days whose events to fetch;
    yesterday, today and tomorrow when not given)."""
    try:
        await refresh_today.defer_async(days=days)
    except AlreadyEnqueued:
        pass


# --- sonic neighbours (Islands and Hubs) ------------------------------------------------


@app.task(name="humpback.worker.scan_sonic_neighbours", queue="maintenance")
async def scan_sonic_neighbours(library_id: int) -> None:
    """Ask Plex for each of a server's artists' sonic neighbours (humpback.sonic)."""
    from humpback import sonic

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        links = await sonic.scan(db, http, get_settings(), library_id)
    log.info("server %s: %s sonic neighbour links", library_id, links)
    if links:
        await enqueue_track_neighbours(library_id)


@app.task(name="humpback.worker.harvest_track_neighbours", queue="maintenance")
async def harvest_track_neighbours(library_id: int) -> None:
    """Take Plex's nearest tracks for a sample of each artist's tracks, a few minutes' worth
    at a time (humpback.sonic_tracks): queued after each artist scan, and by itself until
    every artist is done."""
    from humpback import sonic_tracks

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        done, left = await sonic_tracks.harvest(db, http, get_settings(), library_id)
    if done:
        log.info("server %s: track neighbours for %s artists, %s to go", library_id, done, left)
    if done and left:
        await enqueue_track_neighbours(library_id)


async def enqueue_track_neighbours(library_id: int) -> None:
    try:
        await harvest_track_neighbours.configure(
            queueing_lock=f"track-neighbours-{library_id}", lock=f"track-neighbours-{library_id}"
        ).defer_async(library_id=library_id)
    except AlreadyEnqueued:
        pass


async def enqueue_sonic_scans(library_ids: list[int], *, only_new: bool = False) -> None:
    """Queue a scan for these servers (`only_new`: only those never scanned)."""
    from humpback.db.models import SonicScan

    if only_new:
        async with get_sessionmaker()() as db:
            done = set(
                await db.scalars(
                    select(SonicScan.library_id).where(SonicScan.library_id.in_(library_ids))
                )
            )
        library_ids = [k for k in library_ids if k not in done]
    for library_id in library_ids:
        try:
            await scan_sonic_neighbours.configure(
                queueing_lock=f"sonic-{library_id}", lock=f"sonic-{library_id}"
            ).defer_async(library_id=library_id)
        except AlreadyEnqueued:
            pass


# --- our own sonic analysis (humpback-sonic's results file) ----------------------------------


@app.periodic(cron="37 * * * *", periodic_id="sonic-file")
@app.task(
    name="humpback.worker.read_sonic_file",
    queue="maintenance",
    queueing_lock="sonic-file",
    lock="sonic-file",
)
async def read_sonic_file(timestamp: int | None = None) -> None:
    """Every hour: what humpback-sonic has analysed since, matched to each server's tracks
    (humpback.sonic_file), and the tracks' places on the dials where there are new answers
    or tracks (humpback.sonic_dials). Nothing without its results file."""

    from sqlalchemy import select

    from humpback import (
        sonic_artists,
        sonic_dials,
        sonic_file,
        sonic_instruments,
        sonic_region,
        sonic_settings,
    )
    from humpback.db.models import SonicImport
    from humpback.federation import analysis as shared_analysis

    settings = get_settings()
    async with get_sessionmaker()() as db:
        # (What's most played changes too: the analyser's list of what to do first is kept up.)
        note = await sonic_settings.write(db, settings.sonic_db, settings.data_dir)
        # (No analyser: how fast this machine is, timed now and then instead, for whether
        # other servers' analysis is worth taking: humpback.federation.open_analysis.)
        from humpback import cpu_probe

        if note is None and await cpu_probe.due(db):
            log.info("this machine timed: %s", await cpu_probe.measure(db))
        await shared_analysis.tidy(db, settings.data_dir)
        from humpback.federation import open_analysis

        await open_analysis.tidy(db, settings.data_dir)
        from humpback import own_library as own_library_

        own_ = await own_library_.find(db)
        if own_ is not None:
            await open_analysis.agree(db, settings.data_dir, own_)
        await db.commit()
        done = await sonic_file.read(db, settings.sonic_db, settings.data_dir)
        for library_id, matched in done.items():
            log.info("server %s: %s tracks with our own sonic analysis", library_id, matched)
        for library_id in list(await db.scalars(select(SonicImport.library_id))):
            placed = await sonic_dials.place(db, settings.data_dir, library_id)
            for dial, tracks in placed.items():
                log.info("server %s: %s tracks placed on the %s dial", library_id, tracks, dial)
            drawn = await sonic_dials.draw(db, settings.data_dir, settings.sonic_db, library_id)
            for dial, tracks in drawn.items():
                log.info("server %s: the %s dial drawn along %s tracks", library_id, dial, tracks)
            heard = await sonic_instruments.hear(db, settings.sonic_db, library_id)
            if heard is not None:
                log.info("server %s: instruments heard in tracks %s times", library_id, heard)
        # (Which artists sound like which, for a library of our own: Plex isn't asked.)
        for library_id, links in (await sonic_artists.scan_due(db, settings.data_dir)).items():
            log.info("server %s: %s sonic neighbour links from our own analysis", library_id, links)
    # (For "sounds like these artists": worked out here so nobody waits for it.)
    await asyncio.to_thread(sonic_file.surroundings, settings.data_dir, sonic_region.KIND)


async def enqueue_sonic_file() -> None:
    """The hourly look, now (the model to go by was changed)."""
    try:
        await read_sonic_file.defer_async()
    except AlreadyEnqueued:
        pass


@app.task(
    name="humpback.worker.write_sonic_settings",
    queue="maintenance",
    queueing_lock="sonic-settings",
    lock="sonic-settings",
)
async def write_sonic_settings() -> None:
    """What's asked of the analyser, written beside its results file where it looks
    (humpback.sonic_settings): when it's changed in Settings."""
    from humpback import sonic_settings

    async with get_sessionmaker()() as db:
        note = await sonic_settings.write(db, get_settings().sonic_db, get_settings().data_dir)
    if note and note["problem"]:
        log.warning("the analyser's folder can't be written to: its settings stay as they were")


async def enqueue_sonic_settings() -> None:
    try:
        await write_sonic_settings.defer_async()
    except AlreadyEnqueued:
        pass


# --- libraries paired servers share with people here (humpback.federation.shared) -----------


@app.task(
    name="humpback.worker.refresh_shared_library", queue="maintenance", lock="shared-libraries"
)
async def refresh_shared_library(peer_id: int, always: bool = False) -> None:
    """One paired server's shared library: who it's shared with, and our copy of its
    catalogue if someone here has it and it has changed."""
    from humpback.db.models import Peer
    from humpback.federation import keys, shared
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        peer = await db.get(Peer, peer_id)
        if peer is None:
            return
        me = await keys.ours(db, token_cipher(settings))
        await db.commit()
        await shared.refresh(db, http, me, peer, always=always, data_dir=settings.data_dir)
    # (What it gave of its tracks' sound is copied in with ours, and placed on the dials.)
    try:
        await read_sonic_file.defer_async()
    except AlreadyEnqueued:
        pass


async def enqueue_shared_library(peer_id: int, *, always: bool = False) -> None:
    try:
        await refresh_shared_library.configure(
            queueing_lock=f"shared-library-{peer_id}-{int(always)}"
        ).defer_async(peer_id=peer_id, always=always)
    except AlreadyEnqueued:
        pass


# --- artists' pictures, brought over from Plex (humpback.own_import) ------------------------


@app.task(name="humpback.worker.bring_plex_pictures", queue="maintenance")
async def bring_plex_pictures(plex_id: int) -> None:
    """Fetch the pictures Plex has of the artists that are in the library of our own too."""
    from humpback import own_import, own_library
    from humpback.db.models import Library

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        own, plex = await own_library.find(db), await db.get(Library, plex_id)
        if own is None or plex is None:
            return
        done = await own_import.pictures_from_plex(db, get_settings(), http, own, plex)
        await own_import.pictures_fetched(db, plex_id, done)
        await db.commit()
    log.info("server %s: pictures of %s artists brought over", plex_id, done)


async def enqueue_plex_pictures(plex_id: int) -> None:
    try:
        await bring_plex_pictures.configure(queueing_lock=f"plex-pictures-{plex_id}").defer_async(
            plex_id=plex_id
        )
    except AlreadyEnqueued:
        pass
