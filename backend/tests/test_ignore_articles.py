"""Sorting artists without their articles: "The Avalanches" under A, for the person who asks
for it, in the app and in other people's apps."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from humpback.db import get_sessionmaker
from humpback.db.models import Artist
from humpback.library.queries import without_article
from tests.fakes import CSRF, FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_subsonic import Rest, _app_password

pytestmark = pytest.mark.db

BOTH = ("Radiohead", "The Avalanches")  # (the folder's "Unknown artist" left out)


def test_one_article_is_skipped_and_only_before_a_name() -> None:
    assert without_article("The Beatles") == "Beatles"
    assert without_article("A Tribe Called Quest") == "Tribe Called Quest"
    assert without_article("Die Antwoord") == "Antwoord"
    assert without_article("L\u2019Impératrice") == "Impératrice"
    assert without_article("Les Rita Mitsouko") == "Rita Mitsouko"
    for kept in ("Theatre of Tragedy", "Abba", "Lady Gaga", "Beatles, The", "The "):
        assert without_article(kept) == kept


async def test_artists_sorted_without_their_articles(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Artist)
            .where(Artist.library_id == sid, Artist.title == "Portishead")
            .values(title="The Avalanches", title_sort=None)
        )
        await db.commit()
    rest = Rest(owner, *await _app_password(owner))

    async def names() -> list[str]:
        got = await owner.get(f"/api/libraries/{mine}/library/artists", params={"sort": "title"})
        assert got.status_code == 200, got.text
        return [a["title"] for a in got.json()["items"] if a["title"] in BOTH]

    async def letters() -> list[str]:
        got = await owner.get(f"/api/libraries/{mine}/library/artists/index")
        return [e["label"] for e in got.json() if e["label"] != "U"]

    async def filed() -> tuple[str, dict[str, list[str]]]:
        got = (await rest.ok("getArtists"))["artists"]
        return got["ignoredArticles"], {
            i["name"]: [a["name"] for a in i["artist"]] for i in got["index"] if i["name"] != "U"
        }

    assert await names() == ["Radiohead", "The Avalanches"]
    assert await letters() == ["R", "T"]
    assert await filed() == ("", {"R": ["Radiohead"], "T": ["The Avalanches"]})

    prefs = (await owner.get("/api/auth/me")).json()["preferences"]
    assert prefs["ignore_articles"] is False
    put = await owner.put(
        "/api/auth/me/preferences", json={**prefs, "ignore_articles": True}, headers=CSRF
    )
    assert put.status_code == 200, put.text

    assert await names() == ["The Avalanches", "Radiohead"]
    assert await letters() == ["A", "R"]
    ignored, index = await filed()
    assert ignored.split()[:3] == ["The", "A", "An"]
    assert index == {"A": ["The Avalanches"], "R": ["Radiohead"]}
