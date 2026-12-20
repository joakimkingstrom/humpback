"""Today in music: nothing is fetched until someone has the widget; then the worker reads
Wikipedia's events (music ones only), Wikidata's music films (by their first release) and
artists' days (by MusicBrainz ID), and the charts' lists of number ones; the widget shows your
library's anniversaries first, and each person's charts."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback import today
from humpback.api.routes import today as today_route
from humpback.api.schemas import TodayWorldOut
from humpback.db import get_sessionmaker
from humpback.db.models import Artist, LibraryConnection
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db

RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
YEAR = dt.date.today().year

BILLBOARD_2016 = """<h2>Chart history</h2><table class="wikitable"><tbody>
<tr><th>No.</th><th>Issue date</th><th>Song</th><th>Artist(s)</th><th>Ref.</th></tr>
<tr><td rowspan="2">1</td><td>May 14</td><td rowspan="2">"<a href="/wiki/One_Dance">One Dance</a>"
<sup><a href="#n1"><span>[</span>1<span>]</span></a></sup></td><td rowspan="2">Drake</td>
<td><sup>[2]</sup></td></tr>
<tr><td>May 21</td><td></td></tr>
<tr><td>2</td><td>May 28</td><td>"Panda"</td><td>Desiigner</td><td></td></tr>
</tbody></table>"""
UK_2010S = """<table class="wikitable"><tbody>
<tr><th>No.</th><th>Artist</th><th>Single</th><th>Week ending date</th></tr>
<tr><th colspan="4">2016</th></tr>
<tr><th>1</th><td>Drake</td><td>"<a href="/wiki/One_Dance">One Dance</a>" †</td>
<td><span>23 April 2016</span></td></tr>
</tbody></table>
<h2>Million-selling records</h2><table class="wikitable"><tbody>
<tr><th>Artist</th><th>Song</th><th>Date released</th></tr>
<tr><td>Someone</td><td>"Not a number one"</td><td>20 May 2016</td></tr>
</tbody></table>"""
SWEDEN = """<h3>2016</h3><table class="wikitable"><tbody>
<tr><th>Week</th><th>Date</th><th>Song title</th><th>Performer</th><th>Album title</th>
<th>Performer</th></tr>
<tr><td>20</td><td>20 May</td><td>"Cheap Thrills"</td><td>Sia</td><td>Views</td><td>Drake</td></tr>
</tbody></table>
<h3>Most weeks at number one on the albums chart</h3><table class="wikitable"><tbody>
<tr><th>Weeks</th><th>Date</th><th>Album title</th><th>Performer</th></tr>
<tr><td>9</td><td>20 May 2016</td><td>An album</td><td>Someone</td></tr></tbody></table>"""


def wikipedia(request: httpx.Request) -> httpx.Response:
    page = request.url.params["page"]
    html = {
        "List of Billboard Hot 100 number ones of 2016": BILLBOARD_2016,
        "List of UK singles chart number ones of the 2010s": UK_2010S,
        "List of number-one singles and albums in Sweden": SWEDEN,
    }.get(page)
    if html is None:
        return httpx.Response(200, json={"error": {"code": "missingtitle"}})
    return httpx.Response(200, json={"parse": {"title": page, "text": html}})


def binding(**values: str) -> dict[str, Any]:
    return {k: {"value": v} for k, v in values.items()}


def sparql(request: httpx.Request) -> httpx.Response:
    query = request.content.decode()
    if "P434" in query:  # artists
        rows = [
            binding(
                mbid=RADIOHEAD,
                item="http://www.wikidata.org/entity/Q44190",
                label="Radiohead",
                prop="http://www.wikidata.org/prop/P571",
                date="1985-05-21T00:00:00Z",
            )
        ]
    else:  # films: one twice (the earliest counts), one on another day
        rows = [
            binding(f="Q1", title="Rock Film (1984 film)", date="1984-05-21T00:00:00Z", links="40"),
            binding(f="Q1", title="Rock Film (1984 film)", date="1985-02-01T00:00:00Z", links="40"),
            binding(f="Q2", title="Concert", date="1980-05-21T00:00:00Z", links="90"),
            binding(f="Q3", title="Another", date="1999-06-01T00:00:00Z", links="5"),
        ]
    return httpx.Response(200, json={"results": {"bindings": rows}})


EVENTS = {
    "events": [
        {
            "year": 1991,
            "text": "A band plays a famous concert.",
            "pages": [
                {
                    "description": "English rock band",
                    "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/A_Band"}},
                }
            ],
        },
        {
            "year": 1990,
            "text": "A treaty is signed.",
            "pages": [{"description": "Country in Europe"}],
        },
    ]
}


async def test_today_in_music(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(today, "PAGE_PAUSE", 0)
    plex.router.get(today.WIKIPEDIA_API).mock(side_effect=wikipedia)
    plex.router.post(today.SPARQL).mock(side_effect=sparql)
    plex.router.get(url__regex=r"/feed/onthisday/selected/05/21").mock(
        return_value=httpx.Response(200, json={"selected": []})
    )
    plex.router.get(url__regex=r"/feed/onthisday/events/05/21").mock(
        return_value=httpx.Response(200, json=EVENTS)
    )
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await db.commit()

    # Nobody has the widget: nothing is fetched.
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await today.refresh(db, http, ["05-21"]) == {}

    me = (await owner.get("/api/auth/me")).json()
    # The iPhone app's Home counts too.
    phone = me["preferences"] | {"phone": {"home": ["todaymore"]}}
    await owner.put("/api/auth/me/preferences", json=phone, headers=CSRF)
    async with get_sessionmaker()() as db:
        assert await today.wanted(db)
    await owner.put("/api/auth/me/preferences", json=me["preferences"], headers=CSRF)
    async with get_sessionmaker()() as db:
        assert not await today.wanted(db)
    prefs = me["preferences"] | {"play_home": ["played", "todaymore"]}
    assert prefs["today_charts"] == ["billboard", "uk", "se"]
    await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)

    on = f"{YEAR}-05-21"
    first = (await owner.get("/api/today", params={"library_id": sid, "date": on})).json()
    assert first["pending"] is True
    # Your library's straight away: OK Computer came out on 21 May 1997.
    assert [(x["kind"], x["title"], x["years"]) for x in first["library"]] == [
        ("album", "OK Computer", YEAR - 1997)
    ]

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        done = await today.refresh(db, http, ["05-21"])
    assert done["events"] == 1 and done["films"] == 1 and done["artists"] == 1
    assert done["number_ones"] == 5  # three weeks on Billboard, one each on the others

    body = (await owner.get("/api/today", params={"library_id": sid, "date": on})).json()
    assert body["pending"] is False
    assert {(x["kind"], x["title"], x["year"]) for x in body["library"]} == {
        ("album", "OK Computer", 1997),
        ("formed", "Radiohead", 1985),
    }
    assert [(e["year"], e["text"], e["link"]) for e in body["events"]] == [
        (1991, "A band plays a famous concert.", "https://en.wikipedia.org/wiki/A_Band")
    ]
    # The best known, newest first; a film counts from its first release.
    assert [(f["year"], f["text"]) for f in body["films"]] == [
        (1984, "Rock Film"),
        (1980, "Concert"),
    ]
    tens = [
        (n["chart"], n["year"], n["text"], n["artist"])
        for n in body["number_ones"]
        if n["year"] == 2016
    ]
    if YEAR % 10 == 6:
        assert tens == [
            ("billboard", 2016, "One Dance", "Drake"),
            ("uk", 2016, "One Dance", "Drake"),
            ("se", 2016, "Cheap Thrills", "Sia"),
        ]
    links = {n["link"] for n in body["number_ones"]}
    assert links <= {"https://en.wikipedia.org/wiki/One_Dance", None}

    # Only the charts someone picks.
    await owner.put("/api/auth/me/preferences", json=prefs | {"today_charts": ["se"]}, headers=CSRF)
    body = (await owner.get("/api/today", params={"library_id": sid, "date": on})).json()
    assert body["charts"] == ["se"] and {n["chart"] for n in body["number_ones"]} <= {"se"}


def test_number_ones_reads_the_lists() -> None:
    bb = today.number_ones(BILLBOARD_2016, 2016)
    assert [(e.starts, e.title, e.artist) for e in bb] == [
        (dt.date(2016, 5, 14), "One Dance", "Drake"),
        (dt.date(2016, 5, 21), "One Dance", "Drake"),
        (dt.date(2016, 5, 28), "Panda", "Desiigner"),
    ]
    assert bb[0].link == "https://en.wikipedia.org/wiki/One_Dance"
    # A year row across the table; sales tables left out.
    assert [(e.starts, e.title) for e in today.number_ones(UK_2010S)] == [
        (dt.date(2016, 4, 23), "One Dance")
    ]
    # The singles' columns, not the albums'; the year from the heading; "most weeks" left out.
    assert [(e.starts, e.title, e.artist) for e in today.number_ones(SWEDEN)] == [
        (dt.date(2016, 5, 20), "Cheap Thrills", "Sia")
    ]


def test_music_events_and_days() -> None:
    assert [e["year"] for e in today.music_events(EVENTS)] == [1991]
    assert today.on_day("02-29", 2023) == dt.date(2023, 2, 28)
    assert today.musicbrainz_days(
        {"type": "Group", "life-span": {"begin": "1985", "end": "2011-05-21"}}
    ) == {"split": dt.date(2011, 5, 21)}
    assert today.musicbrainz_days({"type": "Person", "life-span": {"begin": "1968-10-07"}}) == {
        "born": dt.date(1968, 10, 7)
    }
    assert json.dumps(today.films_by_day([])) == "{}"


FRANZ = "aa7a2827-f74b-473c-bd79-03d065835cf7"
BAND, PRINCE = "http://www.wikidata.org/entity/Q173180", "http://www.wikidata.org/entity/Q108374"
P = "http://www.wikidata.org/prop/"


def test_one_wikidata_item_an_artist() -> None:
    """Franz Ferdinand's MusicBrainz ID is also on an 18th-century prince's item, by mistake:
    the band didn't die in 1805."""
    rows = [
        binding(mbid=FRANZ, item=BAND, label="Franz Ferdinand"),
        binding(
            mbid=FRANZ,
            item=PRINCE,
            label="Joseph Ferdinand Maria of Salern",
            prop=P + "P569",
            date="1718-09-24T00:00:00Z",
        ),
        binding(
            mbid=FRANZ,
            item=PRINCE,
            label="Joseph Ferdinand Maria of Salern",
            prop=P + "P570",
            date="1805-12-07T00:00:00Z",
        ),
    ]
    # The band's own item has no days: none (and MusicBrainz is asked).
    assert today.wikidata_days(rows, {FRANZ: {"franz ferdinand"}}) == {}
    # The one named as in the library counts, not the other.
    dated = [
        *rows,
        binding(
            mbid=FRANZ,
            item=BAND,
            label="Franz Ferdinand",
            prop=P + "P571",
            date="2002-02-01T00:00:00Z",
        ),
    ]
    assert today.wikidata_days(dated, {FRANZ: {"franz ferdinand"}}) == {
        FRANZ: {"formed": dt.date(2002, 2, 1)}
    }
    # Two items and neither named so: none, rather than a guess.
    assert today.wikidata_days(dated, {FRANZ: {"someone else"}}) == {}
    # One item: its days, whatever it's called.
    assert today.wikidata_days(rows[1:], {FRANZ: {"franz ferdinand"}}) == {
        FRANZ: {"born": dt.date(1718, 9, 24), "died": dt.date(1805, 12, 7)}
    }


async def test_number_ones_in_your_library(app: FastAPI, plex: FakePlex) -> None:
    """A number one that's in your library links to its album, and its artist to theirs."""
    owner, _ = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        user_id = (await owner.get("/api/auth/me")).json()["id"]
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None
        ones = [
            TodayWorldOut(
                kind="number_one", year=1997, text="Paranoid Android", artist="Radiohead"
            ),
            TodayWorldOut(kind="number_one", year=2007, text="Not Theirs", artist="Radiohead"),
            TodayWorldOut(kind="number_one", year=2016, text="One Dance", artist="Drake"),
        ]
        await today_route._in_library(db, user_id, conn, ones)
    assert [(n.album_key, n.artist_key) for n in ones] == [(200, 100), (None, 100), (None, None)]
