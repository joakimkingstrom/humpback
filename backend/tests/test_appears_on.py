"""Artist pages: "Appears on", the albums by others that credit the artist."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from plekstender.appears_on import credits
from tests.fakes import FakePlex, _artist, _track
from tests.test_sync import owner_with_library


@pytest.mark.parametrize(
    ("track_artist", "title", "expected"),
    [
        ("Radiohead", "Song", True),  # a compilation's track artist
        ("Portishead feat. Radiohead", "Song", True),
        ("Radiohead & Portishead", "Song", True),
        ("Portishead x Radiohead", "Song", True),
        (None, "Song (feat. Radiohead)", True),
        (None, "Song [ft. Portishead & Radiohead]", True),
        (None, "Song featuring Radiohead", True),
        ("Radioheads Tribute", "Song", False),  # a longer name, not theirs
        (None, "Radiohead", False),  # a song named after them isn't by them
        (None, "Song", False),
    ],
)
def test_credits(track_artist: str | None, title: str, expected: bool) -> None:
    assert credits("radiohead", None, track_artist, title) is expected


def test_credits_by_the_track_artist_key() -> None:
    assert credits("radiohead", "radiohead", None, "Song")


def test_a_band_in_the_library_keeps_its_name_whole() -> None:
    """A credit like "Simon & Garfunkel" names "Simon" and "Garfunkel" only when the band isn't
    a library artist."""
    known = frozenset({"simon and garfunkel"})
    assert credits("simon", None, "Simon & Garfunkel", "Song") is True
    assert credits("simon", None, "Simon & Garfunkel", "Song", known) is False
    assert credits("simon and garfunkel", None, "Simon & Garfunkel", "Song", known) is True
    # A guest of theirs is still split off; the band itself stays whole.
    assert credits("radiohead", None, "Simon & Garfunkel feat. Radiohead", "Song", known) is True
    assert credits("simon", None, "Simon & Garfunkel feat. Radiohead", "Song", known) is False
    assert credits("simon", None, None, "Song (feat. Simon & Garfunkel)", known) is False


async def test_appears_on(app: FastAPI, plex: FakePlex) -> None:
    def song(key: int, title: str, album: int, artist: int, number: int, credit: str | None):
        track = _track(key, title, album, artist, number, 100)
        if credit:
            track["originalTitle"] = credit
        plex.library.items[key] = track

    # On Portishead's Dummy: one song credits them as a guest, another names them in its title.
    song(3091, "Roads", 202, 101, 1, "Portishead feat. Radiohead")
    song(3092, "Sour Times (feat. Radiohead)", 202, 101, 3, None)
    # Not them: a longer name, or a band named with theirs that's in the library.
    song(3093, "Tribute", 203, 102, 2, "Radioheads Tribute")
    plex.library.items[105] = _artist(105, "Radiohead & Friends")
    song(3094, "Friends", 202, 101, 5, "Radiohead & Friends")
    owner, sid = await owner_with_library(app, plex)

    found = (await owner.get(f"/api/servers/{sid}/library/artists/100/appears-on")).json()
    assert [
        (a["title"], a["artist_title"], a["artist_rating_key"], [s["title"] for s in a["songs"]])
        for a in found["albums"]
    ] == [("Dummy", "Portishead", 101, ["Roads", "Sour Times (feat. Radiohead)"])]
    # Their own albums aren't "appears on", and nobody credits Portishead.
    other = (await owner.get(f"/api/servers/{sid}/library/artists/101/appears-on")).json()
    assert other == {"albums": []}
    missing = await owner.get(f"/api/servers/{sid}/library/artists/999/appears-on")
    assert missing.status_code == 404
