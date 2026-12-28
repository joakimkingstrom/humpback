"""Which copy of a song is played, where the app chooses: the artist's own release, then a
compilation of theirs, then a various artists album (humpback.library.copies)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from humpback.api.schemas import GuestDj
from humpback.db import get_sessionmaker
from tests import pickers
from tests.fakes import FakePlex
from tests.own import change, more_tags, owner_with_own_library


def _hits(title: str, number: int, **tags: Any) -> dict[str, Any]:
    """A track on a various artists album, older than any other release of it here."""
    return more_tags(
        200, title, number, album="Hits 22", albumartist="Various Artists", date="1992",
        musicbrainz_albumartistid="", **tags,
    )  # fmt: skip


MORE = {
    3061: _hits("Karma Police", 1),  # on OK Computer (301), and on a compilation (302)
    3062: _hits("Lucky", 2),  # on a compilation of theirs only (303)
    3063: _hits("Glory Box", 3, artist="Portishead"),  # on Dummy (304)
    3064: _hits("One Hit", 4, artist="Someone Else"),  # nowhere else
}
BEST = {300, 301, 303, 304, 305, 3064}


async def _library(app: FastAPI) -> tuple[Any, int]:
    owner, sid = await owner_with_own_library(app, MORE, {"Hits 22": 206})
    await change("albums", 206, release_type="Compilation")
    for key in MORE:  # (the best known, too: it doesn't count)
        await change("tracks", key, score=99, place=99)
    return owner, sid


@pytest.mark.db
async def test_a_radio_plays_the_artists_own_release(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await _library(app)
    library = {"source": {"kind": "library"}, "dj": "none"}
    heard: set[int] = set()
    for _ in range(6):
        heard |= {s["item_key"] for s in await pickers.station(owner, sid, library, count=6)}
    assert heard == BEST


@pytest.mark.db
async def test_the_djs_and_moar_too(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    from humpback import sonic_file
    from humpback.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await _library(app)

    async def dj(name: GuestDj, after: int) -> int | None:
        songs = (await pickers.dj(owner, sid, name, after)).songs
        return songs[0].item_key if songs else None

    # The various artists copies sound just as the others do.
    sound = {**ON_THE_WAY, 3061: ON_THE_WAY[301], 3063: ON_THE_WAY[304]}
    await _folder()
    results_file(tmp_path / "sonic.db", sound)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    assert {await dj("freeze", 300) for _ in range(5)} <= {301}
    # The Encore: by the same artist, wherever it is, but from their own releases.
    assert {await dj("twofer", 300) for _ in range(12)} <= {301, 303}
    # Playing from a various artists album: not the same song again from the artist's own.
    assert await dj("twofer", 3063) is None

    got = {(await pickers.moar_pick(owner, sid, 300, [])).item_key for _ in range(2)}  # type: ignore[union-attr]
    assert got == {301, 303}
