"""Sorting by name the way the A to Z index files names: by their letters and digits only,
without accents, so "P.L.U.C.K." comes after "Place" and "(What's the Story)" is under W."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import literal, select, update

from humpback.db import get_sessionmaker
from humpback.db.fold import folded, sort_key
from humpback.db.models import Album, Artist
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

NAMES = (
    "P.L.U.C.K.",
    "(What's the Story) Morning Glory?",
    "Lá Roux",
    "ÉCLAT",
    "Ærøskøbing",
    "Straße",
    "Łódź",
    "!!!",
    "10,000 Maniacs",
    "Sigur Rós",
)


def test_names_are_folded_to_their_letters_and_digits() -> None:
    assert folded("P.L.U.C.K.") == "pluck"
    assert folded("(What's the Story) Morning Glory?") == "whatsthestorymorningglory"
    assert folded("Lá Roux") == "laroux"
    assert folded("Ærøskøbing") == "aeroskobing"
    assert folded("Straße") == "strasse"
    assert folded("Łódź") == "lodz"
    assert folded("!!!") == ""
    assert folded(None) == ""


@pytest.mark.db
async def test_the_database_folds_names_as_python_does(app: FastAPI) -> None:
    async with get_sessionmaker()() as db:
        for name in NAMES:
            assert await db.scalar(select(sort_key(literal(name)))) == folded(name), name


@pytest.mark.db
async def test_albums_by_title_ignore_punctuation(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    titles = {
        "Dummy": "P.L.U.C.K.",
        "OK Computer": "Pablo Picasso",
        "OK Computer OKNOTOK": "(What's the Story)",
        "Secret Album": "Place I Belong",
    }
    async with get_sessionmaker()() as db:
        for was, now in titles.items():
            await db.execute(
                update(Album).where(Album.title == was).values(title=now, title_sort=None)
            )
        await db.commit()

    async def listed(**params: Any) -> list[str]:
        resp = await owner.get(
            f"/api/libraries/{sid}/library/albums", params={"sort": "title", **params}
        )
        assert resp.status_code == 200, resp.text
        return [a["title"] for a in resp.json()["items"]]

    async def index(**params: Any) -> list[tuple[str, int, int]]:
        resp = await owner.get(
            f"/api/libraries/{sid}/library/albums/index", params={"sort": "title", **params}
        )
        assert resp.status_code == 200, resp.text
        return [(e["label"], e["position"], e["count"]) for e in resp.json()]

    assert await listed() == ["Pablo Picasso", "Place I Belong", "P.L.U.C.K.", "(What's the Story)"]
    assert await index() == [("P", 0, 3), ("W", 3, 1)]
    assert await listed(reverse="true") == [
        "(What's the Story)",
        "P.L.U.C.K.",
        "Place I Belong",
        "Pablo Picasso",
    ]
    assert await index(reverse="true") == [("W", 0, 1), ("P", 1, 3)]


@pytest.mark.db
async def test_artists_by_name_ignore_punctuation(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/artists"
    async with get_sessionmaker()() as db:
        keys = {
            title: key
            for title, key in (
                await db.execute(
                    select(Artist.title, Artist.item_key).where(Artist.library_id == sid)
                )
            ).all()
        }
        names = iter(["P.L.U.C.K.", "Pablo Picasso", "Place I Belong", "(Weird Ones)"])
        for key in keys.values():
            await db.execute(
                update(Artist)
                .where(Artist.library_id == sid, Artist.item_key == key)
                .values(title=next(names), title_sort=None)
            )
        await db.commit()

    listed = (await owner.get(base)).json()["items"]
    titles = [a["title"] for a in listed]
    expected = ["Pablo Picasso", "Place I Belong", "P.L.U.C.K.", "(Weird Ones)"][: len(keys)]
    assert titles == sorted(expected, key=folded)
    index = (await owner.get(f"{base}/index")).json()
    for entry in index:
        assert folded(titles[entry["position"]])[:1].upper() == entry["label"]
    # Stepping through artist pages goes in the same order.
    for before, after in pairwise(listed):
        near = (await owner.get(f"{base}/{after['item_key']}/neighbours")).json()
        assert near["previous"]["item_key"] == before["item_key"]


@pytest.mark.db
async def test_numbers_and_symbols_come_after_z(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    titles = {
        "Dummy": "10,000 Days",
        "OK Computer": "Zooropa",
        "OK Computer OKNOTOK": "!!!",
        "Secret Album": "Abbey Road",
    }
    async with get_sessionmaker()() as db:
        for was, now in titles.items():
            await db.execute(
                update(Album).where(Album.title == was).values(title=now, title_sort=None)
            )
        await db.commit()

    async def listed(**params: Any) -> list[str]:
        resp = await owner.get(
            f"/api/libraries/{sid}/library/albums", params={"sort": "title", **params}
        )
        assert resp.status_code == 200, resp.text
        return [a["title"] for a in resp.json()["items"]]

    async def index(**params: Any) -> list[tuple[str, int, int]]:
        resp = await owner.get(
            f"/api/libraries/{sid}/library/albums/index", params={"sort": "title", **params}
        )
        assert resp.status_code == 200, resp.text
        return [(e["label"], e["position"], e["count"]) for e in resp.json()]

    # A to Z, then "#": a number, then a name of symbols only.
    assert await listed() == ["Abbey Road", "Zooropa", "!!!", "10,000 Days"]
    assert await index() == [("A", 0, 1), ("Z", 1, 1), ("#", 2, 2)]
    # Z to A turns it all round: "#" first.
    assert await listed(reverse="true") == ["10,000 Days", "!!!", "Zooropa", "Abbey Road"]
    assert await index(reverse="true") == [("#", 0, 2), ("Z", 2, 1), ("A", 3, 1)]
