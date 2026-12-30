"""Artist pages: "Appears on", the albums by others that credit the artist."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from humpback.appears_on import credits, leads, possible, split
from humpback.sync.parse import normalise_artist
from tests.fakes import FakePlex
from tests.own import more_tags, owner_with_own_library
from tests.test_player import HEAD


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


ARTISTS = {
    normalise_artist(name): key
    for key, name in enumerate(
        ["Eminem", "Dr. Dre", "Snoop Dogg", "Earth, Wind & Fire", "Fire", "Little Feat", "AC/DC"], 1
    )
}


@pytest.mark.parametrize(
    ("credit", "expected"),
    [
        # (Without the full stop "Dr. Dre" has, and with one of its own.)
        (
            "Eminem and Dr Dre. feat. Snoop Dogg",
            [("Eminem", 1), (" and ", None), ("Dr Dre.", 2), (" feat. ", None), ("Snoop Dogg", 3)],
        ),
        # The longest name that's an artist, not one inside it.
        (
            "Earth, Wind & Fire (feat. Eminem)",
            [("Earth, Wind & Fire", 4), (" (feat. ", None), ("Eminem", 1), (")", None)],
        ),
        ("Little Feat", [("Little Feat", 6)]),
        ("AC/DC", [("AC/DC", 7)]),
        ("Somebody & Eminem", [("Somebody & ", None), ("Eminem", 1)]),
        ("Eminem, Somebody", [("Eminem", 1), (", Somebody", None)]),
        ("Nobody Known", [("Nobody Known", None)]),
        ("", []),
    ],
)
def test_a_credit_in_pieces(credit: str, expected: list[tuple[str, int | None]]) -> None:
    loose = {name.replace(".", ""): key for name, key in ARTISTS.items()}
    parts = split(credit, loose | ARTISTS)
    assert parts == expected
    assert "".join(text for text, _ in parts) == credit


def test_every_name_a_credit_could_have() -> None:
    assert possible("A, B & C feat. D") >= {"a", "b", "c", "d", normalise_artist("A, B & C")}
    assert possible("") == set()


def test_who_leads_a_song() -> None:
    known = frozenset({normalise_artist("Simon & Garfunkel")})
    assert leads("radiohead", "radiohead", "Radiohead", known)
    assert leads("radiohead", "x", "Radiohead feat. Portishead")
    assert leads("radiohead", "x", "Radiohead & Portishead")
    assert not leads("radiohead", "x", "Portishead feat. Radiohead")
    assert not leads("radiohead", "x", "Portishead & Radiohead")
    assert not leads("radiohead", "portishead", None)
    assert not leads("simon", "x", "Simon & Garfunkel feat. Portishead", known)


async def test_appears_on(app: FastAPI, plex: FakePlex) -> None:
    more = {
        # On Portishead's Dummy: one track credits them as a guest, another names them in
        # its title.
        3091: more_tags(202, "Roads", 1, artist="Portishead feat. Radiohead"),
        3092: more_tags(202, "Sour Times (feat. Radiohead)", 3),
        # Not them: a longer name, or a band named with theirs that's in the library.
        3093: more_tags(203, "Tribute", 2, artist="Radioheads Tribute"),
        3094: more_tags(202, "Friends", 5, artist="Radiohead & Friends"),
        3095: more_tags(
            202, "Theirs", 1, album="Together", albumartist="Radiohead & Friends",
            artist="Radiohead & Friends",
        ),
    }  # fmt: skip
    owner, sid = await owner_with_own_library(app, more)

    found = (await owner.get(f"/api/libraries/{sid}/library/artists/100/appears-on")).json()
    assert [
        (a["title"], a["artist_title"], a["artist_item_key"], [s["title"] for s in a["songs"]])
        for a in found["albums"]
    ] == [("Dummy", "Portishead", 101, ["Roads", "Sour Times (feat. Radiohead)"])]
    assert all(s["guest"] for s in found["albums"][0]["songs"])
    # The same songs as a list, each with who it's by.
    featured = {t["title"]: t for t in found["featured"]}
    assert set(featured) == {"Roads", "Sour Times (feat. Radiohead)"}
    assert featured["Roads"]["artist_parts"] == [
        {"text": "Portishead", "item_key": 101},
        {"text": " feat. ", "item_key": None},
        {"text": "Radiohead", "item_key": 100},
    ]
    assert featured["Sour Times (feat. Radiohead)"]["artist_parts"] == [
        {"text": "Portishead", "item_key": 101}
    ]
    # On the album's page too, for the track with an artist of its own.
    album = (await owner.get(f"/api/libraries/{sid}/library/albums/202")).json()
    parts = {t["title"]: [p["item_key"] for p in t["artist_parts"]] for t in album["tracks"]}
    assert parts["Roads"] == [101, None, 100]
    assert parts["Sour Times (feat. Radiohead)"] == []
    # And in the lists of tracks, and the queue.
    rows = (await owner.get(f"/api/libraries/{sid}/library/tracks?q=Roads")).json()["items"]
    assert [p["text"] for p in rows[0]["artist_parts"]] == ["Portishead", " feat. ", "Radiohead"]
    queue = await owner.post(
        f"/api/libraries/{sid}/player/queues",
        json={"kind": "songs", "item_keys": [rows[0]["item_key"]]},
        headers=HEAD,
    )
    assert queue.status_code == 200, queue.text
    assert [p["item_key"] for p in queue.json()["items"][0]["artist_parts"]] == [101, None, 100]
    # Their own albums aren't "appears on", and nobody credits Portishead.
    other = (await owner.get(f"/api/libraries/{sid}/library/artists/101/appears-on")).json()
    assert other == {"albums": [], "featured": []}
    missing = await owner.get(f"/api/libraries/{sid}/library/artists/999/appears-on")
    assert missing.status_code == 404
