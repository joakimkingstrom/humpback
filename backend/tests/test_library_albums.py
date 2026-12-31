"""Library → Albums: every album with its artist, searched, filtered, and sorted."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.db import get_sessionmaker
from humpback.db.models import Album, ItemTag, Tag
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db


async def test_library_albums(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/albums"

    async def albums(**params: Any) -> dict[str, Any]:
        resp = await owner.get(base, params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()

    every = await albums()
    # By artist, then year: Portishead, Radiohead (1997, 2017), Secret Band.
    assert [(a["title"], a["artist_title"]) for a in every["items"]] == [
        ("Dummy", "Portishead"),
        ("OK Computer", "Radiohead"),
        ("OK Computer OKNOTOK", "Radiohead"),
        ("Secret Album", "Secret Band"),
    ]
    assert every["total"] == 4
    # Release types (Plex's Subformat, else its Format, else Album), for the filter.
    assert every["types"] == {"Album": 2, "Compilation": 1, "EP": 1}
    assert [a["release_type"] for a in every["items"]] == ["EP", "Album", "Compilation", "Album"]

    only = await albums(release_type="Compilation")
    assert [a["title"] for a in only["items"]] == ["OK Computer OKNOTOK"]
    assert (only["total"], only["types"]["Album"]) == (1, 2)  # the counts ignore the type
    # By album or artist name.
    assert [a["title"] for a in (await albums(q="head"))["items"]] == [
        "Dummy",
        "OK Computer",
        "OK Computer OKNOTOK",
    ]
    assert [a["title"] for a in (await albums(q="dumm"))["items"]] == ["Dummy"]
    newest = await albums(sort="newest")
    assert [a["year"] for a in newest["items"]] == [2020, 2017, 1997, 1994]
    # The other way round: the first key turned, what breaks ties as it was.
    reversed_ = await albums(sort="newest", reverse="true")
    assert [a["year"] for a in reversed_["items"]] == [1994, 1997, 2017, 2020]
    by_artist_back = await albums(reverse="true")
    assert [(a["title"], a["artist_title"]) for a in by_artist_back["items"]] == [
        ("Secret Album", "Secret Band"),
        ("OK Computer", "Radiohead"),
        ("OK Computer OKNOTOK", "Radiohead"),
        ("Dummy", "Portishead"),
    ]
    # A genre: the album's own, or its artist's.
    listed = (await owner.get(f"/api/libraries/{sid}/library/tags")).json()
    tags = {t["name"]: t["id"] for t in listed}
    rock = await albums(tag=tags["Rock"])
    # OK Computer's own, OKNOTOK by Radiohead's, Secret Album by Secret Band's.
    assert [a["title"] for a in rock["items"]] == [
        "OK Computer",
        "OK Computer OKNOTOK",
        "Secret Album",
    ]
    trip_hop = await albums(tag=tags["Trip Hop"])  # Portishead's genre
    assert [a["title"] for a in trip_hop["items"]] == ["Dummy"]
    # Paged.
    page = await albums(offset=2, limit=1)
    assert ([a["title"] for a in page["items"]], page["total"]) == (["OK Computer OKNOTOK"], 4)


async def test_an_artists_most_typical_tags_come_first(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Album.library_id).where(Album.item_key == 200))
        assert library_id
        # Zeuhl on both of Radiohead's albums, Ambient on the artist alone.
        for name, items in (("Zeuhl", (100, 200, 201)), ("Ambient", (100,))):
            tag = Tag(library_id=library_id, kind="genre", name=name)
            db.add(tag)
            await db.flush()
            db.add_all(ItemTag(library_id=library_id, item_key=i, tag_id=tag.id) for i in items)
        await db.commit()
    base = f"/api/libraries/{sid}/library"
    for page in ("artists/100", "albums/200"):
        tags = (await owner.get(f"{base}/{page}")).json()["tags"]
        genres = [t["name"] for t in tags if t["kind"] == "genre"]
        assert genres[0] == "Zeuhl" and "Rock" in genres
        assert "Ambient" not in genres or genres[-1] == "Ambient"


async def test_track_lists_for_the_crate(app: FastAPI, plex: FakePlex) -> None:
    """Albums' track lists, in the order asked, each in album order; albums someone can't
    see (or that don't exist) are left out."""
    owner, sid = await owner_with_own_library(app)
    every = (await owner.get(f"/api/libraries/{sid}/library/albums")).json()["items"]
    keys = {a["title"]: a["item_key"] for a in every}
    asked = [keys["OK Computer"], keys["Dummy"], 999_999]
    resp = await owner.get(f"/api/libraries/{sid}/library/tracklists", params={"albums": asked})
    assert resp.status_code == 200, resp.text
    found = resp.json()["albums"]
    assert [a["item_key"] for a in found] == asked[:2]
    album = (await owner.get(f"/api/libraries/{sid}/library/albums/{keys['OK Computer']}")).json()
    assert [t["title"] for t in found[0]["tracks"]] == [t["title"] for t in album["tracks"]]
    assert set(found[0]["tracks"][0]) == {"item_key", "title", "duration_ms", "disc", "number"}
    assert [t["item_key"] for t in found[0]["tracks"]] == [t["item_key"] for t in album["tracks"]]
    # With the record label, as the album has it.
    assert found[0]["studio"] == album["studio"]
    too_many = {"albums": list(range(61))}
    assert (
        await owner.get(f"/api/libraries/{sid}/library/tracklists", params=too_many)
    ).status_code == 422


async def test_where_each_letter_starts(app: FastAPI, plex: FakePlex) -> None:
    """The album index: where each letter (by artist or title) or decade starts, for the same
    filters and sort as the list."""
    owner, sid = await owner_with_own_library(app)

    async def index(**params: Any) -> list[tuple[str, int, int]]:
        resp = await owner.get(f"/api/libraries/{sid}/library/albums/index", params=params)
        assert resp.status_code == 200, resp.text
        return [(e["label"], e["position"], e["count"]) for e in resp.json()]

    # By artist: Portishead (Dummy), Radiohead (two), Secret Band.
    assert await index() == [("P", 0, 1), ("R", 1, 2), ("S", 3, 1)]
    # By title: Dummy, OK Computer, OK Computer OKNOTOK, Secret Album.
    assert await index(sort="title") == [("D", 0, 1), ("O", 1, 2), ("S", 3, 1)]
    # The same search as the list's: positions are in what's listed.
    assert await index(q="radiohead") == [("R", 0, 2)]
    # By year (newest first): 2020, 2017, 1997, 1994.
    assert await index(sort="newest") == [("2020s", 0, 1), ("2010s", 1, 1), ("1990s", 2, 2)]
    # The other way round, as the list is.
    assert await index(reverse="true") == [("S", 0, 1), ("R", 1, 2), ("P", 3, 1)]
    assert await index(sort="newest", reverse="true") == [
        ("1990s", 0, 2),
        ("2010s", 2, 1),
        ("2020s", 3, 1),
    ]
    # The other sorts have no such order.
    assert await index(sort="plays") == []


async def test_where_albums_stand_among_those_played(app: FastAPI, plex: FakePlex) -> None:
    """`play_rank`: 0 for the least played album to 1 for the most, among the played ones
    (albums with no plays have none, and don't count)."""
    from sqlalchemy import update

    from humpback.db import get_sessionmaker
    from humpback.db.models import UserItemState

    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/albums"
    async with get_sessionmaker()() as db:
        for key, plays in ((200, 10), (201, 3), (202, 1)):  # the fourth, Secret Album, isn't played
            await db.execute(
                update(UserItemState)
                .where(UserItemState.item_type == "album", UserItemState.item_key == key)
                .values(view_count=plays, listens=0)
            )
        await db.commit()
    items = (await owner.get(base, params={"sort": "title"})).json()["items"]
    ranks = {a["title"]: (a["plays"], a["play_rank"]) for a in items}
    assert ranks == {
        "Dummy": (1, 0.0),  # least played of the three
        "OK Computer": (10, 1.0),
        "OK Computer OKNOTOK": (3, 0.5),
        "Secret Album": (0, None),
    }


def test_narrower_jumps_under_a_letter() -> None:
    """A letter with many albums: the two-letter starts that exist; one holding over half of
    them is split by three letters; at most ten, in order; few albums: none."""
    from humpback.api.routes.library.albums import letter_parts

    few = [(i, f"Lucky {i}") for i in range(5)]
    assert letter_parts(few) == []
    names = (
        [f"La{c} album" for c in "bbbcdddfghhkmnp"]  # 15 under LA…, 75 % of them
        + ["Lemon", "Lido", "Lódz Beat", "Lyre", "Lune"]
    )
    parts = letter_parts([(i, n) for i, n in enumerate(sorted(names, key=str.upper))])
    labels = [p.label for p in parts]
    assert labels[:3] == ["LAB", "LAC", "LAD"] and "LO" in labels and "LA" not in labels
    assert len(parts) <= 10
    assert [p.position for p in parts] == sorted(p.position for p in parts)
    lab = parts[0]
    assert (lab.position, lab.count) == (0, 3)


async def test_where_each_letter_starts_among_the_artists(app: FastAPI, plex: FakePlex) -> None:
    """The artist index: where each letter starts by name, for the same search as the list."""
    owner, sid = await owner_with_own_library(app)

    async def index(**params: Any) -> list[tuple[str, int, int]]:
        resp = await owner.get(f"/api/libraries/{sid}/library/artists/index", params=params)
        assert resp.status_code == 200, resp.text
        return [(e["label"], e["position"], e["count"]) for e in resp.json()]

    listed = (await owner.get(f"/api/libraries/{sid}/library/artists")).json()["items"]
    found = await index()
    # Every letter is where the list has its first artist of it.
    assert found and sum(count for _, _, count in found) == len(listed)
    for label, position, _ in found:
        assert listed[position]["title"][0].upper() == label
    assert await index(q="radiohead") == [("R", 0, 1)]
    # The other way round: Z to A, as the list is then.
    back = (
        await owner.get(f"/api/libraries/{sid}/library/artists", params={"reverse": "true"})
    ).json()["items"]
    assert [a["title"] for a in back] == [a["title"] for a in reversed(listed)]
    found_back = await index(reverse="true")
    assert [label for label, _, _ in found_back] == [label for label, _, _ in reversed(found)]
    for label, position, _ in found_back:
        assert back[position]["title"][0].upper() == label
    # The other sorts have no such order.
    assert await index(sort="plays") == []
