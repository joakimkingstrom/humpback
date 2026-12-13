"""Artists' header pictures and logos between paired servers: only choices of fanart.tv's
pictures, by id, counted for what's popular (humpback.federation.friends_pictures)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import artist_art, round_art
from humpback.artwork.images import Transform
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import ArtistArtwork, ArtistPictureCount, FriendPicture, OwnChosenPicture
from humpback.federation import friends_pictures
from tests.fakes import FakePlex
from tests.test_friends_words import URL, Friend, _kind, _switch, _taken
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_said import PORTISHEAD, RADIOHEAD, _artists
from tests.test_shared_libraries import _pair

pytestmark = pytest.mark.db

ELSEWHERE = "99999999-9999-4999-8999-999999999999"
ROUND = Transform(fit=False, zoom=1.5, white=True, background="#202020").model_dump()


async def _counts() -> set[tuple[str, str, str, int, str | None]]:
    async with get_sessionmaker()() as db:
        return {
            (r.mbid, r.kind, r.picture_id, r.servers, json.dumps(r.view, sort_keys=True))
            for r in await db.scalars(select(ArtistPictureCount))
        }


def _chosen_here(mbid: str, kind: str, which: str) -> None:
    """A picture chosen here, as the editor leaves it."""
    settings = get_settings()
    artist_art.folder(settings).mkdir(parents=True, exist_ok=True)
    artist_art.path(settings, mbid, kind).write_bytes(b"picture")  # type: ignore[arg-type]
    artist_art._chosen(settings, mbid, kind).write_text(which)  # type: ignore[arg-type]


async def test_paired_servers_choices_are_counted(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _artists(sid)
    for left in artist_art.folder(get_settings()).glob("*"):
        if left.is_file():
            left.unlink()
    away, peer = await _pair(owner, plex)
    view = {"spot": 0.3, "zoom": 1.5, "across": 0.4}
    Friend(
        away,
        plex,
        {
            f"pictures/{RADIOHEAD}": {
                "background": {"id": "21", "view": view},
                "logo": {"id": "12"},
                "round": {"id": "12", "transform": ROUND},
            },
            # Not fanart.tv's: nothing usable.
            f"pictures/{PORTISHEAD}": {"logo": {"id": "x;y"}, "background": "upload"},
            f"pictures/{ELSEWHERE}": {"logo": {"id": "5"}},  # (not an artist here)
        },
        kind=friends_pictures,
    )

    # Not taken until an admin says so.
    kind = _kind((await owner.get(URL)).json()["peers"][0], "pictures")
    assert (kind["take"], kind["give"], kind["held"]) == (False, True, 0)
    await _taken()
    assert await _counts() == set()

    # Taken: counted, with the part of the header picture it showed.
    await _switch(owner, peer, "pictures", take=True)
    await _taken()
    assert await _counts() == {
        (RADIOHEAD, "background", "21", 1, json.dumps(view, sort_keys=True)),
        (RADIOHEAD, "logo", "12", 1, "null"),
        (RADIOHEAD, "round", "12", 1, json.dumps(ROUND, sort_keys=True)),
    }
    kind = _kind((await owner.get(URL)).json()["peers"][0], "pictures")
    assert (kind["held"], kind["problem"]) == (1, None)

    # Given: only what was chosen here from fanart.tv (an upload stays here), with its part.
    _chosen_here(PORTISHEAD, "logo", "33")
    _chosen_here(RADIOHEAD, "background", "upload")
    # And a round picture made here from one of fanart.tv's logos (the bulk job's isn't told).
    keys = await _artists(sid)
    async with get_sessionmaker()() as db:
        for name, by in (("Portishead", None), ("Radiohead", round_art.BY_JOB)):
            db.add(OwnChosenPicture(library_id=sid, kind="artist", item_key=keys[name], thumb="t"))
            db.add(
                ArtistArtwork(
                    library_id=sid,
                    item_key=keys[name],
                    source="fanart",
                    settings={"transform": ROUND, "fanart_id": "34"} | ({"by": by} if by else {}),
                )
            )
        await db.commit()
    got = await away.ask(
        "POST",
        friends_pictures.PACK_PATH,
        {"keys": [f"pictures/{PORTISHEAD}", f"pictures/{RADIOHEAD}"]},
    )
    assert got.status_code == 200, got.text
    assert json.loads(got.json()["pack"])["items"] == [
        [
            f"pictures/{PORTISHEAD}",
            {"logo": {"id": "33"}, "round": {"id": "34", "transform": ROUND}},
        ]
    ]

    # Not taken any more: not counted.
    kind = await _switch(owner, peer, "pictures", take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert await _counts() == set()
    async with get_sessionmaker()() as db:
        assert list(await db.scalars(select(FriendPicture))) == []


def test_a_choice_is_read_strictly() -> None:
    read = friends_pictures.read
    assert read({"logo": {"id": "12"}}) == {"logo": {"id": "12"}}
    assert read({"background": {"id": "1", "view": {"spot": None, "zoom": 2, "across": 1}}}) == {
        "background": {"id": "1", "view": {"spot": None, "zoom": 2.0, "across": 1.0}}
    }
    # A part out of bounds is left out; what isn't fanart.tv's is nothing.
    assert read({"background": {"id": "1", "view": {"spot": 3, "zoom": 9}}}) == {
        "background": {"id": "1"}
    }
    assert read({"logo": {"id": "../x"}}) is None
    # A round picture's recipe: as the editor makes it, nothing more.
    assert read({"round": {"id": "7", "transform": {"zoom": 2, "invert": True}}}) == {
        "round": {"id": "7", "transform": Transform(zoom=2, invert=True).model_dump()}
    }
    assert read({"round": {"id": "7", "transform": {"zoom": 9}}}) is None
    assert read({"round": {"id": "7", "transform": {"invert": "yes"}}}) is None
    assert read({"round": {"id": "7", "transform": {"script": 1}}}) is None
    assert read({"round": {"id": "7"}}) is None
    assert friends_pictures._most([{"a": 2}, {"a": 1}, {"a": 2}]) == {"a": 2}
    assert read(["logo"]) is None
    assert friends_pictures._middle(
        [{"spot": 0.2, "zoom": 1, "across": 0.5}, {"spot": None, "zoom": 3, "across": 0.1}]
    ) == {"spot": 0.2, "zoom": 2.0, "across": 0.3}
