"""Looked up about the music: artists' countries, releases, band members, about texts, years
active, cover songs, cover colours and sizes, notifications, and top tens."""

from __future__ import annotations

import datetime as dt
import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued

from humpback import __version__, release_covers
from humpback.artist_countries import look_up as look_up_artist_countries
from humpback.config import get_settings
from humpback.cover_colours import colour_covers
from humpback.db import get_sessionmaker
from humpback.releases import look_up as look_up_releases
from humpback.worker.base import app

log = logging.getLogger(__name__)

__all__ = [
    "check_notifications",
    "enqueue_about",
    "enqueue_active_years",
    "enqueue_band_members",
    "enqueue_cover_sizes",
    "enqueue_discover_art",
    "enqueue_lastfm_popularity",
    "enqueue_popularity_lookup",
    "find_artist_countries",
    "find_artist_releases",
    "find_cover_colours",
    "find_cover_songs",
    "find_cover_words",
    "find_discover_art",
    "find_lastfm_popularity",
    "find_popularity",
    "look_up_about",
    "look_up_active_years",
    "look_up_band_members",
    "measure_cover_sizes",
    "measure_cover_sizes_sweep",
    "top_10_news",
]


@app.periodic(cron="25 * * * *", periodic_id="artist-countries")
@app.task(
    name="humpback.worker.find_artist_countries",
    queue="maintenance",
    queueing_lock="artist-countries",
)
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
@app.task(
    name="humpback.worker.find_artist_releases",
    queue="maintenance",
    queueing_lock="artist-releases",
)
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


@app.periodic(cron="40 * * * *", periodic_id="popularity")
@app.task(
    name="humpback.worker.find_popularity",
    queue="maintenance",
    queueing_lock="popularity",
    lock="popularity",
)
async def find_popularity(timestamp: int | None = None) -> None:
    """Hourly (and when a token is set): how many listen to the library artists' songs, on
    ListenBrainz, to go with Last.fm's numbers (see humpback.popularity_sources). A
    few hundred artists an hour; those with something new out weekly, the rest every 60 days."""
    from humpback import popularity_sources

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient() as http,
    ):
        asked, changed = await popularity_sources.look_up(db, http, get_settings())
    if asked or changed:
        log.info("Asked ListenBrainz how popular %d artists are: %d tracks changed", asked, changed)


async def enqueue_popularity_lookup() -> None:
    try:
        await find_popularity.defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="15 * * * *", periodic_id="lastfm-popularity")
@app.task(
    name="humpback.worker.find_lastfm_popularity",
    queue="maintenance",
    queueing_lock="lastfm-popularity",
    lock="popularity",
)
async def find_lastfm_popularity(timestamp: int | None = None) -> None:
    """Hourly (and when it's switched on or off, or the key changes): how many listen to the
    library's tracks, asked of Last.fm with the server's own key; or, when that's off, those
    numbers deleted (see humpback.popularity_lastfm)."""
    from humpback import popularity_lastfm

    async with (
        get_sessionmaker()() as db,
        httpx.AsyncClient() as http,
    ):
        asked = await popularity_lastfm.look_up(db, http, get_settings())
    if asked:
        log.info("Asked Last.fm how popular %d artists are", asked)


async def enqueue_lastfm_popularity() -> None:
    try:
        await find_lastfm_popularity.defer_async()
    except AlreadyEnqueued:
        pass


@app.periodic(cron="5 * * * *", periodic_id="discover-art")
@app.task(
    name="humpback.worker.find_discover_art",
    queue="maintenance",
    queueing_lock="discover-art",
    lock="discover-art",
)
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


@app.task(name="humpback.worker.look_up_band_members", queue="maintenance")
async def look_up_band_members(mbid: str) -> None:
    """When an artist page asks: the band's members, on MusicBrainz and Wikipedia (see
    humpback.band_members)."""
    from humpback import band_members

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        row = await band_members.look_up(db, http, get_settings(), mbid)
    log.info("Looked up the members of %s: %d", mbid, len(row.members))


@app.task(name="humpback.worker.look_up_about", queue="maintenance")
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


@app.task(name="humpback.worker.look_up_active_years", queue="maintenance")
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
@app.task(
    name="humpback.worker.find_cover_songs",
    queue="maintenance",
    queueing_lock="cover-songs",
    lock="cover-songs",
)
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
@app.task(
    name="humpback.worker.find_cover_colours", queue="maintenance", queueing_lock="cover-colours"
)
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


@app.periodic(cron="*/5 * * * *", periodic_id="cover-words")
@app.task(name="humpback.worker.find_cover_words", queue="maintenance", queueing_lock="cover-words")
async def find_cover_words(timestamp: int) -> None:
    """Every five minutes, with an analyser: what it found of the words on album covers, and
    more covers for it to look at (humpback.cover_words, for the quiz)."""
    from humpback import cover_words

    async with get_sessionmaker()() as db:
        done = await cover_words.read(db, get_settings())
        await cover_words.ask(db, get_settings())
    if done:
        log.info("Looked for words on %d album covers", done)


@app.task(
    name="humpback.worker.measure_cover_sizes", queue="maintenance", queueing_lock="cover-sizes"
)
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
@app.task(
    name="humpback.worker.measure_cover_sizes_sweep",
    queue="maintenance",
    queueing_lock="cover-sizes-sweep",
)
async def measure_cover_sizes_sweep(timestamp: int) -> None:
    """Every 10 minutes: measure new or changed album covers."""
    await enqueue_cover_sizes()


@app.periodic(cron="*/5 * * * *", periodic_id="check-notifications")
@app.task(
    name="humpback.worker.check_notifications",
    queue="maintenance",
    queueing_lock="check-notifications",
)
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
@app.task(name="humpback.worker.top_10_news", queue="maintenance", queueing_lock="top-10-news")
async def top_10_news(timestamp: int) -> None:
    """Daily: tell people when an artist, album or song entered their all-time top 10s,
    or is the new #1 (top 10s don't change often)."""
    from humpback.history import top_watch

    async with get_sessionmaker()() as db:
        await top_watch.check(db, dt.datetime.now(dt.UTC))
