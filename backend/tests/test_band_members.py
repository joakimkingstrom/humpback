"""Artist pages: a band's members, from MusicBrainz, with Wikipedia summaries and photos."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from humpback.band_members import members_of
from tests.fakes import FakePlex
from tests.own import more_tags, owner_with_own_library
from tests.test_discover import picture

pytestmark = pytest.mark.db

BAND = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
THOM = "8bfac288-ccc5-448d-9573-c33ea2aa5c30"
JONNY = "f0a4b1a1-1c64-4e5c-8d6f-0e6d1b3e3a51"
EARLY = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"


def member(
    mbid: str, name: str, *attributes: str, begin: str, end: str | None = None
) -> dict[str, Any]:
    return {
        "type": "member of band",
        "direction": "backward",
        "artist": {"id": mbid, "name": name},
        "attributes": list(attributes),
        "begin": begin,
        "end": end,
        "ended": end is not None,
    }


RELATIONS = [
    member(THOM, "Thom Yorke", "original", "lead vocals", "guitar", begin="1985"),
    member(JONNY, "Jonny Greenwood", "guitar", begin="1985", end="1990"),
    member(JONNY, "Jonny Greenwood", "guitar", "keyboard", begin="1991"),  # back again
    member(EARLY, "An Early Member", "additional", "drums", begin="1985", end="1986"),
    {"type": "is person", "direction": "forward", "artist": {"id": THOM, "name": "x"}},
]


def test_members_merges_stints_and_puts_current_members_first() -> None:
    members = members_of({"type": "Group", "relations": RELATIONS})
    assert [
        (m["name"], m["current"], m["founder"], m["begin"], m["end"], m["instruments"])
        for m in members
    ] == [
        ("Jonny Greenwood", True, False, "1985", None, ["guitar", "keyboard"]),
        ("Thom Yorke", True, True, "1985", None, ["lead vocals", "guitar"]),
        ("An Early Member", False, False, "1985", "1986", ["drums"]),
    ]


async def test_band_members(app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
    from humpback import musicbrainz
    from humpback.worker import look_up_band_members

    monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
    musicbrainz.clear_cache()
    queued: list[str] = []

    async def enqueue(mbid: str) -> None:
        queued.append(mbid)

    monkeypatch.setattr("humpback.api.routes.library.artists.enqueue_band_members", enqueue)

    def mb(request: httpx.Request) -> httpx.Response:
        mbid = request.url.path.rsplit("/", 1)[-1]
        if mbid == BAND:
            return httpx.Response(200, json={"id": BAND, "type": "Group", "relations": RELATIONS})
        wikidata = {THOM: "Q123", JONNY: "Q456"}.get(mbid)
        rels = [
            {"type": "wikidata", "url": {"resource": f"https://www.wikidata.org/wiki/{wikidata}"}}
        ]
        return httpx.Response(200, json={"id": mbid, "relations": rels if wikidata else []})

    def wikidata(request: httpx.Request) -> httpx.Response:
        qid = request.url.params["ids"]
        title = {"Q123": "Thom Yorke", "Q456": "Jonny Greenwood"}[qid]
        return httpx.Response(
            200, json={"entities": {qid: {"sitelinks": {"enwiki": {"title": title}}}}}
        )

    commons = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Thom_Yorke_2019.jpg/320px-Thom_Yorke_2019.jpg"

    def summary(request: httpx.Request) -> httpx.Response:
        page = request.url.path.rsplit("/", 1)[-1]
        body: dict[str, Any] = {
            "type": "standard",
            "extract": f"{page.replace('_', ' ')} is an English musician.",
            "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/{page}"}},
        }
        if page == "Thom_Yorke":
            body["thumbnail"] = {"source": commons}
            body["originalimage"] = {
                "source": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Thom_Yorke_2019.jpg"
            }
        else:  # a non-free image (on Wikipedia, not Commons): not taken
            body["thumbnail"] = {
                "source": "https://upload.wikimedia.org/wikipedia/en/1/12/Jonny.jpg"
            }
        return httpx.Response(200, json=body)

    plex.router.get(url__startswith="https://musicbrainz.org/ws/2/artist/").mock(side_effect=mb)
    plex.router.get("https://www.wikidata.org/w/api.php").mock(side_effect=wikidata)
    plex.router.get(url__startswith="https://en.wikipedia.org/api/rest_v1/page/summary/").mock(
        side_effect=summary
    )
    plex.router.get(commons).mock(
        return_value=httpx.Response(200, content=picture("JPEG", (320, 400)))
    )

    # Thom Yorke is in the library too (his own albums).
    solo = more_tags(
        200, "Hearing Damage", 1, album="The Eraser", albumartist="Thom Yorke", artist="Thom Yorke"
    )
    del solo["musicbrainz_albumartistid"]
    owner, sid = await owner_with_own_library(app, {3100: solo}, {"Thom Yorke": 106})
    url = f"/api/libraries/{sid}/library/artists/100/members"
    # Not looked up yet: the worker is asked to.
    assert (await owner.get(url)).json() == {"status": "looking", "members": []}
    assert queued == [BAND]

    await look_up_band_members.func(mbid=BAND)
    found = (await owner.get(url)).json()
    assert found["status"] == "done"
    thom = next(m for m in found["members"] if m["name"] == "Thom Yorke")
    assert thom["bio"] == "Thom Yorke is an English musician."
    assert thom["page_url"] == "https://en.wikipedia.org/wiki/Thom_Yorke"
    assert thom["photo"] == f"/api/band-member-photos/{THOM}"
    assert thom["photo_page"] == "https://commons.wikimedia.org/wiki/File:Thom_Yorke_2019.jpg"
    assert thom["rating_key"] == 106  # his own page in the library
    jonny = next(m for m in found["members"] if m["name"] == "Jonny Greenwood")
    assert (jonny["photo"], jonny["rating_key"]) == (None, None)
    early = next(m for m in found["members"] if m["name"] == "An Early Member")
    assert (early["current"], early["bio"]) == (False, None)
    photo = await owner.get(thom["photo"])
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"
    assert (await owner.get("/api/band-member-photos/not-an-mbid")).status_code == 404

    # A solo artist, or one without a MusicBrainz ID: nothing to show.
    assert (await owner.get(f"/api/libraries/{sid}/library/artists/101/members")).json() == {
        "status": "none",
        "members": [],
    }
