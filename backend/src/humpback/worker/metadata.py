"""Metadata: lookups, paired servers' answers and the rules (humpback.claims), new music, syncs
asked for, and popularity."""

from __future__ import annotations

import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import get_library_settings
from humpback.db.models import (
    Library,
    LibraryConnection,
    SyncRun,
)
from humpback.sync import places
from humpback.sync.popularity import recompute_popularity
from humpback.worker.base import ACTIVE, app
from humpback.worker.files import enqueue_write_known_tags
from humpback.worker.library import enqueue_shared_library, sync_library

log = logging.getLogger(__name__)

__all__ = [
    "CHECK_RUN",
    "act_on_new_music",
    "check_metadata",
    "enqueue_check_metadata",
    "enqueue_new_music",
    "enqueue_popularity_recompute",
    "enqueue_retake_metadata",
    "enqueue_round_pictures",
    "enqueue_sync",
    "enqueue_take_from_friends",
    "enqueue_take_metadata",
    "look_up_release_claims",
    "recompute_all_popularity",
    "refresh_shared_libraries",
    "retake_metadata",
    "round_pictures",
    "take_from_friends",
    "take_metadata",
]


# --- metadata: lookups, paired servers' answers and the rules (humpback.claims) -------------


@app.task(name="humpback.worker.retake_metadata", queue="files")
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
@app.task(
    name="humpback.worker.look_up_release_claims",
    queue="maintenance",
    queueing_lock="release-claims",
)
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
@app.task(name="humpback.worker.take_metadata", queue="maintenance", queueing_lock="take-metadata")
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
@app.task(
    name="humpback.worker.take_from_friends", queue="maintenance", queueing_lock="take-from-friends"
)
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


@app.task(
    name="humpback.worker.round_pictures", queue="maintenance", queueing_lock="round-pictures"
)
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


@app.task(
    name="humpback.worker.check_metadata", queue="maintenance", queueing_lock="check-metadata"
)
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
@app.task(
    name="humpback.worker.refresh_shared_libraries",
    queue="maintenance",
    queueing_lock="shared-libraries",
)
async def refresh_shared_libraries(timestamp: int | None = None) -> None:
    """Every hour: each paired server asked what it shares with people here, and whether
    its library has changed."""
    from sqlalchemy import select

    from humpback.db.models import Peer

    async with get_sessionmaker()() as db:
        peers = list(await db.scalars(select(Peer.id).order_by(Peer.id)))
    for peer_id in peers:
        await enqueue_shared_library(peer_id)


@app.task(name="humpback.worker.act_on_new_music", queue="maintenance", lock="new-music")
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


@app.task(
    name="humpback.worker.recompute_all_popularity",
    queue="maintenance",
    queueing_lock="recompute-popularity",
)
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


@app.periodic(cron="*/10 * * * *", periodic_id="track-places")
@app.task(
    name="humpback.worker.place_new_tracks", queue="maintenance", queueing_lock="track-places"
)
async def place_new_tracks(timestamp: int) -> None:
    """Every ten minutes: where new tracks have no place among their artist's yet, work it out
    (see humpback.sync.places)."""
    async with get_sessionmaker()() as db:
        for library_id in await places.waiting(db):
            await places.recompute_places(db, library_id)
            await db.commit()
