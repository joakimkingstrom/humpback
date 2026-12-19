"""Background job runner (procrastinate, backed by Postgres) and job scheduling helpers."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

import httpx
from procrastinate import App, PsycopgConnector
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__, release_covers, sharing
from humpback.artist_countries import look_up as look_up_artist_countries
from humpback.artwork.folders import check_server as check_folder_mapping
from humpback.artwork.folders import write_queued as write_queued_folder
from humpback.artwork.jobs import run_job as run_artwork_job
from humpback.artwork.packs import remove_old_files
from humpback.artwork.service import remove_old_uploads
from humpback.auth.sessions import delete_expired_sessions
from humpback.config import get_settings
from humpback.cover_colours import colour_covers
from humpback.db import get_sessionmaker
from humpback.db.instance import get_library_settings, record_worker_heartbeat
from humpback.db.models import (
    ArtworkJob,
    FileScan,
    Library,
    LibraryConnection,
    ListenBrainzLink,
    ListenImport,
    LiveSettings,
    Playlist,
    ScrobbleTarget,
    SyncRun,
    TagChangeSet,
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
from humpback.job_list import close_abandoned
from humpback.library_client import CONNECTION as OWN
from humpback.library_images import trim_cache as trim_images
from humpback.player.transcode import trim_cache as trim_transcodes
from humpback.playlists.service import build as build_playlist_in_plex
from humpback.previews import trim_cache as trim_preview_cache
from humpback.releases import look_up as look_up_releases
from humpback.sync.popularity import recompute_popularity
from humpback.sync.runner import run_sync
from humpback.tags.apply import run_change_set as run_tag_change_set
from humpback.tags.scan import run_scan as run_file_scan

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running")
# A running sync updates its progress at least every page; silence this long means the
# worker died mid-run.
STALE_AFTER = dt.timedelta(minutes=30)


def _connector() -> PsycopgConnector:
    return PsycopgConnector(conninfo=get_settings().libpq_url)


app = App(connector=_connector(), import_paths=["humpback.worker"])


def queues() -> list[str]:
    """The queues the worker runs: its own tasks' (not the echo's, humpback.echo_jobs, whose
    queue it leaves alone)."""
    return sorted({task.queue for task in app.tasks.values()})


# --- sync -------------------------------------------------------------------------------


@app.task(queue="sync")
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
@app.task(queue="maintenance", queueing_lock="news")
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
@app.task(queue="maintenance", queueing_lock="today")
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


@app.task(queue="maintenance")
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


@app.task(queue="maintenance")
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
@app.task(queue="maintenance", queueing_lock="sonic-file", lock="sonic-file")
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


@app.task(queue="maintenance", queueing_lock="sonic-settings", lock="sonic-settings")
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


@app.task(queue="maintenance", lock="shared-libraries")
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


@app.task(queue="maintenance")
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


# --- metadata: lookups, paired servers' answers and the rules (humpback.claims) -------------


@app.task(queue="files")
async def retake_metadata() -> None:
    """The library built from the tags again, with what's taken in on top by the rules as
    they are now (humpback.take_in)."""
    from humpback import own_library, take_in

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None or not own.local_path_prefix:
            return
        counts = await take_in.retake(db, own)
    log.info("Metadata taken in: %s", counts)
    # (Written into the files too, when that's what's chosen.)
    await enqueue_write_known_tags("after")


async def enqueue_retake_metadata() -> None:
    """(One at a time, and never while the folder is being scanned.)"""
    from humpback import own_library

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
    if own is None:
        return
    try:
        await retake_metadata.configure(
            lock=f"folders-{own.id}", queueing_lock="retake-metadata"
        ).defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="2 * * * *", periodic_id="release-claims")
@app.task(queue="maintenance", queueing_lock="release-claims")
async def look_up_release_claims(timestamp: int | None = None) -> None:
    """Hourly: the library's releases asked about on MusicBrainz (kind, first release date,
    label, genres, titles), a few hundred an hour; those a paired server answered aren't
    asked about."""
    from humpback import claims

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await claims.look_up(db, http)
    if done:
        log.info("Asked MusicBrainz about %d releases", done)
        await enqueue_retake_metadata()


@app.periodic(cron="32 * * * *", periodic_id="take-metadata")
@app.task(queue="maintenance", queueing_lock="take-metadata")
async def take_metadata(timestamp: int | None = None) -> None:
    """Hourly, and when a paired server's metadata is turned on: what this server would
    otherwise ask MusicBrainz is asked of the paired servers it takes metadata from, and
    some of what they said before is checked against MusicBrainz
    (humpback.federation.metadata)."""
    from humpback import claims
    from humpback.db.models import Peer
    from humpback.federation import keys, metadata, open_network, standing
    from humpback.security.crypto import token_cipher

    taken = 0
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        me = await keys.ours(db, token_cipher(get_settings()))
        await db.commit()
        for peer_id in await claims.taking(db):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                taken += await metadata.take(db, http, me, peer)
        checked, stopped = await metadata.check(db, http)
        # The open network's answers: a few of each server's a day, to see what it's worth.
        if await open_network.is_on(db):
            judged, left_out = await standing.check(db, http)
            agreed = await standing.agree(db)
            await db.commit()
            # Similar artists, styles and moods several servers with standing say alike.
            from humpback.federation import said

            await said.tidy(db)
            filled = await said.apply(db)
            await db.commit()
            if any(filled.values()):
                log.info("open network: filled from what servers agree on: %s", filled)
            # ...and how popular tracks are, where they say about the same.
            from humpback.federation import popularity

            await popularity.tidy(db)
            numbered = await popularity.apply(db)
            await db.commit()
            if numbered:
                log.info("open network: popularity agreed for %d tracks", numbered)
            # ...and how sources rate albums, where servers say about the same.
            from humpback.federation import album_ratings as network_ratings

            await network_ratings.tidy(db)
            rated = await network_ratings.apply(db)
            await db.commit()
            if rated:
                log.info("open network: album ratings agreed for %d albums", rated)
            # ...and what listeners taught the dials, where servers point the same way.
            from humpback.federation import open_dials

            directions = await open_dials.apply(db, get_settings().data_dir)
            await db.commit()
            if directions:
                log.info("open network: dial directions agreed for %d dials", directions)
            # Texts taken from the network: a few held up against the source itself.
            from humpback.federation import texts

            await texts.tidy(db)
            await db.commit()
            texts_judged, texts_stopped = await texts.check(db, http)
            if texts_judged or texts_stopped:
                log.info(
                    "open network: %d texts held up against the source, stopped: %s",
                    texts_judged,
                    ", ".join(texts_stopped) or "none",
                )
            if judged or agreed:
                log.info(
                    "open network: %d answers asked of the source, %d servers stopped, "
                    "%d answers agreed or no longer",
                    judged, len(left_out), agreed,
                )  # fmt: skip
                await enqueue_retake_metadata()
    if taken or checked:
        log.info("Metadata from paired servers: %d answers taken, %d checked", taken, checked)
    if taken or stopped:
        await enqueue_retake_metadata()


async def enqueue_take_metadata() -> None:
    try:
        await take_metadata.defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="52 * * * *", periodic_id="take-from-friends")
@app.task(queue="maintenance", queueing_lock="take-from-friends")
async def take_from_friends(timestamp: int | None = None) -> None:
    """Hourly, and when taking is turned on or off for a paired server: what's asked of the
    paired servers it's taken from: the sound analysis of the library's recordings nothing
    has analysed yet (humpback.federation.friends_analysis), their word on similar
    artists, styles, moods and popularity where the library has none
    (humpback.federation.friends_words), filled in where it's wanted, the texts and albums'
    ratings the library has none of (humpback.federation.friends_texts), a few of the texts
    then held up against the source, once a day what their listeners taught the dials
    (humpback.federation.friends_dials), the gigs their people share
    (humpback.federation.friends_gigs), their records for the figures and the map
    (humpback.federation.friends_figures), and the artists' pictures their people chose,
    counted for what's popular (humpback.federation.friends_pictures), and artists with no
    picture of their own given the popular one (humpback.round_art), and the album covers
    they give, albums with none here given one (humpback.federation.friends_artwork)."""
    from humpback import round_art
    from humpback.db.models import Peer
    from humpback.federation import (
        friends,
        friends_analysis,
        friends_artwork,
        friends_dials,
        friends_figures,
        friends_gigs,
        friends_offer,
        friends_pictures,
        friends_texts,
        friends_words,
        keys,
    )
    from humpback.federation import popularity as popularity_
    from humpback.federation import said as said_
    from humpback.federation import texts as texts_
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    taken = said = written = dials = shows = figures = pictures = covers_said = 0
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        me = await keys.ours(db, token_cipher(settings))
        await db.commit()
        # What each paired server has on offer, whatever is taken from it.
        for paired in list(await db.scalars(select(Peer))):
            await friends_offer.ask(db, http, me, paired)
            await db.commit()
        for peer_id in await friends.taking(db, friends.ANALYSIS):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                taken += await friends_analysis.take(db, http, settings.data_dir, me, peer)
        for peer_id in await friends.taking(db, friends.SAID):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                said += await friends_words.take(db, http, me, peer)
        await friends_words.tidy(db)
        filled = await said_.apply(db)
        numbered = await popularity_.apply(db)
        await db.commit()
        for peer_id in await friends.taking(db, friends.TEXTS):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                written += await friends_texts.take(db, http, me, peer)
        judged, stopped = await texts_.check(db, http, paired=True)
        for peer_id in await friends.taking(db, friends.DIALS):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                dials += await friends_dials.take(db, http, settings.data_dir, me, peer)
        for peer_id in await friends.taking(db, friends.GIGS):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                shows += await friends_gigs.take(db, http, me, peer)
        for peer_id in await friends.taking(db, friends.FIGURES):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                figures += await friends_figures.take(db, http, me, peer)
        for peer_id in await friends.taking(db, friends.PICTURES):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                pictures += await friends_pictures.take(db, http, me, peer)
        counted = await friends_pictures.recount(db, settings)
        await db.commit()
        for peer_id in await friends.taking(db, friends.ARTWORK):
            peer = await db.get(Peer, peer_id)
            if peer is not None:
                covers_said += await friends_artwork.take(db, http, me, peer)
        covers_filled = await friends_artwork.fill(db, http, settings, me)
        rounded = await round_art.fill(db, http, settings)
    if taken:
        log.info("Analysis from paired servers: %d tracks", taken)
    if dials:
        log.info("Dials from paired servers: %d directions", dials)
    if shows:
        log.info("Gigs from paired servers: %d in new records", shows)
    if figures:
        log.info("Figures from paired servers: %d new records", figures)
    if pictures:
        log.info("Pictures from paired servers: %d artists; %d counted", pictures, counted)
    if covers_said or covers_filled:
        log.info(
            "Album covers from paired servers: %d albums offered; %d without one given one",
            covers_said, covers_filled,
        )  # fmt: skip
    if rounded:
        log.info("Round pictures picked by the library's setting: %d artists", rounded)
    if written or judged or stopped:
        log.info(
            "Texts and ratings from paired servers: %d put in, %d held up against the source, "
            "stopped: %s",
            written, judged, ", ".join(stopped) or "none",
        )  # fmt: skip
    if said or any(filled.values()) or numbered:
        log.info(
            "Paired servers' word: %d keys taken; filled %s, popularity of %d tracks",
            said, filled, numbered,
        )  # fmt: skip


async def enqueue_take_from_friends() -> None:
    try:
        await take_from_friends.defer_async()
    except AlreadyEnqueued:
        pass


@app.task(queue="maintenance", queueing_lock="round-pictures")
async def round_pictures() -> None:
    """Round pictures picked by the library's setting, now: after an admin had them all
    picked again (otherwise hourly, with take_from_friends)."""
    from humpback import round_art

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        given = await round_art.fill(db, http, get_settings())
    if given:
        log.info("Round pictures picked by the library's setting: %d artists", given)


async def enqueue_round_pictures() -> None:
    try:
        await round_pictures.defer_async()
    except AlreadyEnqueued:
        pass


# How many of a server's answers one run checks (about ten minutes) before the next takes over.
CHECK_RUN = 500


@app.task(queue="maintenance", queueing_lock="check-metadata")
async def check_metadata() -> None:
    """When an admin asks for everything a paired server gave to be checked: its answers
    asked of MusicBrainz one by one, run after run until none is left
    (humpback.federation.metadata.check_all)."""
    from sqlalchemy import select

    from humpback.db.models import Claim
    from humpback.federation import metadata

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        checked, stopped = await metadata.check(db, http, limit=CHECK_RUN)
        left = await db.scalar(select(func.count()).select_from(Claim).where(Claim.spot == "due"))
    if checked:
        log.info("Checked %d of paired servers' answers against MusicBrainz", checked)
        # (An answer that didn't match has MusicBrainz's in its place: put on the library.)
        await enqueue_retake_metadata()
    if stopped:
        log.warning("Metadata from %d paired servers stopped", len(stopped))
    # (None checked: MusicBrainz is busy or there's no contact set; the hourly run goes on.)
    if left and checked:
        await enqueue_check_metadata(later=True)


async def enqueue_check_metadata(*, later: bool = False) -> None:
    try:
        # (The run that asks for the next one still holds the lock: it's put a moment on.)
        job = check_metadata.configure(schedule_in={"seconds": 5}) if later else check_metadata
        await job.defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="47 * * * *", periodic_id="shared-libraries")
@app.task(queue="maintenance", queueing_lock="shared-libraries")
async def refresh_shared_libraries(timestamp: int | None = None) -> None:
    """Every hour: each paired server asked what it shares with people here, and whether
    its library has changed."""
    from sqlalchemy import select

    from humpback.db.models import Peer

    async with get_sessionmaker()() as db:
        peers = list(await db.scalars(select(Peer.id).order_by(Peer.id)))
    for peer_id in peers:
        await enqueue_shared_library(peer_id)


@app.task(queue="maintenance", lock="new-music")
async def act_on_new_music(library_id: int) -> None:
    """After a scan of the music folders: the owner's automatic actions for artists and albums
    new in the library (see humpback.new_music)."""
    from humpback import new_music

    async with get_sessionmaker()() as db:
        done = await new_music.act(db, get_settings(), library_id)
    if done:
        log.info("new music on server %s: %s", library_id, done)


async def enqueue_new_music(library_id: int) -> None:
    try:
        await act_on_new_music.configure(queueing_lock=f"new-music-{library_id}").defer_async(
            library_id=library_id
        )
    except AlreadyEnqueued:
        pass


async def enqueue_sync(
    db: AsyncSession, conn: LibraryConnection, kind: str, trigger: str
) -> SyncRun:
    """Queue a sync for one user's server connection, unless one is already pending.

    A pending incremental sync is upgraded when a full one is asked for. Syncs for the
    same server never run at the same time (procrastinate lock), whoever started them.
    """
    existing = await db.scalar(
        select(SyncRun)
        .where(SyncRun.connection_id == conn.id, SyncRun.status.in_(ACTIVE))
        .order_by(SyncRun.id.desc())
        .limit(1)
    )
    if existing is not None:
        if kind == "full" and existing.kind != "full" and existing.status == "queued":
            existing.kind = "full"
            await db.commit()
        return existing

    run = SyncRun(connection_id=conn.id, kind=kind, trigger=trigger, status="queued")
    db.add(run)
    await db.commit()
    try:
        await sync_library.configure(
            lock=f"sync-server-{conn.library_id}", queueing_lock=f"sync-us-{conn.id}"
        ).defer_async(run_id=run.id)
    except AlreadyEnqueued:
        run.status = "failed"
        run.error = "Another sync was already queued."
        await db.commit()
    return run


@app.task(queue="maintenance", queueing_lock="recompute-popularity")
async def recompute_all_popularity() -> None:
    """Re-score albums and artists on every server after the popularity settings change."""
    async with get_sessionmaker()() as db:
        settings = await get_library_settings(db)
        for library_id in list(await db.scalars(select(Library.id))):
            await recompute_popularity(db, library_id, settings)
            await db.commit()


async def enqueue_popularity_recompute() -> None:
    try:
        await recompute_all_popularity.defer_async()
    except AlreadyEnqueued:
        pass  # one is already waiting and will use the latest settings


# --- listening history ------------------------------------------------------------------


@app.task(queue="imports")
async def import_lastfm(import_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_lastfm_import(db, http, get_settings(), import_id)
    await _after_import(import_id)


@app.task(queue="imports")
async def import_listenbrainz(import_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_listenbrainz_import(db, http, get_settings(), import_id)
    await _after_import(import_id)


@app.task(queue="imports")
async def import_maloja(import_id: int) -> None:
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    async with httpx.AsyncClient() as http, get_sessionmaker()() as db:
        await run_maloja_import(db, http, token_cipher(settings), import_id)
    await _after_import(import_id)


@app.task(queue="imports")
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


@app.task(queue="history")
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


@app.task(queue="history")
async def update_listen_counts(user_id: int) -> None:
    """Re-match a user's listens to the library (see history.listen_counts)."""
    async with get_sessionmaker()() as db:
        await refresh_listen_counts(db, user_id)
        await db.commit()


@app.task(queue="history")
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


@app.task(queue="history")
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
@app.task(queue="maintenance", queueing_lock="music-request-downloads")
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
@app.task(queue="maintenance", queueing_lock="retry-listenbrainz")
async def retry_listenbrainz(timestamp: int) -> None:
    """Every 15 minutes: send anything a failed submission left behind."""
    await enqueue_listenbrainz()


@app.periodic(cron="40 * * * *", periodic_id="update-geoip")
@app.task(queue="maintenance", queueing_lock="update-geoip")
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


# --- artwork ------------------------------------------------------------------------------


@app.task(queue="artwork")
async def artwork_job(job_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_artwork_job(db, http, get_settings(), job_id)


async def enqueue_artwork_job(job: ArtworkJob) -> None:
    """Queue an artwork job. One runs per server at a time."""
    try:
        await artwork_job.configure(
            lock=f"artwork-server-{job.library_id}", queueing_lock=f"artwork-job-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


# --- playlists ----------------------------------------------------------------------------


@app.task(queue="playlists")
async def build_playlist(playlist_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await build_playlist_in_plex(db, http, get_settings(), playlist_id)


async def enqueue_playlist_build(playlist: Playlist) -> None:
    """Queue a rebuild. One build per user's server at a time, so the library isn't flooded."""
    try:
        await build_playlist.configure(
            lock=f"playlists-us-{playlist.connection_id}",
            queueing_lock=f"playlist-{playlist.id}",
        ).defer_async(playlist_id=playlist.id)
    except AlreadyEnqueued:
        pass


async def schedule_due_playlists(now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        due = list(
            await db.scalars(
                select(Playlist).where(
                    Playlist.schedule != "manual",
                    Playlist.next_run_at <= now,
                    Playlist.status.not_in(ACTIVE),
                )
            )
        )
        for playlist in due:
            playlist.status = "queued"
        await db.commit()
    for playlist in due:
        await enqueue_playlist_build(playlist)
    return len(due)


@app.periodic(cron="*/10 * * * *", periodic_id="refresh-playlists")
@app.task(queue="maintenance", queueing_lock="refresh-playlists")
async def refresh_playlists(timestamp: int) -> None:
    await schedule_due_playlists()


# --- music folders (only the worker mounts them) -------------------------------------------


@app.task(queue="artwork")
async def save_artist_folder(library_id: int, item_key: int) -> None:
    async with get_sessionmaker()() as db:
        await write_queued_folder(db, get_settings().data_dir, library_id, item_key)


@app.task(queue="artwork", queueing_lock="artist-jpg")
async def write_artist_pictures(library_id: int) -> None:
    """Every artist's current picture as artist.jpg in their folder (humpback.artist_jpg)."""
    from humpback import artist_jpg

    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await artist_jpg.write_all(db, server, get_settings().data_dir)


async def enqueue_artist_pictures(library_id: int) -> None:
    try:
        await write_artist_pictures.configure(lock=f"folders-{library_id}").defer_async(
            library_id=library_id
        )
    except AlreadyEnqueued:
        pass


@app.task(queue="artwork", queueing_lock="cover-jpg")
async def write_album_covers(library_id: int) -> None:
    """Every cover chosen here as cover.jpg in its album's folder (humpback.cover_jpg)."""
    from humpback import cover_jpg

    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await cover_jpg.write_all(db, server, get_settings().data_dir)


async def enqueue_album_covers(library_id: int) -> None:
    try:
        await write_album_covers.configure(lock=f"folders-{library_id}").defer_async(
            library_id=library_id
        )
    except AlreadyEnqueued:
        pass


async def enqueue_folder_save(library_id: int, item_key: int) -> None:
    """Write a queued image as artist.jpg (a newer image for the same artist replaces it)."""
    try:
        await save_artist_folder.configure(
            lock=f"folders-{library_id}", queueing_lock=f"folder-{library_id}-{item_key}"
        ).defer_async(library_id=library_id, item_key=item_key)
    except AlreadyEnqueued:
        pass


@app.task(queue="artwork")
async def check_artist_folders(library_id: int) -> None:
    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await check_folder_mapping(db, server)


async def enqueue_folder_check(library_id: int) -> None:
    try:
        await check_artist_folders.configure(
            lock=f"folders-{library_id}", queueing_lock=f"folder-check-{library_id}"
        ).defer_async(library_id=library_id)
    except AlreadyEnqueued:
        pass


@app.task(queue="files")
async def scan_music_files(scan_id: int) -> None:
    async with get_sessionmaker()() as db:
        await run_file_scan(db, scan_id)
        scan = await db.get(FileScan, scan_id, populate_existing=True)
        server = await db.get(Library, scan.library_id) if scan else None
    if scan is not None and scan.status == "succeeded" and server and server.kind == "own":
        # (A library of our own: what the scan found new gets the actions on import.)
        await enqueue_new_music(server.id)


async def enqueue_file_scan(scan: FileScan) -> None:
    try:
        await scan_music_files.configure(
            lock=f"folders-{scan.library_id}", queueing_lock=f"file-scan-{scan.id}"
        ).defer_async(scan_id=scan.id)
    except AlreadyEnqueued:
        pass


async def schedule_due_folder_scans(now: dt.datetime | None = None) -> int | None:
    """Queue the scheduled scan of the library's own folders, when some are due: of them all
    when they all are, else of the first that is (the next follows at the next look).
    Nothing while a scan is waiting or under way. Returns the scan queued."""
    from humpback import music_folders, own_library

    now = now or dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return None
        busy = await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == own.id,
                FileScan.kind.in_(("scan", "quick")),
                FileScan.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if busy is not None:
            return None
        every = dt.timedelta(hours=await own_library.scan_every(db))
        due, everything = await music_folders.due(db, own, every, now)
        # (Read quickly at first, and Get started not closed for a while: the rest now. Not
        # again after that failed: then it waits for the schedule, and the admins are told.)
        quickly = await own_library.read_quickly(db, own.id)
        last = await db.scalar(
            select(FileScan.params)
            .where(FileScan.library_id == own.id, FileScan.kind == "scan")
            .order_by(FileScan.id.desc())
            .limit(1)
        )
        failed = bool((last or {}).get("gave_up"))
        if quickly is not None and now - quickly >= own_library.QUICK_WAIT and not failed:
            due, everything = [0], True
        if not due:
            return None
        scan = FileScan(
            library_id=own.id,
            folder_id=None if everything else due[0],
            status="queued",
            params={"by": "schedule"},
        )
        db.add(scan)
        await db.commit()
        await db.refresh(scan)
        await enqueue_file_scan(scan)
        return scan.id


@app.periodic(cron="3-59/5 * * * *", periodic_id="schedule-folder-scans")
@app.task(queue="maintenance", queueing_lock="schedule-folder-scans")
async def schedule_folder_scans(timestamp: int) -> None:
    """Every 5 minutes: the scheduled scan of the music folders scanned automatically, when
    it's due (how often is set on Settings → Library → Folders)."""
    if (scan_id := await schedule_due_folder_scans()) is not None:
        log.info("queued the scheduled folder scan %d", scan_id)


async def look_at_music_folders() -> list[int]:
    """Look at the folders inside the library's own music folders (not at their files), and
    queue a small scan of those that have changed (humpback.tags.look). Nothing while a scan
    is waiting or under way. Returns the scans queued."""
    from humpback import own_library
    from humpback.tags import look

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return []
        busy = await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == own.id,
                FileScan.kind.in_(("scan", look.KIND)),
                FileScan.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if busy is not None:
            return []
        scans = await look.look(db, own)
        for scan in scans:
            await enqueue_file_scan(scan)
        return [scan.id for scan in scans]


@app.periodic(cron="* * * * *", periodic_id="look-at-music-folders")
@app.task(queue="maintenance", queueing_lock="look-at-music-folders")
async def look_at_folders(timestamp: int) -> None:
    """Every minute: which folders in the music folders have changed, told from the folders
    alone; those are read by a small scan."""
    if scans := await look_at_music_folders():
        log.info("queued a quick scan of what changed: %s", scans)


@app.task(queue="files")
async def identify_music_files(job_id: int) -> None:
    from humpback.tags.identify import run_identify

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_identify(db, http, get_settings(), job_id)


async def enqueue_identify(job: FileScan) -> None:
    """Identify files by sound. Reads files only, so it may run beside scans and edits."""
    try:
        await identify_music_files.configure(
            lock=f"identify-{job.library_id}", queueing_lock=f"identify-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(queue="files")
async def plan_renames(job_id: int) -> None:
    from humpback.tags.rename import run_rename_plan

    async with get_sessionmaker()() as db:
        await run_rename_plan(db, job_id)


async def enqueue_rename_plan(job: FileScan) -> None:
    """A dry run of renaming files (reads folders; waits for scans and edits)."""
    try:
        await plan_renames.configure(
            lock=f"folders-{job.library_id}", queueing_lock=f"rename-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(queue="files")
async def find_duplicates(job_id: int) -> None:
    from humpback.tags.duplicates import run_duplicates

    async with get_sessionmaker()() as db:
        await run_duplicates(db, get_settings(), job_id)


async def enqueue_duplicates(job: FileScan) -> None:
    """Finding duplicate files (fingerprints the candidates; waits for scans and edits)."""
    try:
        await find_duplicates.configure(
            lock=f"folders-{job.library_id}", queueing_lock=f"dupes-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(queue="files")
async def look_up_lyrics(job_id: int) -> None:
    from humpback.tags.lyrics import run_lookup

    async with (
        httpx.AsyncClient() as http,
        get_sessionmaker()() as db,
    ):
        await run_lookup(db, http, get_settings(), job_id)


async def enqueue_lyrics_lookup(job: FileScan) -> None:
    """Looking up lyrics (mostly waiting on LRCLIB: its own lock, so scans aren't held up)."""
    try:
        await look_up_lyrics.configure(
            lock=f"lyrics-{job.library_id}", queueing_lock=f"lyrics-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(queue="files")
async def apply_tag_changes(set_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_tag_change_set(db, http, get_settings(), set_id)


@app.task(queue="files")
async def read_every_tag(library_id: int, file_ids: list[int]) -> None:
    from humpback.tags.editor import read_every_tag as read

    async with get_sessionmaker()() as db:
        await read(db, library_id, file_ids)


async def enqueue_every_tag(library_id: int, file_ids: list[int]) -> None:
    """Every tag of the files the tag editor has open, read for it (not a scan: no lock)."""
    await read_every_tag.defer_async(library_id=library_id, file_ids=file_ids)


async def enqueue_tag_changes(change_set: TagChangeSet) -> None:
    """Apply an edit. One file job per server at a time (scans and edits don't overlap)."""
    try:
        await apply_tag_changes.configure(
            lock=f"folders-{change_set.library_id}", queueing_lock=f"tag-set-{change_set.id}"
        ).defer_async(set_id=change_set.id)
    except AlreadyEnqueued:
        pass


@app.task(queue="maintenance", queueing_lock="write-known-tags")
async def write_known_tags(reason: str = "asked", user_id: int | None = None) -> None:
    """Write what the library knows into the files, by the settings (humpback.tags.writing):
    asked for ("Write now"), or after a scan or lookups when that's the choice."""
    from humpback import own_library
    from humpback.tags import writing

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return
        chosen = await writing.settings(db)
        if reason != "asked" and chosen["when"] != reason:
            return
        change_set = await writing.write(
            db, own, user_id if reason == "asked" else None, get_settings().data_dir
        )
    if change_set is not None:
        log.info("Writing what the library knows (%s): change set %d", reason, change_set.id)
        await enqueue_tag_changes(change_set)


async def enqueue_write_known_tags(reason: str = "asked", user_id: int | None = None) -> bool:
    """(One at a time.) False: one is waiting already."""
    try:
        await write_known_tags.defer_async(reason=reason, user_id=user_id)
    except AlreadyEnqueued:
        return False
    return True


@app.periodic(cron="41 * * * *", periodic_id="write-known-tags")
@app.task(queue="maintenance", queueing_lock="write-known-tags-schedule")
async def write_known_tags_on_schedule(timestamp: int) -> None:
    """Hourly: on a schedule, at the hour (and day) chosen, what the library knows is written
    into the files."""
    from humpback.tags import writing

    async with get_sessionmaker()() as db:
        chosen = await writing.settings(db)
        last = await writing.last_run(db)
    at = dt.datetime.fromisoformat(last["at"]) if last and last.get("at") else None
    if writing.due(chosen, dt.datetime.now(dt.UTC), at):
        await enqueue_write_known_tags("schedule")


@app.periodic(cron="*/2 * * * *", periodic_id="tag-new-arrivals")
@app.task(queue="maintenance", queueing_lock="tag-new-arrivals")
async def tag_new_arrivals(timestamp: int) -> None:
    """Every two minutes: what's arrived in the music folders whose arrivals are tagged, once
    its folder has settled, gets its MusicBrainz release's tags (humpback.tags.arrivals)."""
    from humpback.db.models import TagArrival
    from humpback.tags import arrivals

    async with get_sessionmaker()() as db:
        waiting = await db.scalar(
            select(TagArrival.id).where(TagArrival.state == "waiting").limit(1)
        )
        if waiting is None:
            return
        async with httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http:
            stats = await arrivals.run(db, http, get_settings())
    if stats["tagged"] or stats["check"]:
        log.info("new arrivals: %s", stats)


# --- housekeeping --------------------------------------------------------------------


# --- live shows -------------------------------------------------------------------------

# Shows are looked up about once a day; a refresh asked for by hand waits this long.
LIVE_MIN_AGE = dt.timedelta(hours=20)
LIVE_MANUAL_GAP = dt.timedelta(hours=1)


@app.task(queue="live", lock="jambase")
async def refresh_live(user_id: int, datathistle: str = "yes") -> None:
    """Look up one user's upcoming shows (one refresh at a time: they share the budgets).
    `datathistle`: "yes", "no", "only" or "starred" (see refresh_user)."""
    from humpback.live.refresh import refresh_user as refresh_live_user  # (import cycle)

    mode = datathistle if datathistle in ("yes", "no", "only", "starred") else "yes"
    async with httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http:
        await refresh_live_user(
            get_sessionmaker(),
            http,
            get_settings(),
            user_id,
            datathistle=mode,  # type: ignore[arg-type]
        )


async def enqueue_live_refresh(
    db: AsyncSession, user_id: int, delay_seconds: int = 0, datathistle: str = "yes"
) -> bool:
    """Queue a refresh (once: a queued one already reads the latest settings). Commits.
    A Data Thistle-only lookup ("only") is queued separately and leaves the status alone."""
    live = await db.get(LiveSettings, user_id)
    if live is None:
        return False
    only = datathistle == "only"
    try:
        await refresh_live.configure(
            queueing_lock=f"live-{'dt-' if only else ''}{user_id}",
            schedule_in={"seconds": delay_seconds},
        ).defer_async(user_id=user_id, datathistle=datathistle)
    except AlreadyEnqueued:
        return True
    if only:
        live.datathistle_at = dt.datetime.now(dt.UTC)  # asked for: don't ask again at once
    else:
        live.refresh_status, live.refresh_error = "queued", None
        live.refresh_requested_at = dt.datetime.now(dt.UTC)
    await db.commit()
    return True


async def schedule_live_refreshes(now: dt.datetime | None = None) -> list[int]:
    from humpback.live.refresh import due_users as due_live_users  # (import cycle)
    from humpback.live.refresh import expire_datathistle, forget_old_sightings

    now = now or dt.datetime.now(dt.UTC)
    settings = get_settings()
    async with get_sessionmaker()() as db:
        await expire_datathistle(db, now)
        await forget_old_sightings(db, now)
        await db.commit()
        users = await due_live_users(db, settings, now, LIVE_MIN_AGE)
        for user_id in users:
            # Data Thistle only for those who starred its shows (kept a day at most).
            await enqueue_live_refresh(db, user_id, datathistle="starred")
    return users


@app.periodic(cron="20 5 * * *", periodic_id="schedule-live")
@app.task(queue="maintenance", queueing_lock="schedule-live")
async def schedule_live(timestamp: int) -> None:
    """Daily (05:20 UTC): refresh users' shows, as many as today's share of the budget allows."""
    await schedule_live_refreshes()


async def renew_datathistle_tokens() -> bool:
    """Renew Data Thistle's tokens when the access token has a few days left. True if renewed."""
    from humpback.db.instance import get_datathistle_tokens
    from humpback.live.refresh import Stop, usable_datathistle_token

    settings = get_settings()
    async with get_sessionmaker()() as db:
        tokens = await get_datathistle_tokens(db, settings)
    if tokens is None:
        return False
    before = tokens.access
    async with httpx.AsyncClient() as http:
        try:
            await usable_datathistle_token(get_sessionmaker(), http, settings, tokens)
        except Stop as exc:
            log.warning("Data Thistle: %s", exc)
            return False
    return tokens.access != before


@app.periodic(cron="50 4 * * *", periodic_id="renew-datathistle")
@app.task(queue="maintenance", queueing_lock="renew-datathistle")
async def renew_datathistle(timestamp: int) -> None:
    """Daily: keep the Data Thistle tokens alive (each renewal gives a new pair)."""
    await renew_datathistle_tokens()


# --- gigs ---------------------------------------------------------------------------------


@app.task(queue="gigs", lock="nominatim")
async def place_gigs(user_id: int | None = None) -> None:
    """Look up where gigs were (one at a time: Nominatim allows a request a second)."""
    from humpback.gigs.places import place_gigs as place  # (import cycle)

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await place(db, http, get_settings().nominatim_url, user_id)


async def enqueue_gig_places(user_id: int) -> None:
    try:
        await place_gigs.configure(
            queueing_lock=f"gig-places-{user_id}", schedule_in={"seconds": 5}
        ).defer_async(user_id=user_id)
    except AlreadyEnqueued:
        pass


@app.periodic(cron="35 * * * *", periodic_id="place-gigs")
@app.task(queue="maintenance", queueing_lock="place-gigs-sweep")
async def place_gigs_sweep(timestamp: int) -> None:
    """Hourly: places for gigs a run didn't get to (or a busy lookup left behind)."""
    try:
        await place_gigs.configure(queueing_lock="gig-places-all").defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="25 * * * *", periodic_id="artist-countries")
@app.task(queue="maintenance", queueing_lock="artist-countries")
async def find_artist_countries(timestamp: int) -> None:
    """Hourly: where artists without a country in the library are from, on MusicBrainz (Library →
    Stats map). A few hundred an hour; a big library is done over a day or two."""
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await look_up_artist_countries(db, http)
    if done:
        log.info("Looked up %d artists' countries on MusicBrainz", done)


@app.periodic(cron="55 * * * *", periodic_id="artist-releases")
@app.task(queue="maintenance", queueing_lock="artist-releases")
async def find_artist_releases(timestamp: int) -> None:
    """Hourly: library artists' releases on MusicBrainz (Library -> Releases), a few hundred
    artists an hour; followed artists daily, the rest every two weeks."""
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await look_up_releases(db, http)
        # Their covers, kept on disk while they're recent or coming up.
        saved = await release_covers.save_recent(db, http, get_settings())
    if done:
        log.info("Read %d artists' releases from MusicBrainz", done)
    if saved:
        log.info("Saved the covers of %d releases", saved)


@app.periodic(cron="5 * * * *", periodic_id="discover-art")
@app.task(queue="maintenance", queueing_lock="discover-art", lock="discover-art")
async def find_discover_art(timestamp: int | None = None) -> None:
    """Hourly (and when Discover shows artists not looked up yet): fanart.tv artwork for the
    top suggested artists (see humpback.discover_art)."""
    from humpback import discover_art

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await discover_art.fill(db, http, get_settings())
    if done:
        log.info("Looked up artwork for %d suggested artists", done)


async def enqueue_discover_art() -> None:
    try:
        await find_discover_art.configure(queueing_lock="discover-art").defer_async()
    except AlreadyEnqueued:
        pass


@app.task(queue="maintenance")
async def look_up_band_members(mbid: str) -> None:
    """When an artist page asks: the band's members, on MusicBrainz and Wikipedia (see
    humpback.band_members)."""
    from humpback import band_members

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        row = await band_members.look_up(db, http, get_settings(), mbid)
    log.info("Looked up the members of %s: %d", mbid, len(row.members))


@app.task(queue="maintenance")
async def look_up_about(kind: str, mbid: str) -> None:
    """When a page with no text of its own asks: what the sources have written about the
    artist or album (see humpback.about)."""
    from humpback import about

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        rows = await about.look_up_all(db, http, "album" if kind == "album" else "artist", mbid)
        if kind == "album":
            from humpback import album_ratings

            if await album_ratings.due(db, mbid, dt.datetime.now(dt.UTC)):
                await album_ratings.look_up(db, http, mbid)
    log.info(
        "Looked up what's written about %s %s: %s",
        kind,
        mbid,
        ", ".join(f"{row.source} {len(row.text or '')}" for row in rows) or "nothing due",
    )


async def enqueue_about(kind: str, mbid: str) -> None:
    """Look a text up, once at a time per artist or album."""
    try:
        await look_up_about.configure(queueing_lock=f"about:{kind}:{mbid}").defer_async(
            kind=kind, mbid=mbid
        )
    except AlreadyEnqueued:
        pass


@app.task(queue="maintenance")
async def look_up_active_years(mbid: str) -> None:
    """When an artist page asks: the years they've been active (see humpback.active_years)."""
    from humpback import active_years

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        row = await active_years.look_up(db, http, mbid)
    log.info("Looked up the active years of %s: %s", mbid, row.periods or "none")


async def enqueue_active_years(mbid: str) -> None:
    """Look an artist's active years up, once at a time per artist."""
    try:
        await look_up_active_years.configure(queueing_lock=f"active-years:{mbid}").defer_async(
            mbid=mbid
        )
    except AlreadyEnqueued:
        pass


async def enqueue_band_members(mbid: str) -> None:
    """Look a band's members up, once at a time per band."""
    try:
        await look_up_band_members.configure(queueing_lock=f"band-members:{mbid}").defer_async(
            mbid=mbid
        )
    except AlreadyEnqueued:
        pass


@app.periodic(cron="*/10 * * * *", periodic_id="cover-songs")
@app.task(queue="maintenance", queueing_lock="cover-songs", lock="cover-songs")
async def find_cover_songs(timestamp: int | None = None) -> None:
    """Every ten minutes, when an admin turned it on: whether library songs are covers, from
    SecondHandSongs and MusicBrainz, a few at a time within their limits (see
    humpback.cover_songs)."""
    from humpback import cover_songs

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await cover_songs.run(db, http, get_settings())
        # (Whose song each cover is, as it's shown: the lookups by the Ingest rules.)
        from humpback import take_in

        await take_in.covers_everywhere(db)
    if done:
        log.info("Looked up whether %d songs are covers", done)


@app.periodic(cron="*/15 * * * *", periodic_id="cover-colours")
@app.task(queue="maintenance", queueing_lock="cover-colours")
async def find_cover_colours(timestamp: int) -> None:
    """Every 15 minutes: the main colour of covers not looked at yet, or changed (Library →
    Stats). The first runs go through a big library; then only new covers."""
    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await colour_covers(db, http, get_settings())
    if done:
        log.info("Worked out %d album covers' colours", done)


@app.task(queue="maintenance", queueing_lock="cover-sizes")
async def measure_cover_sizes() -> None:
    """Measure album covers not measured yet, or changed (Library → Edit → Album covers).
    Only the start of each image is read."""
    from humpback.artwork.covers import measure_covers  # (import cycle)

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        done = await measure_covers(db, http, get_settings())
    if done:
        log.info("Measured %d album covers", done)


async def enqueue_cover_sizes() -> None:
    try:
        await measure_cover_sizes.configure(queueing_lock="cover-sizes").defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="*/10 * * * *", periodic_id="cover-sizes")
@app.task(queue="maintenance", queueing_lock="cover-sizes-sweep")
async def measure_cover_sizes_sweep(timestamp: int) -> None:
    """Every 10 minutes: measure new or changed album covers."""
    await enqueue_cover_sizes()


@app.periodic(cron="*/5 * * * *", periodic_id="check-notifications")
@app.task(queue="maintenance", queueing_lock="check-notifications")
async def check_notifications(timestamp: int) -> None:
    """Every 5 minutes: raise, update or resolve notifications from every connection's
    status (Phase 17)."""
    from humpback.notifications import check

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        await check(db, http, get_settings())


@app.periodic(cron="15 6 * * *", periodic_id="top-10-news")
@app.task(queue="maintenance", queueing_lock="top-10-news")
async def top_10_news(timestamp: int) -> None:
    """Daily: tell people when an artist, album or song entered their all-time top 10s,
    or is the new #1 (top 10s don't change often)."""
    from humpback.history import top_watch

    async with get_sessionmaker()() as db:
        await top_watch.check(db, dt.datetime.now(dt.UTC))


@app.periodic(cron="* * * * *", periodic_id="heartbeat")
@app.task(queue="maintenance", queueing_lock="heartbeat")
async def heartbeat(timestamp: int) -> None:
    """Lets the web app (and Docker healthcheck) know a worker is alive."""
    async with get_sessionmaker()() as db:
        await record_worker_heartbeat(db)
        await db.commit()


# A worker that stopped (a restart, a new image) leaves its running jobs "doing", holding
# their locks: no other job with the same lock (a lyrics lookup, a scan) could ever start.
# Its heartbeats stop, so after this long its jobs are closed as failed, and so are the app's
# own records of them (scans, edits, syncs...), which would otherwise stay "running".
STALLED_WORKER_SECONDS = 300


@app.periodic(cron="*/5 * * * *", periodic_id="close-stalled-jobs")
@app.task(queue="maintenance", queueing_lock="close-stalled-jobs")
async def close_stalled_jobs(timestamp: int) -> None:
    from procrastinate.jobs import Status

    stalled = list(
        await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=STALLED_WORKER_SECONDS)
    )
    for job in stalled:
        await app.job_manager.finish_job(job, status=Status.FAILED, delete_job=False)
    if stalled:
        log.warning(
            "closed %d jobs left running by a stopped worker: %s",
            len(stalled),
            ", ".join(f"{j.task_name}[{j.id}]" for j in stalled),
        )
    async with get_sessionmaker()() as db:
        closed = await close_abandoned(db)
    if closed:
        log.warning("closed %d jobs a stopped worker left running: %s", len(closed), closed)


@app.periodic(cron="45 * * * *", periodic_id="gig-playlists")
@app.task(queue="maintenance", queueing_lock="gig-playlists", lock="gig-playlists")
async def make_gig_playlists_periodically(timestamp: int) -> None:
    """Hourly: playlists for gigs, for people who turned them on (before a starred gig, and
    after one they went to)."""
    from sqlalchemy import text as sql

    async with get_sessionmaker()() as db:
        user_ids = list(
            await db.scalars(
                sql(
                    "SELECT id FROM users"
                    " WHERE preferences #>> '{gig_playlists,before}' = 'true'"
                    " OR preferences #>> '{gig_playlists,after}' = 'true'"
                    " ORDER BY id"
                )
            )
        )
    for user_id in user_ids:
        await _gig_playlists(user_id)


@app.task(queue="maintenance", lock="gig-playlists")
async def make_gig_playlists_now(user_id: int) -> None:
    """One person's gig playlists, straight away (they've just turned them on)."""
    await _gig_playlists(user_id)


async def enqueue_gig_playlists(user_id: int) -> None:
    try:
        await make_gig_playlists_now.configure(
            queueing_lock=f"gig-playlists-{user_id}"
        ).defer_async(user_id=user_id)
    except AlreadyEnqueued:
        pass


async def _gig_playlists(user_id: int) -> None:
    from humpback.db.models import User
    from humpback.gigs.playlists import make_gig_playlists

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
    ):
        user = await db.get(User, user_id)
        if user is None:
            return
        made = await make_gig_playlists(db, http, get_settings(), user)
        for playlist_id in made.to_build:
            playlist = await db.get(Playlist, playlist_id)
            if playlist is not None:
                await enqueue_playlist_build(playlist)
    if made.made or made.refreshed:
        log.info(
            "gig playlists for user %s: %d made, %d refreshed", user_id, made.made, made.refreshed
        )


@app.periodic(cron="30 4 * * *", periodic_id="delete-old-gig-playlists")
@app.task(queue="maintenance", queueing_lock="old-gig-playlists", lock="gig-playlists")
async def delete_old_gig_playlists_periodically(timestamp: int) -> None:
    """Daily: gig playlists deleted for people who want them gone some
    time after the gig."""
    from sqlalchemy import text as sql

    from humpback.db.models import User
    from humpback.gigs.playlists import delete_old_gig_playlists

    async with get_sessionmaker()() as db:
        user_ids = list(
            await db.scalars(
                sql(
                    "SELECT id FROM users"
                    " WHERE preferences #>> '{gig_playlists,delete_after}' NOT IN ('0')"
                    " ORDER BY id"
                )
            )
        )
    for user_id in user_ids:
        async with (
            get_sessionmaker()() as db,
            httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        ):
            user = await db.get(User, user_id)
            if user is None:
                continue
            deleted = await delete_old_gig_playlists(db, http, get_settings(), user)
        if deleted:
            log.info("old gig playlists for user %s: %d deleted", user_id, deleted)


@app.periodic(cron="40 3 * * *", periodic_id="prune-history")
@app.task(queue="maintenance", queueing_lock="prune-history")
async def prune_history(timestamp: int) -> None:
    """Daily: finished jobs out of the queue (a week; failed ones a month), finished task
    records older than 90 days (keeping the latest few of each kind), and edits to music
    files older than 90 days out of Tag history."""
    from humpback.maintenance import prune_jobs, prune_records, prune_undo_history

    await prune_jobs(app)
    async with get_sessionmaker()() as db:
        covers_gone = await release_covers.prune(db, get_settings())
        if covers_gone:
            log.info("deleted %d covers of releases out over 90 days ago", covers_gone)
        removed = await prune_records(db)
        edits_gone = await prune_undo_history(db)
        await db.commit()
    if edits_gone:
        log.info("removed %d edits older than 90 days from Tag history", edits_gone)
    if any(removed.values()):
        log.info("pruned old task records: %s", removed)


@app.periodic(cron="17 * * * *", periodic_id="cleanup-sessions")
@app.task(queue="maintenance", queueing_lock="cleanup-sessions")
async def cleanup_sessions(timestamp: int) -> None:
    async with get_sessionmaker()() as db:
        removed = await delete_expired_sessions(db)
        await db.execute(
            update(Playlist)
            .where(
                Playlist.status == "running",
                Playlist.updated_at < dt.datetime.now(dt.UTC) - STALE_AFTER,
            )
            .values(status="error", error="Interrupted (the worker stopped). Build it again.")
        )
        await sharing.forget_old_starts(db)
        await db.commit()
    remove_old_uploads(get_settings(), dt.timedelta(days=1))
    trim_preview_cache(get_settings())
    trim_transcodes(get_settings())
    trim_images(get_settings())
    remove_old_files(get_settings(), dt.timedelta(days=7))  # artwork exports and imports
    if removed:
        log.info("removed %d expired sessions", removed)
