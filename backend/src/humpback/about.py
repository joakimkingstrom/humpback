"""What's written about an artist or an album, from sources that can be asked. Each is found
through the MusicBrainz ID, so nothing is guessed by name, and kept with where it's from,
its revision and its licence, so the page can name it and a newer one can replace it:

- **Wikipedia**: the article's lead section (the whole of it, not the summary's first
  paragraph), through the MusicBrainz entry's link to Wikidata.
- **Last.fm**: the artist's biography or the album's wiki, with the API key an admin has
  set for scrobbling (nothing is asked without one).
- **Discogs**: the artist's profile, through the MusicBrainz entry's link to Discogs.
- **CritiqueBrainz**: an album's most popular review in English (many are the BBC's).

Which are asked, and which comes first where several have a text, is an admin's choice
(`order`, `set_order`; the music folder's own .nfo is one of the places). Text plugins that
are on (humpback.plugins) are asked too, and come after all of them. Looked up the first time
a page with nothing of its own is opened, and once a month after that."""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import logging
import re
from typing import Any, Literal

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.band_members import _english_title, _get_json, _wiki_links
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import AboutText
from humpback.plugins import asking as plugin_asking
from humpback.plugins import run as plugin_run
from humpback.plugins import store as plugin_store

log = logging.getLogger(__name__)

Kind = Literal["artist", "album"]

WIKIPEDIA = "wikipedia"
LASTFM = "lastfm"
DISCOGS = "discogs"
CRITIQUEBRAINZ = "critiquebrainz"
NFO = "nfo"  # the music folder's own artist.nfo and album.nfo (never asked: read by the scan)
NAMES = {
    WIKIPEDIA: "Wikipedia",
    LASTFM: "Last.fm",
    DISCOGS: "Discogs",
    CRITIQUEBRAINZ: "CritiqueBrainz",
}
# The sources asked, in the order they come first unless an admin chose another.
ASKED = (WIKIPEDIA, LASTFM, CRITIQUEBRAINZ, DISCOGS)
ORDER = (NFO, *ASKED)
# What each has a text about.
ABOUT: dict[str, tuple[str, ...]] = {
    WIKIPEDIA: ("artist", "album"),
    LASTFM: ("artist", "album"),
    DISCOGS: ("artist",),
    CRITIQUEBRAINZ: ("album",),
}
SETTINGS_KEY = "about_sources"
LASTFM_API = "https://ws.audioscrobbler.com/2.0/"
DISCOGS_API = "https://api.discogs.com"
CRITIQUEBRAINZ_API = "https://critiquebrainz.org/ws/1/review/"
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


async def order(db: AsyncSession) -> tuple[list[str], set[str]]:
    """The places a text comes from, first to last, and the ones switched off."""
    stored = await get_instance_value(db, SETTINGS_KEY) or {}
    first = [s for s in stored.get("order") or [] if s in ORDER]
    first = list(dict.fromkeys(first))
    return first + [s for s in ORDER if s not in first], {
        s for s in stored.get("off") or [] if s in ORDER
    }


async def set_order(db: AsyncSession, first: list[str], off: set[str]) -> None:
    kept = list(dict.fromkeys(s for s in first if s in ORDER))
    await put_instance_value(
        db,
        SETTINGS_KEY,
        {
            "order": kept + [s for s in ORDER if s not in kept],
            "off": sorted(s for s in off if s in ORDER),
        },
    )


async def asked(db: AsyncSession, kind: Kind) -> list[str]:
    """The sources asked about an artist or an album here: those not switched off (Last.fm
    only with a key), then the text plugins that are on and write about it."""
    from humpback.config import get_settings
    from humpback.db.instance import get_lastfm_api_key

    _, off = await order(db)
    out = [s for s in ASKED if s not in off and kind in ABOUT[s]]
    if LASTFM in out and not (await get_lastfm_api_key(db, get_settings()))[0]:
        out.remove(LASTFM)
    return out + [p.manifest.source for p in await _plugins(db, kind)]


async def _plugins(db: AsyncSession, kind: Kind) -> list[plugin_store.Active]:
    """The text plugins that are on, and write about this kind."""
    from humpback.config import get_settings

    found = await plugin_store.active(db, get_settings(), "text")
    return [p for p in found if p.manifest.ask.by == kind]


async def _from_plugin(
    db: AsyncSession, http: httpx.AsyncClient, kind: Kind, mbid: str, source: str
) -> dict[str, Any] | None:
    """What a text plugin has written about it, within its day's requests. Raises
    plugin_asking.AskError, and musicbrainz's errors."""
    plugin = next((p for p in await _plugins(db, kind) if p.manifest.source == source), None)
    if plugin is None:
        return None
    entry = await _links(http, kind, mbid)
    values = {"artist.mbid": mbid, "artist.name": str(entry.get("name") or "")}
    if kind == "album":
        values = {
            "album.mbid": str(entry.get("id") or mbid),
            "album.title": str(entry.get("title") or ""),
            "artist.name": "",
            "artist.mbid": "",
        }
        asks = (plugin.manifest.ask.url, *plugin.manifest.ask.headers.values())
        if any("{artist." in where for where in asks):
            group = await musicbrainz.lookup(
                http, "release-group", values["album.mbid"], "artist-credits"
            )
            credit = (group.get("artist-credit") or [{}])[0] or {}
            values["artist.name"] = str(credit.get("name") or "")
            values["artist.mbid"] = str((credit.get("artist") or {}).get("id") or "")
    if not await plugin_store.reserve(db, plugin, dt.date.today()):
        return None  # (today's requests are used up: asked again when it's due)
    return await plugin_run.text(plugin, values)


def _plain(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip()


async def _lastfm(
    db: AsyncSession, http: httpx.AsyncClient, agent: str, kind: Kind, mbid: str
) -> dict[str, Any] | None:
    from humpback.config import get_settings
    from humpback.db.instance import get_lastfm_api_key

    api_key, _ = await get_lastfm_api_key(db, get_settings())
    if not api_key:
        return None
    method = "artist.getinfo" if kind == "artist" else "album.getinfo"
    data = await _get_json(
        http,
        LASTFM_API,
        agent,
        {"method": method, "mbid": mbid, "api_key": api_key, "format": "json"},
    )
    found = (data or {}).get(kind) if isinstance(data, dict) else None
    if not isinstance(found, dict):
        return None
    wiki = found.get("bio" if kind == "artist" else "wiki") or {}
    # (The text ends in a link back to Last.fm and a line about the licence: said beside it.)
    text = _plain(html.unescape(re.split(r"<a\s+href=", str(wiki.get("content") or ""))[0]))
    if not text:
        return None
    page = str(found.get("url") or "")
    return {
        "text": text[:MOST],
        "url": f"{page}/+wiki" if page.startswith("https://www.last.fm/") else None,
        "revision": str(wiki.get("published") or "")[:40] or None,
        "licence": "CC BY-SA",
    }


_DISCOGS_ID = re.compile(r"^https://www\.discogs\.com/artist/(\d+)")


def discogs_plain(text: str) -> str:
    """A Discogs profile without its markup: [a=Name] and [l=Label] become the name,
    [url=…]words[/url] the words, [b] and [i] go, and references by number are dropped."""
    text = re.sub(r"\[(?:a|l)=([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[url=[^\]]*\](.*?)\[/url\]", r"\1", text, flags=re.S)
    text = re.sub(r"\[/?(?:b|i|u)\]", "", text)
    text = re.sub(r"\[(?:a|l|m|r)=?\d+\]", "", text)
    text = re.sub(r"\s*\(\s*\)", "", text)
    return _plain(re.sub(r"[ \t]{2,}", " ", text))


async def _discogs(
    http: httpx.AsyncClient, agent: str, entry: dict[str, Any]
) -> dict[str, Any] | None:
    found = None
    for rel in entry.get("relations") or []:
        url = str((rel.get("url") or {}).get("resource") or "")
        if rel.get("type") == "discogs" and (found := _DISCOGS_ID.match(url)):
            break
    if not found:
        return None
    data = await _get_json(http, f"{DISCOGS_API}/artists/{found[1]}", agent)
    if not isinstance(data, dict):
        return None
    text = discogs_plain(str(data.get("profile") or ""))
    if not text:
        return None
    return {
        "text": text[:MOST],
        "url": f"https://www.discogs.com/artist/{found[1]}",
        "revision": None,
        "licence": "CC0",
    }


async def _critiquebrainz(http: httpx.AsyncClient, agent: str, group: str) -> dict[str, Any] | None:
    data = await _get_json(
        http,
        CRITIQUEBRAINZ_API,
        agent,
        {
            "entity_id": group,
            "entity_type": "release_group",
            "review_type": "review",
            "language": LANGUAGE,
            "sort": "popularity",
            "limit": "1",
        },
    )
    reviews = (data or {}).get("reviews") if isinstance(data, dict) else None
    if not reviews or not isinstance(reviews[0], dict):
        return None
    review = reviews[0]
    text = _plain(str(review.get("text") or ""))
    if not text or not review.get("id"):
        return None
    return {
        "text": text[:MOST],
        "url": f"https://critiquebrainz.org/review/{review['id']}",
        "revision": str(review.get("last_updated") or "")[:40] or None,
        "licence": str((review.get("license") or {}).get("id") or "")[:40] or None,
    }


async def look_up_all(
    db: AsyncSession, http: httpx.AsyncClient, kind: Kind, mbid: str
) -> list[AboutText]:
    """Ask every source that's asked here and due, and keep the answers."""
    now = dt.datetime.now(dt.UTC)
    out = []
    for source in await asked(db, kind):
        row = await db.get(AboutText, (key(kind, mbid), source))
        if due(row, now):
            out.append(await look_up(db, http, kind, mbid, source))
    return out


async def look_up(
    db: AsyncSession, http: httpx.AsyncClient, kind: Kind, mbid: str, source: str = WIKIPEDIA
) -> AboutText:
    """Ask a source and keep the answer (none found is kept too, so it isn't asked again
    soon). An error keeps what was found before."""
    now = dt.datetime.now(dt.UTC)
    values: dict[str, Any] = {
        "text": None,
        "url": None,
        "revision": None,
        "language": LANGUAGE,
        "licence": LICENCE if source == WIKIPEDIA else None,
        "error": None,
        "checked_at": now,
        "network": False,  # this server's own asking
        "given_by": None,
        "sha256": None,
    }
    plugin = source.startswith("plugin:")
    try:
        agent = musicbrainz.user_agent(await musicbrainz.contact())
        if plugin:
            values |= await _from_plugin(db, http, kind, mbid, source) or {}
        elif source == LASTFM:
            values |= await _lastfm(db, http, agent, kind, mbid) or {}
        else:
            entry = await _links(http, kind, mbid)
            if source == DISCOGS:
                values |= await _discogs(http, agent, entry) or {}
            elif source == CRITIQUEBRAINZ:
                values |= await _critiquebrainz(http, agent, str(entry.get("id") or mbid)) or {}
            else:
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
    except plugin_asking.AskError as exc:
        values["error"] = str(exc)
    if plugin:
        await plugin_store.answered(db, source.removeprefix("plugin:"), values["error"])
    stmt = insert(AboutText).values(key=key(kind, mbid), source=source, **values)
    keep = {"error": values["error"], "checked_at": now} if values["error"] else values
    stmt = stmt.on_conflict_do_update(index_elements=[AboutText.key, AboutText.source], set_=keep)
    await db.execute(stmt)
    await db.commit()
    row = await db.get(AboutText, (key(kind, mbid), source), populate_existing=True)
    assert row is not None
    return row
