# ruff: noqa: RUF001 (Wikipedia writes its periods with en dashes)
"""Artist pages: the years an artist has been active, from Wikipedia, Wikidata or MusicBrainz."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from humpback.active_years import from_musicbrainz, from_wikidata, from_wikitext, join, parse
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

BAND = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
SOLO = "8bfac288-ccc5-448d-9573-c33ea2aa5c30"


@pytest.mark.parametrize(
    ("value", "periods"),
    [
        ("1968–1980", [(1968, 1980)]),
        ("1968–1975, 1981–present", [(1968, 1975), (1981, None)]),
        ("1981-", [(1981, None)]),
        ("1968–75", [(1968, 1975)]),
        ("1995–03", [(1995, 2003)]),
        ("2007", [(2007, 2007)]),
        ("1964 to 1971", [(1964, 1971)]),
        (
            "{{flatlist|\n* 1968–1980\n* 2007\n* 2023–present\n}}",
            [(1968, 1980), (2007, 2007), (2023, None)],
        ),
        ("{{hlist\n|1964–1971\n|1974{{ndash}}present\n}}", [(1964, 1971), (1974, None)]),
        ("1970{{snd}}1980<ref>{{cite web|year=1999}}</ref>", [(1970, 1980)]),
        ("1990–present<br />(as Foo: 1985–1990)", [(1990, None)]),
        ("1966&ndash;1970; 1975&ndash;1979", [(1966, 1970), (1975, 1979)]),
        ("{{start date|1970}}–present", [(1970, None)]),
        (
            "{{hlist|1965–1994|2005|{{nowrap|2018–present}}}}",
            [(1965, 1994), (2005, 2005), (2018, None)],
        ),
        # Overlapping or following on: one period.
        ("1968–1975, 1975–1980", [(1968, 1980)]),
        ("1968–present, 1990–1995", [(1968, None)]),
        # What can't be read: nothing.
        ("1970s–present", []),
        ("", []),
        ("3020–present", []),
    ],
)
def test_parse(value: str, periods: list[tuple[int, int | None]]) -> None:
    assert parse(value, this_year=2026) == periods


def test_join_orders() -> None:
    assert join([(1990, None), (1968, 1975)]) == [(1968, 1975), (1990, None)]


INFOBOX = """{{Short description|English band}}
{{Infobox musical artist
| name = Saxon
| origin = [[Barnsley]], [[South Yorkshire]], England
| genre = {{flatlist|
* [[Heavy metal music|Heavy metal]]
* [[hard rock]]
}}
| years_active = {{hlist
|1975–1995
|1996–present
}}
| label = [[Carrere Records|Carrere]]
| website = {{URL|saxon747.com}}
}}
'''Saxon''' are an English heavy metal band."""


def test_from_wikitext_reads_the_infobox() -> None:
    assert from_wikitext(INFOBOX, this_year=2026) == [(1975, None)]
    two = INFOBOX.replace("|1996–present", "|2001–present")
    assert from_wikitext(two, this_year=2026) == [(1975, 1995), (2001, None)]
    # The last field, up to the infobox's end.
    last = "{{Infobox musical artist\n| name = X\n| years active = 1968–1975}}\nText 1999."
    assert from_wikitext(last, this_year=2026) == [(1968, 1975)]
    assert from_wikitext("{{Infobox person\n| born = 1950\n}}", this_year=2026) == []


def claim(time: str) -> dict[str, Any]:
    return {"mainsnak": {"datavalue": {"value": {"time": time}}}}


def test_from_wikidata() -> None:
    entity = {"claims": {"P2031": [claim("+1971-00-00T00:00:00Z")]}}
    assert from_wikidata(entity) == [(1971, None)]
    entity["claims"]["P2032"] = [claim("+1999-01-01T00:00:00Z")]
    assert from_wikidata(entity) == [(1971, 1999)]
    assert from_wikidata({"claims": {"P2032": [claim("+1999-00-00T00:00:00Z")]}}) == []
    assert from_wikidata({}) == []


def test_from_musicbrainz_takes_only_a_band() -> None:
    band = {"type": "Group", "life-span": {"begin": "1975-04", "end": None, "ended": False}}
    assert from_musicbrainz(band) == [(1975, None)]
    band["life-span"] = {"begin": "1975", "end": "1995-12-31", "ended": True}
    assert from_musicbrainz(band) == [(1975, 1995)]
    band["life-span"] = {"begin": "1975", "ended": True}  # split up, but not known when
    assert from_musicbrainz(band) == []
    person = {"type": "Person", "life-span": {"begin": "1951-05-01"}}  # born
    assert from_musicbrainz(person) == []


@pytest.mark.db
async def test_years_active_on_the_artist_page(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback import musicbrainz
    from humpback.worker import look_up_active_years

    monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
    musicbrainz.clear_cache()
    queued: list[str] = []

    async def enqueue(mbid: str) -> None:
        queued.append(mbid)

    monkeypatch.setattr("humpback.api.routes.library.artists.enqueue_active_years", enqueue)

    def mb(request: httpx.Request) -> httpx.Response:
        mbid = request.url.path.rsplit("/", 1)[-1]
        rels = [{"type": "wikidata", "url": {"resource": "https://www.wikidata.org/wiki/Q1"}}]
        return httpx.Response(
            200,
            json={
                "id": mbid,
                "type": "Group",
                "life-span": {"begin": "1975"},
                "relations": rels if mbid == BAND else [],
            },
        )

    wikidata = {"entities": {"Q1": {"sitelinks": {"enwiki": {"title": "Saxon (band)"}}}}}
    parsed = {"parse": {"title": "Saxon (band)", "wikitext": INFOBOX}}
    plex.router.get(url__startswith="https://musicbrainz.org/ws/2/artist/").mock(side_effect=mb)
    plex.router.get("https://www.wikidata.org/w/api.php").mock(
        return_value=httpx.Response(200, json=wikidata)
    )
    plex.router.get("https://en.wikipedia.org/w/api.php").mock(
        return_value=httpx.Response(200, json=parsed)
    )

    owner, sid = await owner_with_own_library(app, {}, {})
    url = f"/api/libraries/{sid}/library/artists/100"
    # Not looked up yet: the worker is asked to.
    first = (await owner.get(url)).json()
    assert (first["years_active"], first["years_looking"]) == (None, True)
    assert queued == [BAND]

    await look_up_active_years.func(mbid=BAND)
    found = (await owner.get(url)).json()
    assert found["years_looking"] is False
    assert found["years_active"] == {
        "periods": [{"start": 1975, "end": None}],
        "source": "Wikipedia",
        "url": "https://en.wikipedia.org/wiki/Saxon_(band)",
    }
    assert queued == [BAND]  # (not asked again: it's kept)

    # No Wikipedia or Wikidata: a band's MusicBrainz life span.
    await look_up_active_years.func(mbid=SOLO)
    from humpback.db import get_sessionmaker
    from humpback.db.models import ArtistYears

    async with get_sessionmaker()() as db:
        row = await db.get(ArtistYears, SOLO)
        assert row is not None
        assert (row.periods, row.source) == ([[1975, None]], "musicbrainz")
