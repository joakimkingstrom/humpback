"""What's written about an artist or an album, from a source that can be asked: Wikipedia's
lead section (the whole of it, not the summary's first paragraph), found through the
MusicBrainz ID's own link to Wikidata, so nothing is guessed by name. Kept with where it's
from, the page's revision and its licence, so the page can name it and a newer one can
replace it. Looked up the first time a page with nothing of its own is opened, and once a
month after that."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from typing import Any, Literal

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.band_members import _english_title, _get_json, _wiki_links
from humpback.db.models import AboutText

log = logging.getLogger(__name__)

Kind = Literal["artist", "album"]

WIKIPEDIA = "wikipedia"
NAMES = {WIKIPEDIA: "Wikipedia"}
LICENCE = "CC BY-SA 4.0"
LANGUAGE = "en"
API = "https://en.wikipedia.org/w/api.php"
REFRESH_AFTER = dt.timedelta(days=30)
RETRY_AFTER = dt.timedelta(days=1)  # after an error
MOST = 20_000  # letters kept of a text


def digest(url: str | None, text: str) -> str:
    """What servers compare when a text is passed on: the page's address and the text, to
    the letter (humpback.federation.texts)."""
    return hashlib.sha256(f"{url or ''}\n{text}".encode()).hexdigest()


def key(kind: Kind, mbid: str) -> str:
    return f"{kind}/{mbid}"


def due(row: AboutText | None, now: dt.datetime) -> bool:
    if row is None:
        return True
    return now - row.checked_at > (RETRY_AFTER if row.error else REFRESH_AFTER)


async def _links(http: httpx.AsyncClient, kind: Kind, mbid: str) -> dict[str, Any]:
    """The MusicBrainz entry with the links to Wikidata and Wikipedia: the artist, or the
    album's release group (the ID may be a release's or a release group's)."""
    if kind == "artist":
        return await musicbrainz.lookup(http, "artist", mbid, "url-rels")
    try:
        release = await musicbrainz.lookup(http, "release", mbid, "release-groups")
        group = str((release.get("release-group") or {}).get("id") or "")
    except musicbrainz.NotFound:
        group = mbid
    return await musicbrainz.lookup(http, "release-group", group, "url-rels")


async def _lead(http: httpx.AsyncClient, agent: str, title: str) -> dict[str, Any] | None:
    """The page's lead section as plain text, with its address and revision."""
    data = await _get_json(
        http,
        API,
        agent,
        {
            "action": "query",
            "prop": "extracts|info",
            "exintro": "1",
            "explaintext": "1",
            "inprop": "url",
            "redirects": "1",
            "titles": title,
            "format": "json",
            "formatversion": "2",
        },
    )
    try:
        page = data["query"]["pages"][0]
    except KeyError, IndexError, TypeError:
        return None
    if not isinstance(page, dict) or page.get("missing"):
        return None
    text = str(page.get("extract") or "").strip()
    if not text:
        return None
    return {
        "text": text[:MOST],
        "url": str(page.get("fullurl") or "") or None,
        "revision": str(page.get("lastrevid") or "") or None,
    }


async def look_up(db: AsyncSession, http: httpx.AsyncClient, kind: Kind, mbid: str) -> AboutText:
    """Ask the source and keep the answer (none found is kept too, so it isn't asked again
    soon). An error keeps what was found before."""
    now = dt.datetime.now(dt.UTC)
    values: dict[str, Any] = {
        "text": None,
        "url": None,
        "revision": None,
        "language": LANGUAGE,
        "licence": LICENCE,
        "error": None,
        "checked_at": now,
        "network": False,  # this server's own asking
        "sha256": None,
    }
    try:
        entry = await _links(http, kind, mbid)
        agent = musicbrainz.user_agent(await musicbrainz.contact())
        qid, title = _wiki_links(entry)
        if qid:
            title = await _english_title(http, agent, qid) or title
        if title:
            values |= await _lead(http, agent, title) or {}
            if values["text"]:
                values["sha256"] = digest(values["url"], values["text"])
    except musicbrainz.NotFound:
        pass  # not on MusicBrainz (any more): nothing to show
    except musicbrainz.MusicBrainzError as exc:
        values["error"] = str(exc)
        log.info("About %s %s: %s", kind, mbid, exc)
    stmt = insert(AboutText).values(key=key(kind, mbid), source=WIKIPEDIA, **values)
    keep = {"error": values["error"], "checked_at": now} if values["error"] else values
    stmt = stmt.on_conflict_do_update(index_elements=[AboutText.key, AboutText.source], set_=keep)
    await db.execute(stmt)
    await db.commit()
    row = await db.get(AboutText, (key(kind, mbid), WIKIPEDIA), populate_existing=True)
    assert row is not None
    return row
