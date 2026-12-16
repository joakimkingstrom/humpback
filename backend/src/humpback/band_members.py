"""A band's members, for artist pages: who's in it now and who was, with what they play, from
MusicBrainz ("member of band" relations); and for each member a short summary and photo from
English Wikipedia, found through the Wikidata link on their MusicBrainz page.

Looked up by the worker when an artist page asks and nothing is kept, or what's kept is a month
old; kept by the band's MusicBrainz ID for every server (`band_members`). Photos are only taken
from Wikimedia Commons (free licences; the page credits it), re-encoded, and kept under
DATA_DIR/band-members. Requests to Wikimedia carry Humpback's User-Agent with the admin's
MusicBrainz contact, as Wikimedia asks of tools.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.artwork.images import ImageError, thumbnail
from humpback.config import Settings
from humpback.db.models import BandMembers

log = logging.getLogger(__name__)

REFRESH_AFTER = dt.timedelta(days=30)
RETRY_AFTER = dt.timedelta(days=1)  # after an error
MAX_MEMBERS = 40  # an orchestra's list can be long
PHOTO_SIZE = 400
MAX_PHOTO_BYTES = 5 * 1024 * 1024
GROUP_TYPES = {"Group", "Orchestra", "Choir"}
# Relation attributes that aren't what someone plays.
NOT_INSTRUMENTS = {"original", "founder", "additional", "minor", "guest", "touring"}

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
COMMONS_FILE = "https://commons.wikimedia.org/wiki/File:"
QID = re.compile(r"/(Q\d+)$")
EN_WIKIPEDIA = re.compile(r"^https://en\.wikipedia\.org/wiki/(.+)$")


def folder(settings: Settings) -> Path:
    return settings.data_dir / "band-members"


def photo_path(settings: Settings, mbid: str) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, ".img")


def due(row: BandMembers | None, now: dt.datetime) -> bool:
    """Whether a band's members should be looked up (again)."""
    if row is None or row.peer_id is not None:
        # (A paired server's answer has no biographies or photos: those are fetched here.)
        return True
    return now - row.checked_at > (RETRY_AFTER if row.error else REFRESH_AFTER)


def members_of(band: dict[str, Any]) -> list[dict[str, Any]]:
    """A band's members from its MusicBrainz relations: each once (several stints merged),
    current members first, then by when they joined."""
    found: dict[str, dict[str, Any]] = {}
    ends: dict[str, list[str]] = {}
    for rel in band.get("relations") or []:
        if rel.get("type") != "member of band" or rel.get("direction") != "backward":
            continue
        artist = rel.get("artist") or {}
        mbid = str(artist.get("id") or "")
        if not musicbrainz.MBID.fullmatch(mbid):
            continue
        member = found.setdefault(
            mbid,
            {
                "mbid": mbid,
                "name": str(artist.get("name") or ""),
                "instruments": [],
                "begin": None,
                "end": None,
                "current": False,
                "founder": False,
            },
        )
        for attribute in (str(a) for a in rel.get("attributes") or []):
            if attribute == "original":
                member["founder"] = True
            elif attribute not in NOT_INSTRUMENTS and attribute not in member["instruments"]:
                member["instruments"].append(attribute)
        begin = rel.get("begin")
        if begin and (member["begin"] is None or str(begin) < member["begin"]):
            member["begin"] = str(begin)
        if not rel.get("ended"):
            member["current"] = True
        elif rel.get("end"):
            ends.setdefault(mbid, []).append(str(rel["end"]))
    for mbid, member in found.items():
        if not member["current"] and ends.get(mbid):
            member["end"] = max(ends[mbid])
    return sorted(
        found.values(),
        key=lambda m: (not m["current"], m["begin"] or "9999", m["name"].casefold()),
    )[:MAX_MEMBERS]


def _wiki_links(member: dict[str, Any]) -> tuple[str | None, str | None]:
    """A member's Wikidata item and English Wikipedia page title, from their URL relations."""
    qid = title = None
    for rel in member.get("relations") or []:
        url = str((rel.get("url") or {}).get("resource") or "")
        if rel.get("type") == "wikidata" and (m := QID.search(url)):
            qid = m.group(1)
        elif rel.get("type") == "wikipedia" and (m := EN_WIKIPEDIA.match(url)):
            title = unquote(m.group(1)).replace("_", " ")
    return qid, title


async def _get_json(
    http: httpx.AsyncClient, url: str, agent: str, params: dict[str, str] | None = None
) -> Any:
    try:
        resp = await http.get(url, params=params, headers={"User-Agent": agent}, timeout=20)
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    try:
        return resp.json()
    except ValueError:
        return None


async def _english_title(http: httpx.AsyncClient, agent: str, qid: str) -> str | None:
    data = await _get_json(
        http,
        WIKIDATA_API,
        agent,
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "sitelinks",
            "sitefilter": "enwiki",
            "format": "json",
        },
    )
    try:
        return str(data["entities"][qid]["sitelinks"]["enwiki"]["title"])
    except KeyError, TypeError:
        return None


async def _photo(
    http: httpx.AsyncClient, settings: Settings, agent: str, mbid: str, summary: dict[str, Any]
) -> str | None:
    """Keep the summary's photo when it's on Wikimedia Commons; its Commons page (the credit)."""
    small = str((summary.get("thumbnail") or {}).get("source") or "")
    original = str((summary.get("originalimage") or {}).get("source") or small)
    if "/wikipedia/commons/" not in small:
        return None  # not on Commons (a non-free image only Wikipedia may use)
    try:
        resp = await http.get(small, headers={"User-Agent": agent}, timeout=20)
    except httpx.HTTPError:
        return None
    if resp.status_code != 200 or len(resp.content) > MAX_PHOTO_BYTES:
        return None
    try:
        body, _ = await asyncio.to_thread(thumbnail, resp.content, PHOTO_SIZE)
    except ImageError:
        return None
    target = photo_path(settings, mbid)
    await asyncio.to_thread(_save, target, body)
    name = unquote(original.rsplit("/", 1)[-1])
    return COMMONS_FILE + quote(name.replace(" ", "_"))


def _save(target: Path, body: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.write_bytes(body)
    part.replace(target)


async def _wikipedia(
    http: httpx.AsyncClient, settings: Settings, agent: str, member: dict[str, Any]
) -> dict[str, Any]:
    """A member's Wikipedia summary, page and photo (all None when there's none)."""
    out: dict[str, Any] = {"bio": None, "page_url": None, "photo": False, "photo_page": None}
    try:
        details = await musicbrainz.lookup(http, "artist", member["mbid"], "url-rels")
    except musicbrainz.MusicBrainzError:
        return out
    qid, title = _wiki_links(details)
    if qid:
        title = await _english_title(http, agent, qid) or title
    if not title:
        return out
    summary = await _get_json(
        http, WIKIPEDIA_SUMMARY + quote(title.replace(" ", "_"), safe=""), agent
    )
    if not isinstance(summary, dict) or summary.get("type") != "standard":
        return out
    out["bio"] = str(summary.get("extract") or "") or None
    out["page_url"] = ((summary.get("content_urls") or {}).get("desktop") or {}).get("page")
    out["photo_page"] = await _photo(http, settings, agent, member["mbid"], summary)
    out["photo"] = out["photo_page"] is not None
    return out


async def look_up(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, mbid: str
) -> BandMembers:
    """Look a band's members up and keep them (a solo artist: kept as not a group)."""
    now = dt.datetime.now(dt.UTC)
    values: dict[str, Any] = {
        "is_group": False,
        "members": [],
        "error": None,
        "checked_at": now,
        "peer_id": None,  # this server's own answer now
    }
    try:
        band = await musicbrainz.lookup(http, "artist", mbid, "artist-rels")
        if band.get("type") in GROUP_TYPES:
            members = members_of(band)
            agent = musicbrainz.user_agent(await musicbrainz.contact())
            for member in members:
                member |= await _wikipedia(http, settings, agent, member)
            values |= {"is_group": True, "members": members}
    except musicbrainz.NotFound:
        pass  # not on MusicBrainz (any more): nothing to show
    except musicbrainz.MusicBrainzError as exc:
        values["error"] = str(exc)
        log.info("Band members of %s: %s", mbid, exc)
    stmt = insert(BandMembers).values(mbid=mbid, **values)
    if values["error"]:
        # Keep what was found before; try again tomorrow.
        stmt = stmt.on_conflict_do_update(
            index_elements=[BandMembers.mbid],
            set_={"error": values["error"], "checked_at": now},
        )
    else:
        stmt = stmt.on_conflict_do_update(index_elements=[BandMembers.mbid], set_=values)
    await db.execute(stmt)
    await db.commit()
    row = await db.get(BandMembers, mbid, populate_existing=True)
    assert row is not None
    return row
