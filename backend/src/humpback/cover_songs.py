"""Cover songs: whether a song in the library is a cover, and of whose song ("Cover of Nine
Inch Nails · Hurt"), from SecondHandSongs (https://secondhandsongs.com) and MusicBrainz.

An admin turns it on (Settings → Services → Cover songs) and picks the sources; a
SecondHandSongs API key is optional and only raises its rate limits. The worker looks songs
up gently, every ten minutes: songs people play and rate first, then the rest by popularity.
A song is looked up once (by its normalised artist and title, so other releases of it cost
nothing); one neither source knows is tried again after half a year, one that failed the
next day, and one only SecondHandSongs was asked about gets MusicBrainz's answer too once
MusicBrainz is turned on.

SecondHandSongs, within a budget of requests per minute, hour and day, an artist at a time:
a search for the artist (one request) and the list of everything SecondHandSongs has by them,
each marked original or not (a second request), settle all of the artist's songs at once.
Each cover found then costs one more request: its page names the original. So a library
takes about two requests per artist plus one per cover, not one or two per song.

MusicBrainz, for songs it doesn't know, when the files (or Plex) have the recording's
MusicBrainz ID: the recording's link to its song (the "work") says whether it's a cover (one
request, at MusicBrainz's pace; a second for a cover, for who recorded the song as their
own). It doesn't say whose recording is the original, so a MusicBrainz cover has the song's
title but no original artist, until someone chooses one among the library's songs of that
title.

A cover SecondHandSongs named the original artist of is asked of MusicBrainz too, when the
recording's ID is known: the artist is then known by MusicBrainz ID as well (one of those
who recorded the song as their own, by SecondHandSongs's name for them). MusicBrainz's
answer is kept as a claim, "cover/<recording>" (humpback.claims), which is what paired
servers pass on: whose song a cover is goes between servers by ID, never by name alone.

A re-recording of the artist's own song counts as an original, not a cover.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any

import httpx
from sqlalchemy import ColumnElement, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import claims, musicbrainz
from humpback.config import Settings
from humpback.db.instance import CoverSongsSettings, get_cover_songs
from humpback.db.models import SongCover
from humpback.sync.parse import normalise_artist, normalise_title

log = logging.getLogger(__name__)

API = "https://api.secondhandsongs.com"
SITE = "https://secondhandsongs.com"
UNKNOWN_AGAIN = dt.timedelta(days=180)
ERROR_AGAIN = dt.timedelta(days=1)
ARTIST_PAGE = 10  # artist search results looked at: exact names come first
NAMESAKES = 3  # artists of the same name whose lists are compared
MB_SITE = "https://musicbrainz.org"
MB_PER_RUN = 40  # songs asked about on MusicBrainz in one run (up to three requests each)
# The source of an answer an admin gave by hand (Cover songs never go over it).
MANUAL = "manual"
_MBID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class Limits:
    """Requests allowed (a little under SecondHandSongs' own limits)."""

    per_minute: int
    per_hour: int
    per_day: int


# Without a key SecondHandSongs reports 10 a minute and 100 an hour: a little under those,
# and 1000 a day to stay well within what it allows over a day.
WITHOUT_KEY = Limits(per_minute=9, per_hour=90, per_day=1000)
WITH_KEY = Limits(per_minute=60, per_hour=900, per_day=9000)
RUNS_PER_HOUR = 6  # the worker's schedule: every ten minutes


class Busy(Exception):
    """SecondHandSongs asked us to slow down (or is down): stop this run."""


@dataclass
class Found:
    status: str  # cover | original | unknown | error
    requests: int  # to SecondHandSongs
    original_artist: str | None = None
    original_title: str | None = None
    performance_url: str | None = None
    original_url: str | None = None
    error: str | None = None
    source: str = "secondhandsongs"
    work_url: str | None = None  # the song's page (API), from a cover's page; not kept
    mbid: str | None = None  # the recording MusicBrainz was asked about
    original_artist_mbid: str | None = None


def site_url(uri: str | None) -> str | None:
    """An API address as the page people can open."""
    return uri.replace(API, SITE, 1) if uri else None


class Client:
    """SecondHandSongs' API, a request at a time at `per_minute`."""

    def __init__(self, http: httpx.AsyncClient, api_key: str | None, limits: Limits) -> None:
        self.http = http
        self.headers = {"Accept": "application/json"}
        if api_key:
            self.headers["X-API-Key"] = api_key
        self.interval = 60.0 / limits.per_minute
        self._last = 0.0
        self.requests = 0

    async def get(self, path_or_url: str, **params: Any) -> dict[str, Any] | None:
        """The JSON object at an API path (or full API URL); None when it isn't there (404)."""
        body = await self.get_json(path_or_url, **params)
        return body if isinstance(body, dict) else None

    async def get_json(self, path_or_url: str, **params: Any) -> Any:
        """The JSON at an API path (or full API URL); None when it isn't there (404)."""
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        url = path_or_url if path_or_url.startswith("http") else f"{API}{path_or_url}"
        if not url.startswith(f"{API}/"):
            raise ValueError(f"not a SecondHandSongs API address: {url}")
        self.requests += 1
        try:
            resp = await self.http.get(url, params=params or None, headers=self.headers, timeout=30)
        except httpx.HTTPError as exc:
            raise Busy(f"SecondHandSongs couldn't be reached: {exc}") from exc
        finally:
            self._last = time.monotonic()
        if resp.status_code == 404:
            return None
        if resp.status_code in (403, 429) or resp.status_code >= 500:
            raise Busy(f"SecondHandSongs answered {resp.status_code}")
        resp.raise_for_status()
        if "json" not in resp.headers.get("content-type", ""):
            raise Busy("SecondHandSongs didn't answer with JSON")
        return resp.json()


def _name(entry: dict[str, Any] | None) -> str:
    performer = (entry or {}).get("performer") or {}
    return str(performer.get("name") or "") if isinstance(performer, dict) else ""


def _by_title(listing: Any) -> dict[str, list[dict[str, Any]]]:
    """An artist's performances by normalised title."""
    out: dict[str, list[dict[str, Any]]] = {}
    for entry in listing if isinstance(listing, list) else []:
        if isinstance(entry, dict) and entry.get("uri"):
            out.setdefault(normalise_title(str(entry.get("title") or "")), []).append(entry)
    return out


async def look_up_artist(client: Client, artist: str, titles: list[str]) -> dict[str, Found]:
    """Whether each of the artist's songs (normalised titles) is an original or a cover, from
    everything SecondHandSongs lists for them. A cover's original comes later (`look_up_original`):
    until then it has no original_url. Raises Busy to stop the run."""
    before = client.requests

    def every(found: Found) -> dict[str, Found]:
        found.requests = 0
        out = {title: replace(found) for title in titles}
        if titles:
            out[titles[0]].requests = client.requests - before
        return out

    try:
        found = await client.get("/search/artist", commonName=artist, pageSize=ARTIST_PAGE)
        key = normalise_artist(artist)
        namesakes = [
            str(r["uri"])
            for r in (found or {}).get("resultPage") or []
            if isinstance(r, dict)
            and r.get("uri")
            and normalise_artist(str(r.get("commonName") or "")) == key
        ][:NAMESAKES]
        # Of artists sharing the name, the one with most of these songs.
        best: dict[str, list[dict[str, Any]]] = {}
        for uri in namesakes:
            listing = _by_title(await client.get_json(f"{uri}/performances"))
            if len(listing.keys() & set(titles)) > len(best.keys() & set(titles)):
                best = listing
    except (httpx.HTTPStatusError, ValueError) as exc:
        return every(Found("error", 0, error=str(exc)[:500]))
    out = every(Found("unknown", 0))
    for title in titles:
        performances = best.get(title)
        if not performances:
            continue
        mine = next((p for p in performances if p.get("isOriginal") is True), None)
        match = mine or performances[0]
        out[title].status = "original" if mine else "cover"
        out[title].performance_url = site_url(str(match["uri"]))
    return out


async def look_up_original(client: Client, performance_url: str, artist: str) -> Found:
    """Whose song a cover is, from the cover's page on SecondHandSongs. Raises Busy."""
    before = client.requests
    try:
        detail = await client.get(performance_url.replace(SITE, API, 1))
    except (httpx.HTTPStatusError, ValueError) as exc:
        return Found("error", client.requests - before, error=str(exc)[:500])
    works: list[dict[str, Any]] = [
        o
        for o in (detail or {}).get("originals") or []
        if isinstance(o, dict) and isinstance(o.get("original"), dict)
    ]
    if not works:
        return Found("unknown", client.requests - before)
    original = works[0]["original"]
    work_url = str(works[0].get("uri") or "") or None
    if normalise_artist(_name(original)) == normalise_artist(artist):
        # Their own song, recorded again.
        return Found(
            "original",
            client.requests - before,
            performance_url=performance_url,
            work_url=work_url,
        )
    return Found(
        "cover",
        client.requests - before,
        original_artist=_name(original) or None,
        original_title=str(original.get("title") or "") or None,
        performance_url=performance_url,
        # Without the original's page, the cover's: either way no longer waiting for it.
        original_url=site_url(original.get("uri")) or performance_url,
        work_url=work_url,
    )


VERSIONS_FROM = 2  # other versions in the library waiting, for a song's page to be worth it


def settle_versions(
    work: dict[str, Any], waiting: set[tuple[str, str]]
) -> dict[tuple[str, str], Found]:
    """From a song's page (every version of it, the original first-recorded one named): the
    versions by artists in the library under the same title, as (artist key, title key) in
    `waiting`, each an original or a cover of it."""
    original: dict[str, Any] = work["original"] if isinstance(work.get("original"), dict) else {}
    original_key = normalise_artist(_name(original))
    out: dict[tuple[str, str], Found] = {}
    for version in work.get("versions") or []:
        if not isinstance(version, dict) or not version.get("uri"):
            continue
        key = (normalise_artist(_name(version)), normalise_title(str(version.get("title") or "")))
        if key not in waiting or key in out:
            continue
        page = site_url(str(version["uri"]))
        if version.get("isOriginal") is True or key[0] == original_key:
            out[key] = Found("original", 0, performance_url=page)
        else:
            out[key] = Found(
                "cover",
                0,
                original_artist=_name(original) or None,
                original_title=str(original.get("title") or "") or None,
                performance_url=page,
                original_url=site_url(original.get("uri")) or page,
            )
    return out


# --- MusicBrainz -----------------------------------------------------------------------------


def of_claim(mbid: str, value: dict[str, Any]) -> Found:
    """A cover claim (humpback.claims.cover_value) as a song's answer."""
    page = f"{MB_SITE}/recording/{mbid}"
    if value.get("cover") is None:
        return Found("unknown", 0, source="musicbrainz", mbid=mbid)
    if not value["cover"]:
        return Found("original", 0, performance_url=page, source="musicbrainz", mbid=mbid)
    return Found(
        "cover",
        0,
        original_artist=value.get("name"),
        original_title=value.get("title"),
        performance_url=page,
        original_url=f"{MB_SITE}/work/{value.get('work')}",
        source="musicbrainz",
        mbid=mbid,
        original_artist_mbid=value.get("artist"),
    )


async def ask_musicbrainz(
    db: AsyncSession, http: httpx.AsyncClient, mbid: str, hint: str | None = None
) -> dict[str, Any]:
    """MusicBrainz's answer about a recording, kept as this server's claim (a cover's: what
    paired servers are given). `hint`: the original artist's name, from another source;
    when MusicBrainz has an artist of that name among those who recorded the song as their
    own, the claim names them. Raises MusicBrainzError when MusicBrainz is busy or
    unreachable."""
    key = f"{claims.COVER}/{mbid}"
    value, raw = await claims.fetch(http, key)
    if value.get("cover") and hint and (artist := claims.named(value, name=hint)):
        name = next(one["name"] for one in value["by"] if one["mbid"] == artist)
        value = value | {"artist": artist, "name": name}
    if value.get("cover"):
        await claims.keep(db, key, value, raw, dt.datetime.now(dt.UTC))
    return value


async def look_up_musicbrainz(http: httpx.AsyncClient, mbid: str) -> Found:
    """Whether the recording is a cover, by MusicBrainz's link to its song. A cover gets the
    song's title, but no original artist: MusicBrainz doesn't say which of a song's
    recordings is the first, and guessing named the wrong one for songs with many (someone
    can choose the original among the library's songs of that title). Raises
    MusicBrainzError (not NotFound) when MusicBrainz is busy or unreachable."""
    value, _ = await claims.fetch(http, f"{claims.COVER}/{mbid}")
    return of_claim(mbid, value)


# --- the worker's runs -----------------------------------------------------------------------

# Every song in the libraries, once (by normalised artist and title): its artist and title as
# the library has them, a recording MBID (the files' tag first, then Plex's), how much people
# play and rate it, and what's known about it. "fresh": never looked up, or due again (an
# error a day ago, nothing found half a year ago), so asked of every source again.
_SONGS = """
    WITH songs AS (
        SELECT t.artist_key, t.title_norm,
               min(coalesce(t.original_title, ar.title)) AS artist, min(t.title) AS title,
               coalesce(
                   (array_agg(m.tags ->> 'musicbrainz_trackid') FILTER (
                        WHERE m.tags ->> 'musicbrainz_trackid' ~ :uuid))[1],
                   (array_agg(t.mbid) FILTER (WHERE t.mbid ~ :uuid))[1]
               ) AS mbid,
               bool_or(coalesce(s.user_rating, 0) > 0
                       OR greatest(s.view_count, s.listens) > 0) AS liked,
               sum(greatest(s.view_count, s.listens)) AS plays,
               max(coalesce(s.user_rating, 0)) AS rating,
               max(t.popularity) AS popularity
        FROM tracks t
        LEFT JOIN artists ar
          ON ar.library_id = t.library_id AND ar.rating_key = t.artist_rating_key
        LEFT JOIN user_item_state s ON s.library_id = t.library_id AND s.rating_key = t.rating_key
        LEFT JOIN media_files m ON m.library_id = t.library_id AND m.rating_key = t.rating_key
        WHERE t.artist_key IS NOT NULL AND t.artist_key <> ''
          AND coalesce(t.original_title, ar.title) IS NOT NULL
          AND lower(btrim(coalesce(t.original_title, ar.title)))
              NOT IN ('various artists', 'various', 'va', 'unknown artist')
        GROUP BY t.artist_key, t.title_norm
    ), known AS (
        SELECT songs.*, c.status, coalesce(c.tried, '') AS tried, c.source,
               coalesce(c.requests, 0) AS requests, c.performance_url, c.original_url,
               (c.artist_key IS NULL
                OR (c.status = 'error' AND c.checked_at < :error_before)
                OR (c.status = 'unknown' AND c.checked_at < :unknown_before)) AS fresh
        FROM songs LEFT JOIN song_covers c USING (artist_key, title_norm)
    )
"""
_FIRST = (
    "liked DESC NULLS LAST, plays DESC NULLS LAST, rating DESC NULLS LAST,"
    " popularity DESC NULLS LAST"
)

# Due on SecondHandSongs: fresh, or nothing found elsewhere before it was turned on.
_SHS_DUE = "(fresh OR (status = 'unknown' AND tried NOT LIKE '%secondhandsongs%'))"

# The artists with songs due on SecondHandSongs, the ones with songs people play first.
_ARTISTS = text(
    _SONGS  # noqa: S608 - constant SQL fragments
    + f"""
    SELECT artist_key, min(artist) AS artist,
           array_agg(title_norm ORDER BY {_FIRST}) AS titles,
           array_agg(tried ORDER BY {_FIRST}) AS tried,
           array_agg(fresh ORDER BY {_FIRST}) AS fresh
    FROM known WHERE {_SHS_DUE}
    GROUP BY artist_key
    ORDER BY bool_or(liked) DESC NULLS LAST, max(plays) DESC NULLS LAST,
             max(rating) DESC NULLS LAST, max(popularity) DESC NULLS LAST, artist_key
    LIMIT :limit
    """  # noqa: S608 - constant SQL fragments
)

# Covers found on SecondHandSongs whose original isn't known yet.
# Covers SecondHandSongs named the original artist of, whose recording MusicBrainz hasn't
# been asked about: for the artist's MusicBrainz ID.
_MB_IDS = text(
    _SONGS  # noqa: S608 - constant SQL fragments
    + f"""
    SELECT known.artist_key, known.title_norm, known.mbid, known.tried, c.original_artist
    FROM known JOIN song_covers c USING (artist_key, title_norm)
    WHERE known.mbid IS NOT NULL AND known.status = 'cover'
      AND known.source = 'secondhandsongs' AND c.original_artist IS NOT NULL
      AND c.mbid IS NULL AND known.tried NOT LIKE '%musicbrainz%'
    ORDER BY {_FIRST}, artist_key, title_norm
    LIMIT :limit
    """  # noqa: S608 - constant SQL fragments
)

_PENDING = text(
    _SONGS  # noqa: S608 - constant SQL fragments
    + f"""
    SELECT artist_key, title_norm, artist, performance_url, tried FROM known
    WHERE status = 'cover' AND source = 'secondhandsongs' AND original_url IS NULL
      AND performance_url IS NOT NULL
    ORDER BY {_FIRST}, artist_key, title_norm
    LIMIT :limit
    """  # noqa: S608 - constant SQL fragments
)

# Songs due on MusicBrainz (those with a recording MBID): fresh ones when SecondHandSongs is
# off, and ones SecondHandSongs (or a source turned off since) didn't know.
_MB_DUE = text(
    _SONGS  # noqa: S608 - constant SQL fragments
    + f"""
    SELECT artist_key, title_norm, artist, mbid, tried, fresh FROM known
    WHERE mbid IS NOT NULL
      AND ((fresh AND NOT :secondhandsongs)
           OR (NOT fresh AND status = 'unknown' AND tried NOT LIKE '%musicbrainz%'
               AND (tried LIKE '%secondhandsongs%' OR NOT :secondhandsongs)))
    ORDER BY {_FIRST}, artist_key, title_norm
    LIMIT :limit
    """  # noqa: S608 - constant SQL fragments
)


# Library songs with one of these titles, by other artists, still to be looked up on
# SecondHandSongs (as _SHS_DUE has it): what a song's page could settle.
_WAITING = text(
    """
    SELECT DISTINCT t.artist_key, t.title_norm
    FROM tracks t
    LEFT JOIN song_covers c USING (artist_key, title_norm)
    WHERE t.title_norm = ANY(:titles) AND t.artist_key <> :artist AND t.artist_key <> ''
      AND (c.artist_key IS NULL
           OR (c.status = 'error' AND c.checked_at < :error_before)
           OR (c.status = 'unknown'
               AND (c.checked_at < :unknown_before OR c.tried NOT LIKE '%secondhandsongs%')))
    """
)


def settled() -> ColumnElement[bool]:
    """A cover whose song is known: one the sources have a page for (a MusicBrainz cover has
    none until it names one), or one marked by hand."""
    return or_(SongCover.original_url.is_not(None), SongCover.source == MANUAL)


async def requests_since(db: AsyncSession, since: dt.datetime) -> int:
    used = await db.scalar(
        select(func.coalesce(func.sum(SongCover.requests), 0)).where(SongCover.checked_at >= since)
    )
    return int(used or 0)


async def budget(db: AsyncSession, limits: Limits, now: dt.datetime) -> int:
    """SecondHandSongs requests this run may make: a share of the hour's, within what's left
    of the hour's and the day's."""
    hour = limits.per_hour - await requests_since(db, now - dt.timedelta(hours=1))
    day = limits.per_day - await requests_since(db, now - dt.timedelta(days=1))
    return max(0, min(hour, day, -(-limits.per_hour // RUNS_PER_HOUR)))


def _tried(before: str, fresh: bool, source: str) -> list[str]:
    """The sources asked about a song: those before (unless it's asked about afresh) and this."""
    asked = [] if fresh else [t for t in before.split(",") if t]
    return [*dict.fromkeys([*asked, source])]


def original_keys(artist: str | None, title: str | None) -> tuple[str | None, str | None]:
    """A cover's original as tracks are keyed (artist_key, title_norm); both or neither."""
    if not artist or not title:
        return None, None
    return normalise_artist(artist), normalise_title(title)


async def _save(
    db: AsyncSession,
    artist_key: str,
    title_norm: str,
    found: Found,
    tried: list[str],
    *,
    more_requests: bool = False,
) -> None:
    """Upsert what's found. `more_requests`: add found.requests to the row's (a cover's
    original, asked for after its artist), rather than replace them."""
    artist_of, title_of = original_keys(found.original_artist, found.original_title)
    values: dict[str, Any] = {
        "status": found.status,
        "original_artist": found.original_artist,
        "original_title": found.original_title,
        "original_artist_key": artist_of,
        "original_title_norm": title_of,
        "performance_url": found.performance_url,
        "original_url": found.original_url,
        "mbid": found.mbid,
        "original_artist_mbid": found.original_artist_mbid,
        "source": found.source,
        "tried": ",".join(tried),
        "requests": found.requests,
        "error": found.error,
        "checked_at": dt.datetime.now(dt.UTC),
    }
    stmt = insert(SongCover).values(artist_key=artist_key, title_norm=title_norm, **values)
    if more_requests:
        values["requests"] = SongCover.requests + found.requests
    # (Never over an answer an admin gave by hand.)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["artist_key", "title_norm"],
            set_=values,
            where=SongCover.source != MANUAL,
        )
    )
    await db.commit()


def _limits(chosen: CoverSongsSettings) -> Limits:
    return WITH_KEY if chosen.api_key else WITHOUT_KEY


async def _secondhandsongs(
    db: AsyncSession, client: Client, allowed: int, params: dict[str, Any], versions: bool
) -> set[tuple[str, str]]:
    """Covers' originals left from earlier runs, then artists (and their covers' originals),
    until the run's budget is spent. Raises Busy."""
    done: set[tuple[str, str]] = set()
    settled: set[tuple[str, str]] = set()  # by a song's other versions, this run

    async def original(artist_key: str, title: str, artist: str, url: str, tried: str) -> None:
        found = await look_up_original(client, url, artist)
        await _save(db, artist_key, title, found, tried.split(","), more_requests=True)
        done.add((artist_key, title))
        if versions and found.work_url and client.requests + 1 <= allowed:
            await other_versions(artist_key, title, found)

    async def other_versions(artist_key: str, title: str, found: Found) -> None:
        """The song's page, when two or more of its versions in the library are waiting: it
        settles them all (one request instead of one each)."""
        titles = {title}
        if found.original_title:
            titles.add(normalise_title(found.original_title))
        waiting = {
            (r.artist_key, r.title_norm)
            for r in (
                await db.execute(_WAITING, params | {"titles": list(titles), "artist": artist_key})
            ).all()
        } - done
        if len(waiting) < VERSIONS_FROM:
            return
        before = client.requests
        try:
            work = await client.get(str(found.work_url))
        except httpx.HTTPStatusError, ValueError:
            work = None
        # The request counts against the cover whose page led here.
        await db.execute(
            update(SongCover)
            .where(SongCover.artist_key == artist_key, SongCover.title_norm == title)
            .values(requests=SongCover.requests + (client.requests - before))
        )
        await db.commit()
        for key, versions_found in settle_versions(work or {}, waiting).items():
            await _save(db, key[0], key[1], versions_found, ["secondhandsongs", "versions"])
            done.add(key)
            settled.add(key)

    pending = (await db.execute(_PENDING, params | {"limit": allowed})).all()
    for row in pending:
        if client.requests + 1 > allowed:
            return done
        await original(row.artist_key, row.title_norm, row.artist, row.performance_url, row.tried)
    artists = (await db.execute(_ARTISTS, params | {"limit": allowed // 2 + 1})).all()
    for artist in artists:
        # Leaving out songs settled by their song's other versions since this run began.
        due = [
            (title, tried, fresh)
            for title, tried, fresh in zip(artist.titles, artist.tried, artist.fresh, strict=True)
            if (artist.artist_key, title) not in settled
        ]
        if not due:
            continue
        if client.requests + 2 > allowed:  # an artist takes two
            break
        # (Artists sharing a name take a request each more, a little past the budget maybe.)
        found_all = await look_up_artist(client, artist.artist, [t for t, _, _ in due])
        tried_now: dict[str, str] = {}
        for title, tried, fresh in due:
            tried_now[title] = ",".join(_tried(tried, fresh, "secondhandsongs"))
            await _save(db, artist.artist_key, title, found_all[title], tried_now[title].split(","))
            done.add((artist.artist_key, title))
        for title, _, _ in due:
            found = found_all[title]
            if (artist.artist_key, title) in settled:
                continue  # settled by another cover's song page just now
            if found.status == "cover" and found.performance_url:
                if client.requests + 1 > allowed:
                    return done  # the next run's
                await original(artist.artist_key, title, artist.artist,
                               found.performance_url, tried_now[title])  # fmt: skip
    return done


async def run(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    now: dt.datetime | None = None,
) -> int:
    """Look up the songs due, within this run's budgets. Returns how many were looked up."""
    chosen = await get_cover_songs(db, settings)
    if not chosen.enabled or not (chosen.secondhandsongs or chosen.musicbrainz):
        return 0
    now = now or dt.datetime.now(dt.UTC)
    params: dict[str, Any] = {
        "error_before": now - ERROR_AGAIN,
        "unknown_before": now - UNKNOWN_AGAIN,
        "uuid": _MBID.pattern,
        "secondhandsongs": chosen.secondhandsongs,
    }
    done: set[tuple[str, str]] = set()
    if chosen.secondhandsongs:
        limits = _limits(chosen)
        allowed = await budget(db, limits, now)
        client = Client(http, chosen.api_key, limits)
        try:
            done |= await _secondhandsongs(db, client, allowed, params, chosen.song_versions)
        except Busy as exc:
            log.info("cover songs on SecondHandSongs paused: %s", exc)
    if chosen.musicbrainz:
        rows = (await db.execute(_MB_DUE, params | {"limit": MB_PER_RUN})).all()
        for row in rows:
            try:
                found = of_claim(row.mbid, await ask_musicbrainz(db, http, row.mbid))
            except musicbrainz.MusicBrainzError as exc:
                log.info("cover songs on MusicBrainz paused: %s", exc)
                break
            await _save(db, row.artist_key, row.title_norm, found,
                        _tried(row.tried, row.fresh, "musicbrainz"))  # fmt: skip
            done.add((row.artist_key, row.title_norm))
        else:
            # SecondHandSongs's covers, by MusicBrainz ID too (not counted: they're looked up).
            left = MB_PER_RUN - len(rows)
            for row in (await db.execute(_MB_IDS, params | {"limit": left})).all() if left else ():
                try:
                    value = await ask_musicbrainz(db, http, row.mbid, row.original_artist)
                except musicbrainz.MusicBrainzError as exc:
                    log.info("cover songs on MusicBrainz paused: %s", exc)
                    break
                await db.execute(
                    update(SongCover)
                    .where(
                        SongCover.artist_key == row.artist_key,
                        SongCover.title_norm == row.title_norm,
                        SongCover.source == "secondhandsongs",
                    )
                    .values(
                        mbid=row.mbid,
                        original_artist_mbid=value.get("artist") if value.get("cover") else None,
                        tried=",".join(_tried(row.tried, False, "musicbrainz")),
                    )
                )
                await db.commit()
    return len(done)


# Songs SecondHandSongs was asked about itself (not settled by another version's page): what
# its artists have cost so far, covers' originals included.
_ASKED = "(tried LIKE '%secondhandsongs%' AND tried NOT LIKE '%versions%')"

# Songs, artists and covers left to look up on SecondHandSongs, for the estimate.
_LEFT = text(
    _SONGS  # noqa: S608 - constant SQL fragments
    + f"""
    SELECT count(*) AS songs,
           count(status) AS checked,
           count(*) FILTER (WHERE status = 'cover') AS covers,
           count(*) FILTER (WHERE tried LIKE '%versions%') AS by_versions,
           count(*) FILTER (WHERE {_SHS_DUE}) AS songs_due,
           count(DISTINCT artist_key) FILTER (WHERE {_SHS_DUE}) AS artists_due,
           count(DISTINCT artist_key) FILTER (WHERE {_SHS_DUE} AND liked) AS artists_due_played,
           coalesce(sum(requests) FILTER (WHERE {_ASKED}), 0) AS asked_requests,
           count(DISTINCT artist_key) FILTER (WHERE {_ASKED}) AS asked_artists,
           count(*) FILTER (WHERE status = 'cover' AND source = 'secondhandsongs'
                            AND original_url IS NULL) AS pending
    FROM known
    """  # noqa: S608 - constant SQL fragments
)
COVER_SHARE = 0.05  # of songs, before enough are looked up to tell
COVER_SHARE_FROM = 500  # songs looked up before their share of covers is used instead
PER_ARTIST = 2  # requests an artist takes (before enough have been done to tell)
PER_ARTIST_FROM = 50  # artists done before what they cost is used instead


async def progress(db: AsyncSession, now: dt.datetime | None = None) -> dict[str, Any]:
    """Songs in the libraries, looked up, and covers found; and about how many SecondHandSongs
    requests the rest takes (two an artist, one a cover) (for the settings card)."""
    now = now or dt.datetime.now(dt.UTC)
    row = (
        await db.execute(
            _LEFT,
            {
                "error_before": now - ERROR_AGAIN,
                "unknown_before": now - UNKNOWN_AGAIN,
                "uuid": _MBID.pattern,
            },
        )
    ).one()
    if row.asked_artists >= PER_ARTIST_FROM:
        # What the artists done so far cost (their covers' originals too) is the best guide to
        # what the rest will: the covers' originals already found, then that for each artist.
        per_artist: float | None = row.asked_requests / row.asked_artists
        requests_left = row.pending + round(row.artists_due * per_artist)
        played = round(row.artists_due_played * per_artist)
    else:
        share = row.covers / row.checked if row.checked >= COVER_SHARE_FROM else COVER_SHARE
        per_artist = None
        requests_left = PER_ARTIST * row.artists_due + row.pending + round(row.songs_due * share)
        played = PER_ARTIST * row.artists_due_played
    return {
        "songs": row.songs,
        "checked": row.checked,
        "covers": row.covers,
        "by_versions": row.by_versions,
        "requests_left": requests_left,
        "requests_left_played": played,
        "requests_per_artist": per_artist,
    }
