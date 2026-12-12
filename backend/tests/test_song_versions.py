"""Song versions: every release of a song by the same artist (remasters, live, demos)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from humpback.sync.parse import core_title
from tests.fakes import FakePlex
from tests.own import change, more_tags, owner_with_own_library


def test_core_title() -> None:
    same = [
        "Lucky",
        "Lucky (Live)",
        "Lucky - Live at Wembley 2007",
        "Lucky [Demo] (2011 Remaster)",
        "LUCKY \u2013 acoustic",  # an en dash
    ]
    assert {core_title(t) for t in same} == {"lucky"}
    assert core_title("Exit Music (For a Film)") == "exit music"
    assert core_title("(Nice Dream)") == "(nice dream)"  # nothing but brackets: kept


@pytest.mark.db
async def test_song_versions(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    found = (await owner.get(f"/api/libraries/{sid}/library/tracks/302/versions")).json()
    assert (found["title"], found["artist"]) == ("Karma Police (Remastered)", "Radiohead")
    assert [
        (v["rating_key"], v["album_title"], v["year"], v["release_type"], v["current"])
        for v in found["versions"]
    ] == [
        (301, "OK Computer", 1997, "Album", False),
        (302, "OK Computer OKNOTOK", 2017, "Compilation", True),
    ]
    only = (await owner.get(f"/api/libraries/{sid}/library/tracks/300/versions")).json()
    assert [v["rating_key"] for v in only["versions"]] == [300]
    missing = await owner.get(f"/api/libraries/{sid}/library/tracks/999/versions")
    assert missing.status_code == 404


@pytest.mark.db
async def test_live_album_sources(app: FastAPI, plex: FakePlex) -> None:
    """A live album's songs, by the studio release each first came out on."""

    def on(album: str, year: str, title: str, number: int) -> dict[str, Any]:
        return more_tags(200, title, number, album=album, date=year)

    more = {
        3061: on("I Might Be Wrong", "2001", "Paranoid Android (Live)", 1),
        3062: on("I Might Be Wrong", "2001", "Karma Police - Live in Oslo", 2),
        3063: on("I Might Be Wrong", "2001", "Lucky (Live)", 3),
        3064: on("I Might Be Wrong", "2001", "Like Spinning Plates (Live)", 4),
        3071: on("Lucky", "1995", "Lucky", 1),
    }
    owner, sid = await owner_with_own_library(app, more, {"I Might Be Wrong": 206, "Lucky": 207})
    await change("albums", 206, release_type="Live")
    await change("albums", 207, release_type="Single")

    live = (await owner.get(f"/api/libraries/{sid}/library/albums/206")).json()
    assert live["release_type"] == "Live"
    # Lucky is on OKNOTOK too, but that's a compilation: the single is its studio release.
    assert [
        (s["rating_key"], s["title"], s["release_type"], s["songs"]) for s in live["song_sources"]
    ] == [
        (207, "Lucky", "Single", 1),
        (200, "OK Computer", "Album", 2),
    ]
    # Each with its songs, as the live album has them, in its order.
    assert [[t["title"] for t in s["tracks"]] for s in live["song_sources"]] == [
        ["Lucky (Live)"],
        ["Paranoid Android (Live)", "Karma Police - Live in Oslo"],
    ]
    assert live["sources_unmatched"] == 1  # Like Spinning Plates: no studio version here
    studio = (await owner.get(f"/api/libraries/{sid}/library/albums/200")).json()
    assert (studio["song_sources"], studio["sources_unmatched"]) == (None, 0)


@pytest.mark.db
async def test_compilation_sources(app: FastAPI, plex: FakePlex) -> None:
    """A compilation's songs, by the release each first came out on: the artist's own for
    their best-of, each song's own artist's for a various artists one."""

    def on(title: str, number: int, artist: str) -> dict[str, Any]:
        tags = more_tags(
            202, title, number, album="Trip-Hop Classics", date="2005",
            albumartist="Various Artists", artist=artist,
        )  # fmt: skip
        return tags

    more = {
        3081: on("Glory Box", 1, "Portishead"),
        3082: on("Paranoid Android (Radio Edit)", 2, "Radiohead"),
        3083: on("Teardrop", 3, "Massive Attack"),
        3084: on("Karma Police", 4, "Some Tribute Band"),  # someone else's song of that name
    }
    # (Nothing says it's a compilation: its artist does.)
    owner, sid = await owner_with_own_library(app, more, {"Trip-Hop Classics": 208})

    best_of = (await owner.get(f"/api/libraries/{sid}/library/albums/201")).json()
    assert best_of["release_type"] == "Compilation"
    assert [(s["rating_key"], s["artist"], s["songs"]) for s in best_of["song_sources"]] == [
        (200, "Radiohead", 1)  # Karma Police; not the remaster itself
    ]
    assert best_of["sources_unmatched"] == 1  # Lucky: only on the compilation

    various = (await owner.get(f"/api/libraries/{sid}/library/albums/208")).json()
    assert [
        (s["rating_key"], s["title"], s["artist"], s["release_type"], s["songs"])
        for s in various["song_sources"]
    ] == [
        (202, "Dummy", "Portishead", "EP", 1),
        (200, "OK Computer", "Radiohead", "Album", 1),
    ]
    assert various["sources_unmatched"] == 2  # Teardrop, and the other Karma Police
