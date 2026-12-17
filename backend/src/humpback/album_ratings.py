"""How an album is rated at sources that can be asked, found through its MusicBrainz ID:

- **CritiqueBrainz**: the average of the ratings its reviewers gave the release group
  (1 to 5), and how many there are.
- **Discogs**: the community's rating of the release (1 to 5) and its count, through the
  MusicBrainz release group's link to a Discogs master, and that master's main release.

Kept on a scale of 0 to 10, as the library's other ratings are, with the count and the
page, and shown with the source's name: they're listeners' and reviewers' ratings, not a
critics' score. Looked up with the album's text (humpback.about), the first time its page
is opened and once a month after that; a source switched off there isn't asked here."""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import about, musicbrainz
from humpback.band_members import _get_json
from humpback.config import get_settings
from humpback.db.models import AlbumRating
from humpback.plugins import asking as plugin_asking
from humpback.plugins import run as plugin_run
from humpback.plugins import store as plugin_store

log = logging.getLogger(__name__)

SOURCES = (about.CRITIQUEBRAINZ, about.DISCOGS)
_MASTER = re.compile(r"^https://www\.discogs\.com/master/(\d+)")


def _out_of_ten(value: Any, count: Any) -> tuple[float, int] | None:
    try:
        rating, votes = float(value), int(count)
    except TypeError, ValueError:
        return None
    if not 0 < rating <= 5 or votes <= 0:
        return None
    return round(rating * 2, 2), votes


async def _critiquebrainz(http: httpx.AsyncClient, agent: str, group: str) -> dict[str, Any] | None:
    data = await _get_json(
        http,
        about.CRITIQUEBRAINZ_API,
        agent,
        {"entity_id": group, "entity_type": "release_group", "limit": "1"},
    )
    average = (data or {}).get("average_rating") if isinstance(data, dict) else None
    if not isinstance(average, dict):
        return None
    found = _out_of_ten(average.get("rating"), average.get("count"))
    if found is None:
        return None
    return {
        "rating": found[0],
        "votes": found[1],
        "url": f"https://critiquebrainz.org/release-group/{group}",
    }


async def _discogs(
    http: httpx.AsyncClient, agent: str, entry: dict[str, Any]
) -> dict[str, Any] | None:
    master = None
    for rel in entry.get("relations") or []:
        url = str((rel.get("url") or {}).get("resource") or "")
        if rel.get("type") == "discogs" and (master := _MASTER.match(url)):
            break
    if not master:
        return None
    data = await _get_json(http, f"{about.DISCOGS_API}/masters/{master[1]}", agent)
    release = (data or {}).get("main_release") if isinstance(data, dict) else None
    if not isinstance(release, int):
        return None
    data = await _get_json(http, f"{about.DISCOGS_API}/releases/{release}", agent)
    rated = ((data or {}).get("community") or {}).get("rating") if isinstance(data, dict) else None
    if not isinstance(rated, dict):
        return None
    found = _out_of_ten(rated.get("average"), rated.get("count"))
    if found is None:
        return None
    return {
        "rating": found[0],
        "votes": found[1],
        "url": f"https://www.discogs.com/master/{master[1]}",
    }


async def _plugins(db: AsyncSession) -> list[plugin_store.Active]:
    return await plugin_store.active(db, get_settings(), "album_rating")


def _shown(source: str, off: set[str] | list[str], plugins: set[str]) -> bool:
    """A source that's on: a plugin's only while it's on."""
    if source.startswith("plugin:"):
        return source in plugins
    return source not in off


async def held(db: AsyncSession, mbid: str) -> list[AlbumRating]:
    """The ratings kept for an album, from the sources that are on, the most rated first."""
    _, off = await about.order(db)
    plugins = {p.manifest.source for p in await _plugins(db)}
    rows = await db.scalars(select(AlbumRating).where(AlbumRating.mbid == mbid))
    found = [r for r in rows if r.rating is not None and _shown(r.source, off, plugins)]
    return sorted(found, key=lambda r: -(r.votes or 0))


async def due(db: AsyncSession, mbid: str, now: dt.datetime) -> bool:
    _, off = await about.order(db)
    rows = {
        r.source: r for r in await db.scalars(select(AlbumRating).where(AlbumRating.mbid == mbid))
    }
    for source in (*SOURCES, *(p.manifest.source for p in await _plugins(db))):
        row = rows.get(source)
        if source in off:
            continue
        if row is None or now - row.checked_at > (
            about.RETRY_AFTER if row.error else about.REFRESH_AFTER
        ):
            return True
    return False


async def look_up(db: AsyncSession, http: httpx.AsyncClient, mbid: str) -> int:
    """Ask the sources that are on about an album and keep what they say (nothing found is
    kept too, so it isn't asked again soon). Returns how many gave a rating."""
    now = dt.datetime.now(dt.UTC)
    _, off = await about.order(db)
    got = 0
    for source in SOURCES:
        if source in off:
            continue
        values: dict[str, Any] = {
            "rating": None,
            "votes": None,
            "url": None,
            "checked_at": now,
            "error": None,
        }
        try:
            agent = musicbrainz.user_agent(await musicbrainz.contact())
            entry = await about._links(http, "album", mbid)
            if source == about.DISCOGS:
                values |= await _discogs(http, agent, entry) or {}
            else:
                group = str(entry.get("id") or mbid)
                values |= await _critiquebrainz(http, agent, group) or {}
        except musicbrainz.NotFound:
            pass
        except musicbrainz.MusicBrainzError as exc:
            values["error"] = str(exc)
            log.info("Ratings of album %s: %s", mbid, exc)
        values["network"] = False  # (looked up here: this server's own, from now on)
        values["given_by"] = None
        keep = {"error": values["error"], "checked_at": now} if values["error"] else values
        await db.execute(
            insert(AlbumRating)
            .values(mbid=mbid, source=source, **values)
            .on_conflict_do_update(index_elements=["mbid", "source"], set_=keep)
        )
        got += values["rating"] is not None
    await db.commit()
    for plugin in await _plugins(db):
        got += await _from_plugin(db, http, plugin, mbid, now)
    return got


async def _from_plugin(
    db: AsyncSession,
    http: httpx.AsyncClient,
    plugin: plugin_store.Active,
    mbid: str,
    now: dt.datetime,
) -> int:
    """A plugin's rating of the album (humpback.plugins), kept like the others. Committed."""
    values: dict[str, Any] = {"rating": None, "votes": None, "url": None, "error": None}
    error = None
    try:
        entry = await about._links(http, "album", mbid)
        asked = {
            "album.mbid": str(entry.get("id") or mbid),
            "album.title": entry.get("title") or "",
        }
        if "{artist." in plugin.manifest.ask.url or any(
            "{artist." in v for v in plugin.manifest.ask.headers.values()
        ):
            credited = await musicbrainz.lookup(
                http, "release-group", asked["album.mbid"], "artist-credits"
            )
            first = ((credited.get("artist-credit") or [{}])[0]) or {}
            asked["artist.name"] = str(first.get("name") or "")
            asked["artist.mbid"] = str((first.get("artist") or {}).get("id") or "")
        if not await plugin_store.reserve(db, plugin, now.date()):
            return 0  # (today's requests are used up: asked again when it's due)
        values |= await plugin_run.album_rating(plugin, asked) or {}
    except musicbrainz.NotFound:
        pass
    except musicbrainz.MusicBrainzError as exc:
        values["error"] = str(exc)
    except plugin_asking.AskError as exc:
        values["error"] = error = str(exc)
    await plugin_store.answered(db, plugin.row.id, error)
    values |= {"checked_at": now, "network": False, "given_by": None}
    keep = {"error": values["error"], "checked_at": now} if values["error"] else values
    await db.execute(
        insert(AlbumRating)
        .values(mbid=mbid, source=plugin.manifest.source, **values)
        .on_conflict_do_update(index_elements=["mbid", "source"], set_=keep)
    )
    await db.commit()
    return int(values["rating"] is not None)
