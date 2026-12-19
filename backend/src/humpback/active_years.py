"""The years an artist has been active, for artist pages ("1968-75, 1981-").

From the "years active" in the artist's English Wikipedia infobox, which has the breaks
("1968-1975, 1981-present"); else Wikidata's work period (one span); else, for a band,
its MusicBrainz life span (formed to split). A person's MusicBrainz life span is when they
were born and died, so it isn't used. The Wikipedia page is found as the artist's text is
(humpback.about): through the Wikidata link on their MusicBrainz page.

Looked up by the worker when an artist page asks and nothing is kept, or what's kept is a
month old; kept by the artist's MusicBrainz ID for every server (`artist_years`).
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.band_members import GROUP_TYPES, WIKIDATA_API, _get_json, _wiki_links
from humpback.db.models import ArtistYears

log = logging.getLogger(__name__)

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_PAGE = "https://en.wikipedia.org/wiki/"
WIKIDATA_ITEM = "https://www.wikidata.org/wiki/"
MUSICBRAINZ_ARTIST = "https://musicbrainz.org/artist/"
REFRESH_AFTER = dt.timedelta(days=30)
RETRY_AFTER = dt.timedelta(days=1)  # after an error
FIRST = 1800  # years before it are taken for a slip
MOST = 12  # periods kept

type Period = tuple[int, int | None]

_FIELD = re.compile(r"\|\s*years[ _]active\s*=", re.I)
_REFS = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", re.I | re.S)
# Notes and asides, whose years aren't periods: {{efn|...}}, {{small|(as Foo)}}, "(as Foo)".
_ASIDES = re.compile(r"\{\{\s*(?:efn|refn|sfn|small|r)\b[^{}]*\}\}|\([^()]*\)", re.I)
# {{start date|1970}}, {{end date and age|1995|5}}: the year.
_DATES = re.compile(r"\{\{\s*(?:start|end) date(?: and age)?\s*\|\s*(\d{4})[^{}]*\}\}", re.I)
_DASHES = re.compile(r"\{\{\s*(?:ndash|snd|spaced ndash|mdash)\s*\}\}|&ndash;|&mdash;", re.I)
# A year, maybe a decade ("1970s": left out), and maybe a dash and an end.
_PERIOD = re.compile(
    r"(?<!\d)(?P<start>\d{4})(?P<decade>s?)(?!\d)"
    r"(?:\s*(?P<dash>[-\u2013\u2014]|\bto\b)\s*(?P<end>present|now|current|\d{4}s?|\d{2}(?!\d))?)?",
    re.I,
)


def due(row: ArtistYears | None, now: dt.datetime) -> bool:
    if row is None:
        return True
    return now - row.checked_at > (RETRY_AFTER if row.error else REFRESH_AFTER)


def parse(value: str, this_year: int | None = None) -> list[Period]:
    """The periods in an infobox's "years active" ("1968-1975, 1981-present", a {{flatlist}}
    of them, ...): in order, overlapping ones joined; none for what can't be read (a decade)."""
    last = (this_year or dt.date.today().year) + 1
    text = _DASHES.sub("-", _DATES.sub(r"\1", _ASIDES.sub(" ", _REFS.sub(" ", value))))
    out: list[Period] = []
    for m in _PERIOD.finditer(text):
        start, end_text = int(m["start"]), m["end"] or ""
        if m["decade"] or end_text.lower().endswith("s"):
            continue
        end: int | None
        if end_text.isdigit() and len(end_text) == 2:  # "1968-75"
            end = start // 100 * 100 + int(end_text)
            end += 100 if end < start else 0
        elif end_text.isdigit():
            end = int(end_text)
        else:
            # "1981-present" and "1981-" go on; "2007" alone is that year.
            end = None if m["dash"] else start
        if not FIRST <= start <= last or (end is not None and not start <= end <= last):
            continue
        out.append((start, end))
    return join(out)[:MOST]


def join(periods: list[Period]) -> list[Period]:
    """In order, with periods that overlap or follow on (1968-75, 1975-80) as one."""
    out: list[Period] = []
    for start, end in sorted(periods, key=lambda p: (p[0], p[1] is None, p[1] or 0)):
        if out:
            s, e = out[-1]
            if e is None or start <= e + 1:
                out[-1] = (s, None if e is None or end is None else max(e, end))
                continue
        out.append((start, end))
    return out


def field(wikitext: str) -> str | None:
    """The infobox's "years active", up to the next field or the infobox's end (a template
    or link in it may have a "|" or go over several lines)."""
    m = _FIELD.search(wikitext)
    if not m:
        return None
    depth, i = 0, m.end()
    while i < len(wikitext):
        two = wikitext[i : i + 2]
        if two in ("{{", "[["):
            depth, i = depth + 1, i + 2
            continue
        if two in ("}}", "]]"):
            if depth == 0:
                break  # the infobox's end
            depth, i = depth - 1, i + 2
            continue
        if wikitext[i] == "|" and depth == 0:
            break  # the next field
        i += 1
    return wikitext[m.end() : i]


def from_wikitext(wikitext: str, this_year: int | None = None) -> list[Period]:
    """The periods in a page's infobox (none: it has no "years active")."""
    value = field(wikitext)
    return parse(value, this_year) if value else []


def _year(when: str) -> int | None:
    """The year of a Wikidata time ("+1968-00-00T00:00:00Z") or a MusicBrainz date ("1968-05")."""
    m = re.match(r"^\+?(\d{4})(?:-|$)", when or "")
    return int(m.group(1)) if m else None


def from_wikidata(entity: dict[str, Any]) -> list[Period]:
    """The work period on a Wikidata item (P2031 to P2032): one span, or none."""

    def first(prop: str) -> int | None:
        years = []
        for claim in (entity.get("claims") or {}).get(prop) or []:
            try:
                years.append(_year(str(claim["mainsnak"]["datavalue"]["value"]["time"])))
            except KeyError, TypeError:
                continue
        found = [y for y in years if y is not None]
        return (min if prop == "P2031" else max)(found) if found else None

    start, end = first("P2031"), first("P2032")
    if start is None or (end is not None and end < start):
        return []
    return [(start, end)]


def from_musicbrainz(artist: dict[str, Any]) -> list[Period]:
    """A band's life span on MusicBrainz (formed to split): one span, or none. Not a person's:
    theirs is when they were born and died."""
    if artist.get("type") not in GROUP_TYPES:
        return []
    span = artist.get("life-span") or {}
    start, end = _year(str(span.get("begin") or "")), _year(str(span.get("end") or ""))
    if start is None:
        return []
    if end is None and span.get("ended"):
        return []  # split up, but not known when
    return [(start, end)] if end is None or end >= start else []


async def _wikitext(http: httpx.AsyncClient, agent: str, title: str) -> tuple[str, str] | None:
    """The lead section's wikitext of an English Wikipedia page, and the page's address."""
    data = await _get_json(
        http,
        WIKIPEDIA_API,
        agent,
        {
            "action": "parse",
            "page": title,
            "prop": "wikitext",
            "section": "0",
            "redirects": "1",
            "format": "json",
            "formatversion": "2",
        },
    )
    try:
        text = str(data["parse"]["wikitext"])
        page = str(data["parse"]["title"])
    except KeyError, TypeError:
        return None
    return text, WIKIPEDIA_PAGE + quote(page.replace(" ", "_"), safe="()',!:")


async def _wikidata(http: httpx.AsyncClient, agent: str, qid: str) -> dict[str, Any]:
    data = await _get_json(
        http,
        WIKIDATA_API,
        agent,
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "sitelinks|claims",
            "sitefilter": "enwiki",
            "format": "json",
        },
    )
    try:
        entity = data["entities"][qid]
    except KeyError, TypeError:
        return {}
    return entity if isinstance(entity, dict) else {}


async def find(http: httpx.AsyncClient, agent: str, mbid: str) -> dict[str, Any]:
    """The periods, with where they're from: {periods, source, url} (no periods: none found)."""
    artist = await musicbrainz.lookup(http, "artist", mbid, "url-rels")
    qid, title = _wiki_links(artist)
    entity = await _wikidata(http, agent, qid) if qid else {}
    try:
        title = str(entity["sitelinks"]["enwiki"]["title"])
    except KeyError, TypeError:
        pass
    if title and (page := await _wikitext(http, agent, title)):
        if periods := from_wikitext(page[0]):
            return {"periods": periods, "source": "wikipedia", "url": page[1]}
    if periods := from_wikidata(entity):
        return {"periods": periods, "source": "wikidata", "url": WIKIDATA_ITEM + str(qid)}
    if periods := from_musicbrainz(artist):
        return {"periods": periods, "source": "musicbrainz", "url": MUSICBRAINZ_ARTIST + mbid}
    return {"periods": [], "source": None, "url": None}


async def look_up(db: AsyncSession, http: httpx.AsyncClient, mbid: str) -> ArtistYears:
    """Find an artist's years and keep them (none found is kept too, so they aren't asked
    for again soon). An error keeps what was found before."""
    now = dt.datetime.now(dt.UTC)
    values: dict[str, Any] = {
        "periods": [],
        "source": None,
        "url": None,
        "error": None,
        "checked_at": now,
    }
    try:
        agent = musicbrainz.user_agent(await musicbrainz.contact())
        found = await find(http, agent, mbid)
        values |= found | {"periods": [list(p) for p in found["periods"]]}
    except musicbrainz.NotFound:
        pass  # not on MusicBrainz (any more): nothing to show
    except musicbrainz.MusicBrainzError as exc:
        values["error"] = str(exc)
        log.info("Active years of %s: %s", mbid, exc)
    stmt = insert(ArtistYears).values(mbid=mbid, **values)
    keep = {"error": values["error"], "checked_at": now} if values["error"] else values
    stmt = stmt.on_conflict_do_update(index_elements=[ArtistYears.mbid], set_=keep)
    await db.execute(stmt)
    await db.commit()
    row = await db.get(ArtistYears, mbid, populate_existing=True)
    assert row is not None
    return row
