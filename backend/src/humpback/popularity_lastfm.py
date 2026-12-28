"""How popular tracks are, asked of Last.fm itself: with the server's own API key, once an admin
has switched it on (Settings → Services → Last.fm). Last.fm answers only keys whose owner has
Last.fm Pro.

They're the same counts Plex brings (`tracks.popularity`), newer, and there for music Plex never
saw: `tracks.lastfm`, used instead of Plex's where there is one. An artist is asked about at a
time, by name (Last.fm goes by names, and its MusicBrainz IDs are often missing), and matched by
title.

Last.fm's terms decide what's done with them:

- **They stay here.** They may not be passed on, so they're kept apart from `popularity`, which
  servers do share (humpback.federation.popularity). That goes for anything worked out from them
  too: it has to be deleted along with them, and what other servers have can't be.
- **Only what's needed, for a while.** Only the library's own titles are kept, they're asked for
  again every 30 days, and one that couldn't be is dropped after 60.
- **Gone when it ends.** Switched off, without a key, or with a key Last.fm no longer takes, the
  numbers are deleted, and the scores worked out anew without them.
- **Not too much.** One request a second, and no more than MOST_A_MONTH in 30 days with
  everything else this server asks of Last.fm.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library, service_use, shared
from humpback.config import Settings
from humpback.db.instance import (
    get_lastfm_api_key,
    get_lastfm_numbers,
    set_lastfm_numbers,
)
from humpback.db.models import ArtistCount
from humpback.history.lastfm import (
    INVALID_API_KEY,
    SUSPENDED_API_KEY,
    LastFmClient,
    LastFmError,
)
from humpback.popularity_sources import MAX_ERRORS, keep
from humpback.sync.parse import normalise_title
from humpback.sync.places import LASTFM, LEAD
from humpback.sync.popularity import VARIOUS_ARTISTS_MBID, recompute_popularity

log = logging.getLogger(__name__)

INTERVAL = 1.0  # seconds between requests
BATCH = 500  # artists a run
PAGE = 1000  # tracks asked for at a time
PAGES = 3  # of an artist's tracks, the most listened to first
EVERY = dt.timedelta(days=30)
DROPPED_AFTER = dt.timedelta(days=60)
MOST_A_MONTH = 40_000  # (its terms allow 50,000)
NOT_FOUND = 6
REFUSED = (INVALID_API_KEY, SUSPENDED_API_KEY)


def by_title(tracks: Any, wanted: Collection[str]) -> dict[str, int]:
    """Title → listeners, of those wanted, by the version most listen to."""
    out: dict[str, int] = {}
    for t in tracks if isinstance(tracks, list) else [tracks]:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            continue
        try:
            listeners = int(t.get("listeners") or 0)
        except TypeError, ValueError:
            continue
        title = normalise_title(t["name"].replace("\x00", ""))
        if title in wanted and listeners > 0:
            out[title] = max(out.get(title, 0), listeners)
    return out


async def ask(
    client: LastFmClient, artist: str, wanted: Collection[str]
) -> tuple[dict[str, int], int]:
    """The listeners of an artist's wanted titles, 0 for those Last.fm didn't list, and how many
    requests it took. Raises LastFmError."""
    found: dict[str, int] = {}
    requests = 0
    for page in range(1, PAGES + 1):
        await shared.gate("lastfm-popularity", INTERVAL)
        requests += 1
        try:
            data = await client.call(
                "artist.getTopTracks", artist=artist, autocorrect=1, limit=PAGE, page=page
            )
        except LastFmError as exc:
            if exc.code == NOT_FOUND:
                break
            raise
        top = data.get("toptracks")
        if not isinstance(top, dict):
            raise LastFmError("Last.fm gave an answer that couldn't be read.", transient=True)
        for title, listeners in by_title(top.get("track") or [], wanted).items():
            found[title] = max(found.get(title, 0), listeners)
        try:
            pages = int((top.get("@attr") or {}).get("totalPages") or 0)
        except TypeError, ValueError:
            pages = 0
        if page >= pages or len(found) == len(wanted):
            break
    return {title: found.get(title, 0) for title in wanted}, requests


# A well-known artist, to see whether a key may read.
CHECKED_WITH = ("Radiohead", ("creep", "karma police"))


async def check(http: httpx.AsyncClient, settings: Settings, api_key: str) -> None:
    """Raises LastFmError unless the key gets real numbers."""
    client = LastFmClient(http, api_key, settings.lastfm_api_url)
    artist, titles = CHECKED_WITH
    found, _ = await ask(client, artist, titles)
    if not any(found.values()):
        raise LastFmError("Last.fm accepted the key, but sent no listeners.", transient=True)


@dataclass
class _Artist:
    mbid: str
    name: str
    titles: set[str] = field(default_factory=set)


_LIBRARY = text(
    f"""
    WITH known AS (
        SELECT DISTINCT ON (name_key) name_key, mbid, title FROM artists
        WHERE library_id = :library_id AND mbid IS NOT NULL AND name_key <> ''
          AND mbid <> :various
        ORDER BY name_key, mbid
    ),
    songs AS (
        SELECT DISTINCT {LEAD} AS lead, t.title_norm FROM tracks t
        LEFT JOIN artists a ON a.library_id = t.library_id AND a.item_key = t.artist_item_key
        WHERE t.library_id = :library_id
    )
    SELECT k.mbid, k.title, s.title_norm FROM known k JOIN songs s ON s.lead = k.name_key
    ORDER BY k.mbid, k.name_key
    """  # noqa: S608 - a constant SQL fragment
)


async def due(db: AsyncSession, library_id: int, now: dt.datetime) -> list[_Artist]:
    """The artists to ask about: never asked about, with a title here that wasn't asked about,
    or last asked about long enough ago (in that order)."""
    artists: dict[str, _Artist] = {}
    rows = await db.execute(_LIBRARY, {"library_id": library_id, "various": VARIOUS_ARTISTS_MBID})
    for mbid, name, title in rows:
        artists.setdefault(mbid, _Artist(mbid, name)).titles.add(title)
    asked: dict[str, tuple[dt.datetime, set[str]]] = {
        mbid: (at, set(titles))
        for mbid, at, titles in await db.execute(
            select(ArtistCount.artist_mbid, ArtistCount.checked_at, ArtistCount.titles).where(
                ArtistCount.source == LASTFM
            )
        )
    }
    new = [a for a in artists.values() if a.mbid not in asked]
    more = [a for a in artists.values() if a.mbid in asked and a.titles - asked[a.mbid][1]]
    had = {a.mbid for a in more}
    old = [
        a
        for a in artists.values()
        if a.mbid in asked and a.mbid not in had and asked[a.mbid][0] < now - EVERY
    ]
    return new + more + sorted(old, key=lambda a: asked[a.mbid][0])


async def forget(db: AsyncSession, library_id: int, before: dt.datetime | None = None) -> bool:
    """Delete Last.fm's numbers (`before`: only those asked for before then), and work out
    without them what was worked out from them. Whether there were any. The caller commits."""
    stmt = delete(ArtistCount).where(ArtistCount.source == LASTFM)
    if before is not None:
        stmt = stmt.where(ArtistCount.checked_at < before)
    gone = (await db.scalars(stmt.returning(ArtistCount.artist_mbid))).all()
    if gone:
        await recompute_popularity(db, library_id)
    return bool(gone)


async def look_up(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, limit: int = BATCH
) -> int:
    """Ask Last.fm about the artists it's time for, and score the tracks anew. An artist that
    fails is asked about again next run; a few failures in a row end this one. Returns how many
    artists were asked about."""
    own = await own_library.find(db)
    if own is None:
        return 0
    library_id = own.id
    state = await get_lastfm_numbers(db)
    api_key, _ = await get_lastfm_api_key(db, settings)
    if not state.on or api_key is None:
        if await forget(db, library_id):
            log.info("Deleted Last.fm's popularity numbers")
        await db.commit()
        return 0
    now = dt.datetime.now(dt.UTC)
    await forget(db, library_id, now - DROPPED_AFTER)
    used = (await service_use.overview(db)).get("lastfm")
    room = MOST_A_MONTH - (used.requests if used else 0)
    client = LastFmClient(http, api_key, settings.lastfm_api_url)
    asked = errors = 0
    for artist in (await due(db, library_id, now))[:limit]:
        if room < PAGES:
            log.info("Asked Last.fm enough for now: the rest waits")
            break
        await db.commit()  # (no transaction held open while waiting for an answer)
        try:
            titles, requests = await ask(client, artist.name, artist.titles)
        except LastFmError as exc:
            if exc.code in REFUSED:
                log.warning("Last.fm refused the key: its popularity numbers are deleted")
                await set_lastfm_numbers(db, state.model_copy(update={"refused": True}))
                await forget(db, library_id)
                await db.commit()
                return 0
            room -= 1
            errors += 1
            log.info("Last.fm on %s: %s", artist.mbid, exc)
            if errors >= MAX_ERRORS:
                break
            continue
        room -= requests
        errors = 0
        await keep(db, artist.mbid, titles, LASTFM)
        asked += 1
    if asked:
        if state.refused:
            await set_lastfm_numbers(db, state.model_copy(update={"refused": False}))
        await recompute_popularity(db, library_id)
    await db.commit()
    return asked
