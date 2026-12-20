"""Live shows and gigs: looking them up, placing them, and gig playlists."""

from __future__ import annotations

import datetime as dt
import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    LiveSettings,
    Playlist,
)
from humpback.worker.base import app
from humpback.worker.files import enqueue_playlist_build

log = logging.getLogger(__name__)

__all__ = [
    "LIVE_MANUAL_GAP",
    "LIVE_MIN_AGE",
    "delete_old_gig_playlists_periodically",
    "enqueue_gig_places",
    "enqueue_gig_playlists",
    "enqueue_live_refresh",
    "make_gig_playlists_now",
    "make_gig_playlists_periodically",
    "place_gigs",
    "place_gigs_sweep",
    "refresh_live",
    "renew_datathistle",
    "renew_datathistle_tokens",
    "schedule_live",
    "schedule_live_refreshes",
]


# --- live shows -------------------------------------------------------------------------

# Shows are looked up about once a day; a refresh asked for by hand waits this long.
LIVE_MIN_AGE = dt.timedelta(hours=20)
LIVE_MANUAL_GAP = dt.timedelta(hours=1)


@app.task(name="humpback.worker.refresh_live", queue="live", lock="jambase")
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
@app.task(name="humpback.worker.schedule_live", queue="maintenance", queueing_lock="schedule-live")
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
@app.task(
    name="humpback.worker.renew_datathistle", queue="maintenance", queueing_lock="renew-datathistle"
)
async def renew_datathistle(timestamp: int) -> None:
    """Daily: keep the Data Thistle tokens alive (each renewal gives a new pair)."""
    await renew_datathistle_tokens()


# --- gigs ---------------------------------------------------------------------------------


@app.task(name="humpback.worker.place_gigs", queue="gigs", lock="nominatim")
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
@app.task(
    name="humpback.worker.place_gigs_sweep", queue="maintenance", queueing_lock="place-gigs-sweep"
)
async def place_gigs_sweep(timestamp: int) -> None:
    """Hourly: places for gigs a run didn't get to (or a busy lookup left behind)."""
    try:
        await place_gigs.configure(queueing_lock="gig-places-all").defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="45 * * * *", periodic_id="gig-playlists")
@app.task(
    name="humpback.worker.make_gig_playlists_periodically",
    queue="maintenance",
    queueing_lock="gig-playlists",
    lock="gig-playlists",
)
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


@app.task(name="humpback.worker.make_gig_playlists_now", queue="maintenance", lock="gig-playlists")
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
@app.task(
    name="humpback.worker.delete_old_gig_playlists_periodically",
    queue="maintenance",
    queueing_lock="old-gig-playlists",
    lock="gig-playlists",
)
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
