"""Today in music: what happened in music on this day, for Play's "Today in music" widget.

- **Your library's**: albums that came out on this day (by their release dates), and the births and
  deaths of your artists, and the bands formed and split, from Wikidata (by the MusicBrainz IDs
  the library has: exact matches, no guessing by name), with MusicBrainz's life-span where
  Wikidata has nothing.
- **The world's**: music events from Wikipedia's "On this day" (kept when a page it links to is
  described as music: a band, a musician, an album, a concert...), music films from Wikidata (by
  their first release), and the number ones of the Billboard Hot 100, the UK singles chart and
  Sverigetopplistan, read from Wikipedia's lists (CC BY-SA, credited on the widget).

All of it is fetched and kept by the worker (`refresh`), and only once someone has the widget;
nothing is looked up while the page loads. Requests to Wikimedia carry Humpback's User-Agent
with the admin's MusicBrainz contact, as Wikimedia asks of tools.
"""

from __future__ import annotations

import asyncio
import calendar
import datetime as dt
import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.db.models import (
    Artist,
    ArtistDay,
    ArtistDayCheck,
    NumberOne,
    TodayCheck,
    TodayPage,
    User,
)
from humpback.sync.parse import normalise_artist

log = logging.getLogger(__name__)

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_PAGE = "https://en.wikipedia.org/wiki/"
ON_THIS_DAY = "https://en.wikipedia.org/api/rest_v1/feed/onthisday/{kind}/{month:02d}/{day:02d}"
SPARQL = "https://query.wikidata.org/sparql"

# How often each thing is read again.
EVENTS_EVERY = dt.timedelta(days=30)
FILMS_EVERY = dt.timedelta(days=7)
CURRENT_PAGE_EVERY = dt.timedelta(days=7)  # the list with this year's number ones
PAGE_EVERY = dt.timedelta(days=60)  # older lists
ARTISTS_EVERY = dt.timedelta(days=90)
RETRY_AFTER = dt.timedelta(days=1)
WIKIDATA_BATCH = 200
MUSICBRAINZ_EACH_RUN = 300  # one a second: about five minutes
PAGE_PAUSE = 1.0  # between Wikipedia's pages


@dataclass(frozen=True)
class Chart:
    name: str
    first: dt.date  # its first week (the lists may start earlier, with what came before it)

    def pages(self, year: int) -> list[str]:
        raise NotImplementedError

    def current(self, year: int) -> str:
        """The page with this year's number ones."""
        raise NotImplementedError


class _Billboard(Chart):
    def pages(self, year: int) -> list[str]:
        return [f"List of Billboard Hot 100 number ones of {y}" for y in range(1958, year + 1)]

    def current(self, year: int) -> str:
        return f"List of Billboard Hot 100 number ones of {year}"


class _UK(Chart):
    def pages(self, year: int) -> list[str]:
        return [
            f"List of UK singles chart number ones of the {d}s" for d in range(1950, year + 1, 10)
        ]

    def current(self, year: int) -> str:
        return f"List of UK singles chart number ones of the {year // 10 * 10}s"


class _Sweden(Chart):
    def pages(self, year: int) -> list[str]:
        return ["List of number-one singles and albums in Sweden"]

    def current(self, year: int) -> str:
        return "List of number-one singles and albums in Sweden"


CHARTS: dict[str, Chart] = {
    "billboard": _Billboard("Billboard Hot 100", dt.date(1958, 8, 4)),
    "uk": _UK("UK Singles Chart", dt.date(1952, 11, 14)),
    # Topplistan from November 1975 (the page's earlier lists are Kvällstoppen's, albums too).
    "se": _Sweden("Sverigetopplistan", dt.date(1975, 11, 14)),
}


# --- Wikipedia's tables -------------------------------------------------------------------


@dataclass
class _Cell:
    header: bool
    rowspan: int
    colspan: int
    text: list[str] = field(default_factory=list)
    link: str | None = None

    @property
    def value(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.text)).strip()


@dataclass
class _Table:
    heading: str
    rows: list[list[_Cell]] = field(default_factory=list)


def _span(attrs: dict[str, str | None], name: str) -> int:
    m = re.match(r"\d+", attrs.get(name) or "")
    return max(1, min(int(m.group()), 200)) if m else 1


_VOID = {"br", "img", "link", "meta", "wbr", "hr", "input", "source", "col", "area"}


class _Tables(HTMLParser):
    """A page's wikitables, as rows of cells, each with the heading it's under. Footnote marks,
    styles and tables inside tables are left out."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[_Table] = []
        self._heading: list[str] | None = None
        self._last_heading = ""
        self._table: _Table | None = None
        self._depth = 0  # tables inside the wikitable being read
        self._cell: _Cell | None = None
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if self._skip:  # inside a footnote mark: count what opens in it, to know where it ends
            self._skip += tag not in _VOID
            return
        if tag in ("sup", "style", "script") or (
            tag == "span" and "sortkey" in (a.get("class") or "")
        ):
            self._skip = 1
        elif tag in ("h2", "h3", "h4"):
            self._heading = []
        elif tag == "table":
            if self._table is not None:
                self._depth += 1
            elif "wikitable" in (a.get("class") or ""):
                self._table = _Table(self._last_heading)
        elif self._table is None or self._depth:
            return
        elif tag == "tr":
            self._table.rows.append([])
        elif tag in ("td", "th") and self._table.rows:
            self._cell = _Cell(tag == "th", _span(a, "rowspan"), _span(a, "colspan"))
            self._table.rows[-1].append(self._cell)
        elif tag == "a" and self._cell is not None and self._cell.link is None:
            href = a.get("href") or ""
            if href.startswith("/wiki/") and "new" not in (a.get("class") or "").split():
                self._cell.link = WIKIPEDIA_PAGE + href.removeprefix("/wiki/")
        elif tag == "br" and self._cell is not None:
            self._cell.text.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._skip:
            self._skip -= tag not in _VOID
            return
        if tag in ("h2", "h3", "h4") and self._heading is not None:
            self._last_heading = re.sub(r"\s+", " ", "".join(self._heading)).strip()
            self._heading = None
        elif tag == "table" and self._table is not None:
            if self._depth:
                self._depth -= 1
            else:
                self.tables.append(self._table)
                self._table = None
        elif tag in ("td", "th"):
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._heading is not None:
            self._heading.append(data)
        elif self._cell is not None and not self._depth:
            self._cell.text.append(data)


def _grid(rows: list[list[_Cell]]) -> list[list[_Cell]]:
    """Rows with each cell where it shows: a cell spanning rows is in each of them (and one
    spanning columns in each column)."""
    below: dict[int, tuple[_Cell, int]] = {}  # column -> (cell, rows it still spans)
    out: list[list[_Cell]] = []
    for row in rows:
        line: list[_Cell] = []
        cells = list(row)
        while cells or any(c >= len(line) for c in below):
            col = len(line)
            if col in below:
                cell, left = below.pop(col)
                if left > 1:
                    below[col] = (cell, left - 1)
                line.append(cell)
                continue
            if not cells:
                line.append(_Cell(False, 1, 1))  # a gap (a row shorter than the ones above)
                continue
            cell = cells.pop(0)
            for _ in range(cell.colspan):
                if cell.rowspan > 1:
                    below[len(line)] = (cell, cell.rowspan - 1)
                line.append(cell)
        out.append(line)
    return out


_MONTHS = {name.casefold(): i for i, name in enumerate(calendar.month_name) if name}
_MONTH = "|".join(calendar.month_name[1:])
_DMY = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH})\b(?:,?\s+(\d{{4}}))?", re.I)
_MDY = re.compile(rf"\b({_MONTH})\s+(\d{{1,2}})\b(?:,?\s+(\d{{4}}))?", re.I)
_YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
_MARKS = re.compile('["“”†‡§¶*^#♦◊]')


def _year(text: str) -> int | None:
    m = _YEAR.search(text)
    return int(m.group(1)) if m else None


def _date(text: str, year: int | None) -> dt.date | None:
    """A list's date: "15 December 1979", "January 5" (the year from the heading or page)..."""
    m = _DMY.search(text)
    if m:
        day, month, y = m.group(1), m.group(2), m.group(3)
    elif m := _MDY.search(text):
        month, day, y = m.group(1), m.group(2), m.group(3)
    else:
        return None
    try:
        return dt.date(int(y) if y else year or 0, _MONTHS[month.casefold()], int(day))
    except ValueError:
        return None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", _MARKS.sub("", text)).strip(" /")


@dataclass(frozen=True)
class Entry:
    """A number one, from the week it got there (until the next one)."""

    starts: dt.date
    title: str
    artist: str
    link: str | None


def _first(names: list[str], words: tuple[str, ...], but: str = "\0") -> int | None:
    return next(
        (i for i, n in enumerate(names) if any(w in n for w in words) and but not in n), None
    )


def number_ones(html: str, page_year: int | None = None) -> list[Entry]:
    """The number ones in a Wikipedia list of them: each table with a date, a song and an
    artist column (found by their headings), the year from the date, a row across the table
    with the year, the heading above the table, or the page's."""
    tables = _Tables()
    tables.feed(html)
    out: list[Entry] = []
    for table in tables.tables:
        if re.search(r"\b(most|longest|by artist|by record label|by label)\b", table.heading, re.I):
            continue
        year = _year(table.heading) or page_year
        head: tuple[int, int, int] | None = None
        for line in _grid(table.rows):
            if head is None:
                if not line or not all(c.header for c in line):
                    break  # no headings: not a list of number ones
                names = [c.value.casefold() for c in line]
                if any(w in n for n in names for w in ("released", "certified", "million")):
                    break  # sales records, not the chart's weeks
                found = (
                    _first(names, ("date",)),
                    _first(names, ("song", "single", "title"), but="album"),
                    _first(names, ("artist", "performer")),
                )
                if found[0] is None or found[1] is None or found[2] is None:
                    break
                head = (found[0], found[1], found[2])
                continue
            if len({id(c) for c in line}) == 1:  # a row across the table: a year
                year = _year(line[0].value) or year
                continue
            when_c, song_c, artist_c = head
            if len(line) <= max(head):
                continue
            when = _date(line[when_c].value, year)
            title, artist = _clean(line[song_c].value), _clean(line[artist_c].value)
            if when and title and artist:
                out.append(Entry(when, title, artist, line[song_c].link))
    return out


# --- what's due ---------------------------------------------------------------------------


def month_day(day: dt.date) -> str:
    return f"{day.month:02d}-{day.day:02d}"


def on_day(month_day_: str, year: int) -> dt.date:
    """The date of a "MM-DD" in a year (29 February: the 28th in other years)."""
    month, day = int(month_day_[:2]), int(month_day_[3:])
    if month == 2 and day == 29 and not calendar.isleap(year):
        day = 28
    return dt.date(year, month, day)


# Play's home widgets that show it ("today": the one widget before it was split, 5 Dec).
WIDGETS = ("today", "todayreleases", "todaypeople", "todaynumberones", "todaymore")


async def wanted(db: AsyncSession) -> bool:
    """Whether anyone has one of its widgets (nothing is fetched until someone adds one)."""
    found = await db.scalar(
        select(User.id)
        .where(
            or_(
                *(User.preferences["play_home"].contains([w]) for w in WIDGETS),
                # (The iPhone app's Home too.)
                *(User.preferences["phone"]["home"].contains([w]) for w in WIDGETS),
            )
        )
        .limit(1)
    )
    return found is not None


async def _due(db: AsyncSession, key: str, every: dt.timedelta, now: dt.datetime) -> bool:
    row = await db.get(TodayCheck, key)
    if row is None:
        return True
    return now - row.checked_at >= (RETRY_AFTER if row.error else every)


async def _checked(db: AsyncSession, key: str, now: dt.datetime, error: str | None = None) -> None:
    stmt = insert(TodayCheck).values(key=key, checked_at=now, error=error)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[TodayCheck.key], set_={"checked_at": now, "error": error}
        )
    )


async def _keep_page(
    db: AsyncSession, source: str, day: str, items: list[dict[str, Any]], now: dt.datetime
) -> None:
    stmt = insert(TodayPage).values(source=source, day=day, items=items, fetched_at=now)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[TodayPage.source, TodayPage.day],
            set_={"items": items, "fetched_at": now},
        )
    )


# --- Wikipedia's "On this day" ------------------------------------------------------------

# A page described as music ("American rock band", "1967 single by the Beatles"...).
MUSIC = re.compile(
    r"\b(music\w*|band|singer|songwriter|rapper|composer|guitarist|drummer|bassist|pianist|"
    r"vocalist|conductor|concert|recording|orchestra|opera|album|song by|single by|ep by|"
    r"record label|disc jockey)\b",
    re.I,
)


def music_events(feed: dict[str, Any]) -> list[dict[str, Any]]:
    """The events in an "On this day" feed with a page described as music: {year, text,
    link} (the link: that page), newest first. Its "selected" ones repeat some of its events in
    other words: one sharing a music page with an event of the same year is left out."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()  # (year, music page)
    for kind in ("events", "selected"):
        for event in feed.get(kind) or []:
            year = event.get("year")
            text = re.sub(r"\s*\(pictured\)", "", event.get("text") or "").strip()
            if not isinstance(year, int) or not text:
                continue
            pages = [
                p for p in event.get("pages") or [] if MUSIC.search(p.get("description") or "")
            ]
            titles = {(year, p.get("title") or "") for p in pages}
            if not pages or titles & seen:
                continue
            seen |= titles
            link = ((pages[0].get("content_urls") or {}).get("desktop") or {}).get("page")
            out.append({"year": year, "text": text, "link": link})
    return sorted(out, key=lambda e: -e["year"])


async def _events(
    db: AsyncSession, http: httpx.AsyncClient, headers: dict[str, str], day: str, now: dt.datetime
) -> None:
    month, d = int(day[:2]), int(day[3:])
    feed: dict[str, Any] = {}
    for kind in ("selected", "events"):
        resp = await http.get(
            ON_THIS_DAY.format(kind=kind, month=month, day=d), headers=headers, timeout=30
        )
        resp.raise_for_status()
        feed[kind] = resp.json().get(kind) or []
    await _keep_page(db, "events", day, music_events(feed), now)


# --- Wikidata's music films ---------------------------------------------------------------

# Musical film, concert film, rockumentary, music documentary film, music-themed film.
FILM_GENRES = ("Q842256", "Q430525", "Q1800833", "Q110593123", "Q109733358")
FILMS_QUERY = """SELECT ?f ?title ?date ?links WHERE {
  VALUES ?g { GENRES }
  ?f wdt:P136 ?g ; wdt:P31 wd:Q11424 ; wikibase:sitelinks ?links ; p:P577 ?st .
  ?st psv:P577 ?v . ?v wikibase:timeValue ?date ; wikibase:timePrecision 11 .
  ?article schema:about ?f ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title .
}""".replace("GENRES", " ".join(f"wd:{g}" for g in FILM_GENRES))
FILMS_A_DAY = 10
_FILM = re.compile(r"\s+\((?:\d{4} )?(?:[\w-]+ )*film\)$")


def _when(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value.lstrip("+")[:10])
    except ValueError:
        return None


def films_by_day(bindings: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Wikidata's music films by the day they first came out ("MM-DD"): {year, title, link,
    links}, the best known first (by how many Wikipedias have a page on them)."""
    first: dict[str, tuple[dt.date, str, int]] = {}
    for b in bindings:
        when = _when(b["date"]["value"])
        if when is None or when.year < 1900:
            continue
        film, title = b["f"]["value"], b["title"]["value"]
        links = int(b.get("links", {}).get("value") or 0)
        if film not in first or when < first[film][0]:
            first[film] = (when, title, links)
    days: dict[str, list[dict[str, Any]]] = {}
    for when, title, links in first.values():
        link = WIKIPEDIA_PAGE + title.replace(" ", "_")
        days.setdefault(month_day(when), []).append(
            {"year": when.year, "title": _FILM.sub("", title), "link": link, "links": links}
        )
    return {
        day: sorted(items, key=lambda f: -f["links"])[:FILMS_A_DAY] for day, items in days.items()
    }


async def _sparql(
    http: httpx.AsyncClient, headers: dict[str, str], query: str
) -> list[dict[str, Any]]:
    resp = await http.post(
        SPARQL,
        data={"query": query},
        headers=headers | {"Accept": "application/sparql-results+json"},
        timeout=90,
    )
    resp.raise_for_status()
    bindings: list[dict[str, Any]] = resp.json()["results"]["bindings"]
    return bindings


async def _films(
    db: AsyncSession, http: httpx.AsyncClient, headers: dict[str, str], now: dt.datetime
) -> None:
    days = films_by_day(await _sparql(http, headers, FILMS_QUERY))
    await db.execute(delete(TodayPage).where(TodayPage.source == "films"))
    for day, items in days.items():
        await _keep_page(db, "films", day, items, now)


# --- number ones --------------------------------------------------------------------------


async def _page_html(http: httpx.AsyncClient, headers: dict[str, str], title: str) -> str | None:
    """A Wikipedia page's HTML (None: there's no such page, as for a year not started)."""
    resp = await http.get(
        WIKIPEDIA_API,
        params={
            "action": "parse",
            "page": title,
            "prop": "text",
            "redirects": "1",
            "formatversion": "2",
            "format": "json",
        },
        headers=headers,
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        if data["error"].get("code") == "missingtitle":
            return None
        raise ValueError(data["error"].get("info") or "Wikipedia refused")
    text: str = data["parse"]["text"]
    return text


async def _chart_page(
    db: AsyncSession, http: httpx.AsyncClient, headers: dict[str, str], key: str, title: str
) -> int:
    chart = CHARTS[key]
    html = await _page_html(http, headers, title)
    if html is None:
        return 0
    year = _year(title) if key == "billboard" else None
    entries = {e.starts: e for e in number_ones(html, year) if e.starts >= chart.first}
    await db.execute(delete(NumberOne).where(NumberOne.chart == key, NumberOne.page == title))
    for e in entries.values():
        values = {"title": e.title, "artist": e.artist, "link": e.link, "page": title}
        stmt = insert(NumberOne).values(chart=key, starts=e.starts, **values)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[NumberOne.chart, NumberOne.starts], set_=values
            )
        )
    return len(entries)


# --- your artists' days -------------------------------------------------------------------

ARTIST_PROPS = {"P569": "born", "P570": "died", "P571": "formed", "P576": "split"}
# Every item with the MusicBrainz ID, with its name, its days when it has any: an ID is now and
# then on a second item by mistake (Franz Ferdinand's on an 18th-century prince's).
ARTISTS_QUERY = """SELECT ?mbid ?item ?label ?prop ?date WHERE {
  VALUES ?mbid { MBIDS }
  ?item wdt:P434 ?mbid .
  OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) IN ("en", "mul")) }
  OPTIONAL {
    VALUES ?prop { p:P569 p:P570 p:P571 p:P576 }
    ?item ?prop ?st . ?st wikibase:rank ?rank . ?st ?psv ?v .
    ?v wikibase:timeValue ?date ; wikibase:timePrecision 11 .
    FILTER(?rank != wikibase:DeprecatedRank)
    FILTER(STRSTARTS(STR(?psv), "http://www.wikidata.org/prop/statement/value/"))
  }
}"""
GROUP_TYPES = {"Group", "Orchestra", "Choir"}


def _value(b: dict[str, Any], key: str) -> str | None:
    value = (b.get(key) or {}).get("value")
    return value if isinstance(value, str) else None


def wikidata_days(
    bindings: list[dict[str, Any]], names: dict[str, set[str]] | None = None
) -> dict[str, dict[str, dt.date]]:
    """Artists' days from Wikidata, by MBID: {born|died|formed|split: date} (the earliest of
    each, where there are several). From one item an MBID: the only one with it, or else the
    one named as the artist is in the library (`names`: MBID to normalised names); with
    several and none of them that, none (MusicBrainz is asked instead)."""
    items: dict[str, dict[str, dict[str, dt.date]]] = {}  # MBID: item: days
    labels: dict[str, set[str]] = {}  # item: its names, normalised
    for b in bindings:
        mbid, item = _value(b, "mbid"), _value(b, "item")
        if mbid is None or item is None:
            continue
        days = items.setdefault(mbid, {}).setdefault(item, {})
        if (label := _value(b, "label")) is not None:
            labels.setdefault(item, set()).add(normalise_artist(label))
        kind = ARTIST_PROPS.get((_value(b, "prop") or "").rsplit("/", 1)[-1])
        when = _when(_value(b, "date") or "")
        if kind is None or when is None:
            continue
        if kind not in days or when < days[kind]:
            days[kind] = when
    out: dict[str, dict[str, dt.date]] = {}
    for mbid, found in items.items():
        if len(found) > 1:
            named = (names or {}).get(mbid, set())
            found = {item: d for item, d in found.items() if labels.get(item, set()) & named}
        if len(found) == 1 and (days := next(iter(found.values()))):
            out[mbid] = days
    return out


def musicbrainz_days(artist: dict[str, Any]) -> dict[str, dt.date]:
    """An artist's days from MusicBrainz's life-span (full dates only)."""
    span = artist.get("life-span") or {}
    group = artist.get("type") in GROUP_TYPES
    person = artist.get("type") == "Person"
    out: dict[str, dt.date] = {}
    for end, kind in (
        ("begin", "formed" if group else "born"),
        ("end", "split" if group else "died"),
    ):
        value = span.get(end) or ""
        if (group or person) and len(value) == 10 and (when := _when(value)):
            out[kind] = when
    return out


async def _keep_days(
    db: AsyncSession, mbid: str, days: dict[str, dt.date], source: str | None, now: dt.datetime
) -> None:
    await db.execute(delete(ArtistDay).where(ArtistDay.mbid == mbid))
    for kind, when in days.items():
        db.add(ArtistDay(mbid=mbid, kind=kind, day=when, month_day=month_day(when)))
    stmt = insert(ArtistDayCheck).values(mbid=mbid, source=source, checked_at=now)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[ArtistDayCheck.mbid], set_={"source": source, "checked_at": now}
        )
    )


async def _artists(
    db: AsyncSession, http: httpx.AsyncClient, headers: dict[str, str], now: dt.datetime
) -> int:
    """Your artists' days, for those not looked at lately (Wikidata, then MusicBrainz)."""
    checked = select(ArtistDayCheck.mbid).where(ArtistDayCheck.checked_at > now - ARTISTS_EVERY)
    rows = await db.execute(
        select(Artist.mbid, Artist.title)
        .where(Artist.mbid.is_not(None), Artist.mbid.not_in(checked))
        .distinct()
    )
    names: dict[str, set[str]] = {}  # (an artist on two servers may be named two ways)
    for mbid, title in rows.all():
        if mbid and musicbrainz.MBID.fullmatch(mbid):
            names.setdefault(mbid, set()).add(normalise_artist(title))
    mbids = list(names)
    found = 0
    not_on_wikidata: list[str] = []
    for start in range(0, len(mbids), WIKIDATA_BATCH):
        batch = mbids[start : start + WIKIDATA_BATCH]
        values = " ".join(f'"{m}"' for m in batch)
        days = wikidata_days(
            await _sparql(http, headers, ARTISTS_QUERY.replace("MBIDS", values)), names
        )
        for mbid in batch:
            if mbid in days:
                await _keep_days(db, mbid, days[mbid], "wikidata", now)
                found += 1
            else:
                not_on_wikidata.append(mbid)
        await db.commit()
    if await musicbrainz.contact() is None:
        not_on_wikidata = []  # MusicBrainz isn't asked until an admin gives a contact
    for mbid in not_on_wikidata[:MUSICBRAINZ_EACH_RUN]:
        try:
            artist = await musicbrainz.lookup(http, "artist", mbid)
        except musicbrainz.NotFound:
            artist = {}
        except musicbrainz.MusicBrainzError as exc:
            log.info("Today in music: MusicBrainz: %s", exc)
            break  # busy: the rest another night
        days_mb = musicbrainz_days(artist)
        await _keep_days(db, mbid, days_mb, "musicbrainz" if days_mb else None, now)
        found += bool(days_mb)
        await db.commit()
    return found


# --- the worker ---------------------------------------------------------------------------


async def refresh(
    db: AsyncSession, http: httpx.AsyncClient, days: list[str] | None = None
) -> dict[str, int]:
    """Fetch what's due (while anyone has the widget): `days` ("MM-DD") for Wikipedia's
    events, yesterday, today and tomorrow when not given (time zones). Returns what was done."""
    if not await wanted(db):
        return {}
    headers = {"User-Agent": musicbrainz.user_agent(await musicbrainz.contact())}
    now = dt.datetime.now(dt.UTC)
    today = now.date()
    done = {"events": 0, "films": 0, "number_ones": 0, "artists": 0}
    if days is None:
        days = [month_day(today + dt.timedelta(days=d)) for d in (-1, 0, 1)]
    for day in days:
        row = await db.get(TodayPage, ("events", day))
        if row is None or now - row.fetched_at >= EVENTS_EVERY:
            try:
                await _events(db, http, headers, day, now)
                done["events"] += 1
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                log.info("Today in music: events of %s: %s", day, exc)
    await db.commit()
    if await _due(db, "films", FILMS_EVERY, now):
        try:
            await _films(db, http, headers, now)
            await _checked(db, "films", now)
            done["films"] = 1
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            await db.rollback()
            await _checked(db, "films", now, str(exc)[:500])
            log.info("Today in music: films: %s", exc)
        await db.commit()
    for key, chart in CHARTS.items():
        current = chart.current(today.year)
        for title in chart.pages(today.year):
            every = CURRENT_PAGE_EVERY if title == current else PAGE_EVERY
            if not await _due(db, f"page:{title}", every, now):
                continue
            try:
                done["number_ones"] += await _chart_page(db, http, headers, key, title)
                await _checked(db, f"page:{title}", now)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                await db.rollback()
                await _checked(db, f"page:{title}", now, str(exc)[:500])
                log.info("Today in music: %s: %s", title, exc)
            await db.commit()
            await asyncio.sleep(PAGE_PAUSE)
    try:
        done["artists"] = await _artists(db, http, headers, now)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        await db.rollback()
        log.info("Today in music: artists: %s", exc)
    await db.commit()
    return done
