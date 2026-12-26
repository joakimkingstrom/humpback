"""My library: a person's own part of the server's library (humpback.my_library)."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from humpback import my_library
from humpback.db import get_sessionmaker
from humpback.db.models import SonicNeighbour, SoniversePoint
from humpback.my_library import ByHand, Chosen, ChosenArtist, Rule, Sounds
from tests import pickers
from tests.fakes import CSRF, FakePlex
from tests.own import change, owner_with_own_library, signed_in


def _both(*pairs: tuple[int, int]) -> dict[int, list[int]]:
    """Who sounds like whom, each way."""
    near: dict[int, list[int]] = {}
    for a, b in pairs:
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)
    return near


# A line of artists, each sounding like the next: 1 - 2 - 3 - 4 - 5; 6 and 7 stand alone.
LINE = Sounds(
    {
        1: ("metal",),
        2: ("metal",),
        3: ("rock",),
        4: ("rock", "pop"),
        5: ("pop",),
        6: ("metal",),
        7: (),
    },
    _both((1, 2), (2, 3), (3, 4), (4, 5)),
)


def _in(rule: Rule, sounds: Sounds = LINE) -> list[int]:
    return sorted(my_library.within(rule, my_library.work_out(rule, sounds)))


def test_genres_from_the_soniverses() -> None:
    of = my_library.genres_of
    assert of("rock", "Doom Metal") == ("metal",) and of("rock", "Grindcore") == ("metal",)
    assert of("rock", "Indie Rock") == ("rock",) and of("rock", None) == ("rock",)
    assert of("rock", "Pop Rock") == ("rock", "pop")
    assert of("rock", "Blues Rock") == ("rock", "blues")
    assert of("funk", "Chicago Blues") == ("blues",)
    assert of("funk", "Rhythm & Blues") == ("funk",)
    assert of("other", "Dub") == ("reggae",) and of("other", "Score") == ("soundtracks",)
    assert of("other", None) == ("other",) and of("jazz", "Bop") == ("jazz",)


def test_only_what_was_chosen_and_degrees() -> None:
    assert _in(Rule()) == []
    # A genre is all of its artists, whichever of their genres it is.
    assert _in(Rule(chosen=Chosen(genres=["metal"]))) == [1, 2, 6]
    assert _in(Rule(chosen=Chosen(genres=["pop"]))) == [4, 5]
    # An artist chosen in it: only what's around them, a step a degree.
    one = Chosen(genres=["metal"], artists=[ChosenArtist(key=1, genre="metal")])
    assert [_in(Rule(degrees=d, chosen=one)) for d in (0, 1, 2, 6)] == [
        [1],
        [1, 2],
        [1, 2, 3],
        [1, 2, 3, 4, 5],
    ]
    # Another genre stays whole, and an artist chosen in none narrows none.
    two = Chosen(genres=["metal", "pop"], artists=one.artists)
    assert _in(Rule(chosen=two)) == [1, 4, 5]
    loose = Chosen(genres=["metal"], artists=[ChosenArtist(key=5)])
    assert _in(Rule(chosen=loose)) == [1, 2, 5, 6]
    # An artist who's gone from the server doesn't leave their genre empty.
    gone = Chosen(genres=["metal"], artists=[ChosenArtist(key=99, genre="metal")])
    assert _in(Rule(chosen=gone)) == [1, 2, 6]


def test_added_and_left_out_by_hand() -> None:
    from_1 = [ChosenArtist(key=1)]
    # Left out, and not a way to others.
    assert _in(Rule(degrees=6, chosen=Chosen(artists=from_1, left_out=[3]))) == [1, 2]
    # Added: always in, whatever else, and it brings nobody along.
    added = Chosen(artists=from_1, left_out=[3], added=[3, 7])
    assert _in(Rule(degrees=1, chosen=added)) == [1, 2, 3, 7]
    # With those who sound a lot like them...
    rule = Rule(way="everything", everything=ByHand(left_out_alike=[2]))
    places = my_library.work_out(rule, LINE)
    assert _in(rule) == [4, 5, 6, 7]
    assert (places[2].why, places[3].why, places[3].like) == ("left_out", "alike", 2)
    # ...but not one who's nearer somebody chosen, and never somebody chosen or added.
    near = Sounds(LINE.genres, {**LINE.near, 3: [4, 2]})
    chosen = Chosen(artists=[ChosenArtist(key=4)], left_out_alike=[2])
    assert _in(Rule(degrees=1, chosen=chosen), near) == [3, 4, 5]
    back = Rule(way="everything", everything=ByHand(left_out_alike=[2], added=[1]))
    assert _in(back) == [1, 4, 5, 6, 7]
    # Only one of them in the other's nearest isn't "a lot like".
    oneway = Sounds(LINE.genres, {2: [1]})
    assert _in(rule, oneway) == [1, 3, 4, 5, 6, 7]


def test_each_way_keeps_its_own_choices() -> None:
    rule = Rule(way="everything", chosen=Chosen(genres=["pop"], artists=[ChosenArtist(key=4)]))
    rule = my_library.choose(rule, 4, "left_out")
    assert rule.everything.left_out == [4] and rule.chosen.artists[0].key == 4
    rule = my_library.choose(rule, 4, "left_out_alike")
    assert (rule.everything.left_out, rule.everything.left_out_alike) == ([], [4])
    assert my_library.choose(rule, 4, "none").everything == ByHand()
    chosen = my_library.choose(rule.model_copy(update={"way": "chosen"}), 4, "left_out")
    assert chosen.chosen.artists == [] and chosen.chosen.left_out == [4]
    assert chosen.everything.left_out_alike == [4]


def test_radios_go_further() -> None:
    rule = Rule(degrees=1, chosen=Chosen(artists=[ChosenArtist(key=1)], left_out=[4]))
    places = my_library.work_out(rule, LINE)
    assert my_library.reach(rule, LINE, places, 0) == {1: 0, 2: 0}
    assert my_library.reach(rule, LINE, places, 3) == {1: 0, 2: 0, 3: 1}


def test_what_to_listen_to() -> None:
    assert my_library.liveliest("0123998210", 100_000) == 40_000
    assert my_library.liveliest("555555", 60_000) == 0
    assert my_library.liveliest(None, 90_000) == 30_000 and my_library.liveliest("9", None) == 0
    # One of each kind before a second of any.
    styles: dict[int, str | None] = dict.fromkeys(LINE.genres)
    first = my_library.varied(LINE.genres, LINE, styles, random.Random(1))[:4]  # noqa: S311
    assert {LINE.genres[k][:1] for k in first} == {("metal",), ("rock",), ("pop",), ()}


# --- on a server -------------------------------------------------------------------------------


async def _analysed(sid: int) -> None:
    """Radiohead (rock) and Portishead (electronic) sound like each other, and Portishead and
    Secret Band (metal)."""
    kinds = {100: ("rock", "Alternative Rock"), 101: ("electronic", "Trip Hop")}
    kinds[102] = ("rock", "Doom Metal")
    async with get_sessionmaker()() as db:
        for key, (genre, style) in kinds.items():
            place = dict.fromkeys(("x", "y", "z", "u", "v", "crowd3", "crowd2"), 0.0)
            db.add(
                SoniversePoint(
                    library_id=sid, artist_item_key=key, genre=genre, style=style, **place
                )
            )
        for a, b, rank in ((100, 101, 0), (101, 100, 0), (101, 102, 1), (102, 101, 0)):
            db.add(
                SonicNeighbour(library_id=sid, artist_item_key=a, neighbour_item_key=b, rank=rank)
            )
        await db.commit()


class Mine:
    """Someone's requests about their own part of library `sid`."""

    def __init__(self, who: httpx.AsyncClient, sid: int) -> None:
        self.who, self.base = who, f"/api/libraries/{sid}"

    async def get(self, path: str, **params: Any) -> Any:
        got = await self.who.get(f"{self.base}{path}", params=params)
        assert got.status_code == 200, got.text
        return got.json()

    async def send(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:
        got = await self.who.request(method, f"{self.base}{path}", json=body, headers=CSRF)
        assert got.status_code == status, got.text
        return got.json()

    async def artists(self) -> list[int]:
        return sorted(a["item_key"] for a in (await self.get("/library/artists"))["items"])

    async def albums(self) -> list[int]:
        return sorted(a["item_key"] for a in (await self.get("/library/albums"))["items"])

    async def on(self) -> tuple[bool, bool]:
        [one] = (await self.who.get("/api/libraries")).json()
        return one["my_library_made"], one["my_library_on"]


def _chosen(*artists: int, degrees: int = 0, **more: Any) -> dict[str, Any]:
    return {
        "way": "chosen",
        "degrees": degrees,
        "chosen": {"artists": [{"key": a} for a in artists], **more},
    }


@pytest.mark.db
async def test_lists_keep_to_it_while_its_on(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    await _analysed(sid)
    mine = Mine(owner, sid)
    start = await mine.get("/my-library")
    assert (start["made"], start["on"], start["rule"]["degrees"]) == (False, False, 0)
    await mine.send("PUT", "/my-library/on", {"on": True}, status=404)
    await mine.send("PUT", "/my-library/artists/100", {"choice": "added"}, status=404)

    saved = await mine.send("PUT", "/my-library", {"rule": _chosen(100)})
    assert (saved["made"], saved["on"], saved["artists"], saved["tracks"]) == (True, True, 1, 4)
    assert await mine.on() == (True, True)
    assert await mine.artists() == [100] and await mine.albums() == [200, 201]
    assert {t["artist_item_key"] for t in (await mine.get("/library/tracks"))["items"]} == {100}
    tags = {t["name"] for t in await mine.get("/library/tags", kind="genre")}
    assert "Rock" in tags and "Trip Hop" not in tags
    assert {a["item_key"] for a in await mine.get("/library/recent", kind="artist")} == {100}
    assert [a["key"] for a in (await mine.get("/soniverse"))["artists"]] == [100]
    whole = await mine.get("/soniverse", whole=True)
    assert [a["key"] for a in whole["artists"]] == [100, 101, 102]
    links = await mine.get("/library/artist-links")
    assert [(a["item_key"], a["links"]) for a in links] == [(100, 0)]
    # Stats, the games, and Rate too.
    stats = await mine.get("/library/stats")
    assert stats["artists"] == 1
    names = await mine.get("/game/names")
    assert [a["item_key"] for a in names["artists"]] == [100]
    body = {"kind": "track", "pool": "all", "order": "popular", "limit": 20, "exclude": []}
    cards = await mine.send("POST", "/rate/queue", body)
    assert cards and {c["artist_key"] for c in cards} == {100}

    # What's asked for by its key is there all the same, and says where it is.
    page = await mine.get("/library/artists/101")
    assert page["title"] == "Portishead" and page["in_my_library"] is False
    assert (await mine.get("/library/artists/100"))["in_my_library"] is True
    assert (await mine.get("/library/albums/202"))["title"] == "Dummy"

    # A split release is there by any of its artists.
    await change("albums", 203, other_artist_keys=[100])
    assert await mine.albums() == [200, 201, 203]

    # A degree further: Portishead. Then this server's, and back.
    await mine.send("PUT", "/my-library", {"rule": _chosen(100, degrees=1)})
    assert await mine.artists() == [100, 101]
    off = await mine.send("PUT", "/my-library/on", {"on": False})
    assert (off["made"], off["on"], off["artists"]) == (True, False, 2)
    assert await mine.artists() == [100, 101, 102]
    assert (await mine.get("/library/artists/100"))["in_my_library"] is None
    # (Changing it while it's off leaves it off.)
    await mine.send("PUT", "/my-library", {"rule": _chosen(100)})
    assert await mine.on() == (True, False)
    await mine.send("PUT", "/my-library/on", {"on": True})
    assert await mine.artists() == [100]
    # An older app's "Only mine" is this server's.
    shown = await mine.send("PUT", "/shared", {"shown": False})
    assert shown["my_library_on"] is False and await mine.artists() == [100, 101, 102]

    # Nobody else's changes with it; starting over forgets it.
    friend = await signed_in(app, "friend", admin=owner)
    await mine.send("PUT", "/my-library/on", {"on": True})
    assert await Mine(friend, sid).artists() == [100, 101, 102]
    gone = await mine.send("DELETE", "/my-library")
    assert (gone["made"], gone["on"], gone["artists"]) == (False, False, 0)
    assert await mine.on() == (False, False) and await mine.artists() == [100, 101, 102]


@pytest.mark.db
async def test_search_and_choosing_by_hand(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    await _analysed(sid)
    mine = Mine(owner, sid)

    async def found(q: str, **more: Any) -> dict[str, list[tuple[int, bool | None]]]:
        got = await mine.get("/library/search", q=q, **more)
        return {
            kind: [(h["artist_item_key"], h["in_my_library"]) for h in hits]
            for kind, hits in got.items()
        }

    assert (await found("head"))["artists"] == [(100, None), (101, None)]
    await mine.send("PUT", "/my-library", {"rule": _chosen(100)})
    assert (await found("head"))["artists"] == [(100, True)]
    assert (await found("glory"))["songs"] == []
    assert (await found("head", whole=True))["artists"] == [(100, True), (101, False)]
    assert (await found("glory", whole=True))["songs"] == [(101, False)]
    assert (await found("dummy", whole=True))["albums"] == [(101, False)]

    # Added from there; left out again; and as the rule says.
    added = await mine.send("PUT", "/my-library/artists/101", {"choice": "added"})
    assert added["rule"]["chosen"]["added"] == [101] and await mine.artists() == [100, 101]
    await mine.send("PUT", "/my-library/artists/101", {"choice": "left_out"})
    assert await mine.artists() == [100]
    await mine.send("PUT", "/my-library/artists/999", {"choice": "added"}, status=404)

    # Everything, except Radiohead and those who sound a lot like them.
    rule = {"way": "everything", "everything": {"left_out_alike": [100]}}
    await mine.send("PUT", "/my-library", {"rule": rule})
    assert await mine.artists() == [102]


@pytest.mark.db
async def test_the_wizards_answers(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    await _analysed(sid)
    await change("tracks", 304, duration_ms=200_000)
    mine = Mine(owner, sid)
    artists = {a["key"]: a for a in await mine.get("/my-library/artists")}
    assert artists[102]["genres"] == ["metal"] and artists[100]["tracks"] == 4
    # Who'd go with each one left out with those who sound a lot like them.
    assert {key: a["alike"] for key, a in artists.items()} == {100: 1, 101: 2, 102: 1}

    # Before it's saved: nothing's kept.
    seen = await mine.send("POST", "/my-library/preview", _chosen(100, left_out=[102]))
    places = {a["key"]: (a["degree"], a["why"]) for a in seen["artists"]}
    assert places == {100: (0, "chosen"), 101: (1, "near"), 102: (None, "left_out")}
    assert [d["artists"] for d in seen["degrees"]] == [1, 2, 2, 2, 2, 2, 2]
    assert (await mine.get("/my-library"))["made"] is False

    ask = {"rule": _chosen(101), "count": 4}
    [one] = await mine.send("POST", "/my-library/examples", ask)
    assert (one["item_key"], one["artist"], one["album"]) == (304, "Portishead", "Dummy")
    assert one["start_ms"] == 200_000 // 3
    assert await mine.send("POST", "/my-library/examples", {**ask, "avoid": [304]}) == []


@pytest.mark.db
async def test_radios_and_djs_keep_to_it(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    from humpback import sonic_file
    from humpback.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", ON_THE_WAY)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    await _analysed(sid)
    mine = Mine(owner, sid)
    await mine.send("PUT", "/my-library", {"rule": _chosen(102)})

    async def plays(**source: Any) -> set[str]:
        spec = {"source": source, "dj": "none"}
        return {s["artist"] for s in await pickers.station(owner, sid, spec, count=6)}

    assert await plays(kind="library") == {"Secret Band"}
    # A station from somebody outside it plays them, and goes on inside it.
    assert await plays(kind="artist", ref=101) == {"Portishead", "Secret Band"}
    assert await plays(kind="song", ref=304) == {"Portishead", "Secret Band"}
    # A DJ: on the way from Paranoid Android to Lucky is Glory Box, by Portishead.
    assert (await pickers.dj(owner, sid, "stretch", 300, next=303)).songs == []
    # But the Encore's by the artist who's playing anyway.
    assert len((await pickers.dj(owner, sid, "twofer", 300)).songs) == 1

    # Radios a degree further: Portishead too, though not in the lists.
    further = await mine.send("PUT", "/my-library/radios", {"radio_degrees": 1})
    assert further["radio_degrees"] == 1 and further["artists"] == 1
    assert await plays(kind="library") == {"Portishead", "Secret Band"}
    assert await mine.artists() == [102]
    [on_the_way] = (await pickers.dj(owner, sid, "stretch", 300, next=303)).songs
    assert on_the_way.item_key == 304


@pytest.mark.db
async def test_new_music_that_fits_joins(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    mine = Mine(owner, sid)
    await mine.send("PUT", "/my-library", {"rule": _chosen(genres=["metal"])})
    assert await mine.artists() == []  # (nothing's analysed yet)
    await _analysed(sid)
    async with get_sessionmaker()() as db:
        assert await my_library.refresh_all(db, sid) == 1
        await db.commit()
    assert await mine.artists() == [102]
