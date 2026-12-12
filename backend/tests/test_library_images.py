"""Covers from Plex are kept on disk once fetched, for those whose account can see the item,
and the folder is kept under its size."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import disk_cache, library_images
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Library
from tests.fakes import FakePlex, sign_in
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db

COVER = "/library/metadata/200/thumb/1700000000"


@pytest.fixture(autouse=True)
def no_covers_kept() -> None:
    """The data folder is one for all the tests: each of these starts with nothing kept."""
    shutil.rmtree(library_images.images_dir(get_settings()), ignore_errors=True)


async def library_id() -> int:
    """The Plex server's own id (covers are kept by it, not by each person's connection)."""
    async with get_sessionmaker()() as db:
        return (await db.scalars(select(Library.id))).one()


async def test_a_cover_is_fetched_from_plex_once(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/libraries/{sid}/image"
    asked = plex.library.requests["photo"]

    first = await owner.get(url, params={"path": COVER, "size": 200})
    assert first.status_code == 200 and first.headers["content-type"] == "image/jpeg"
    assert plex.library.requests["photo"] == asked + 1
    server = await library_id()
    kept = library_images.kept_path(get_settings(), server, COVER, 256)  # (200 is served as 256)
    assert kept is not None and kept.read_bytes() == first.content

    again = await owner.get(url, params={"path": COVER, "size": 256})
    assert again.status_code == 200 and again.content == first.content
    assert again.headers["cache-control"] == "private, max-age=604800"
    assert plex.library.requests["photo"] == asked + 1  # from the copy

    # Another size, and a new version of the cover, are pictures of their own.
    assert (await owner.get(url, params={"path": COVER, "size": 600})).status_code == 200
    newer = COVER.replace("1700000000", "1800000000")
    assert (await owner.get(url, params={"path": newer, "size": 256})).status_code == 200
    assert plex.library.requests["photo"] == asked + 3

    # Not kept: a playlist's picture (one person's), and a path without a version.
    for path in ("/playlists/5/composite/1700000000", "/library/metadata/200/thumb"):
        assert library_images.kept_path(get_settings(), server, path, 256) is None
        for _ in range(2):
            assert (await owner.get(url, params={"path": path})).status_code == 200
    assert plex.library.requests["photo"] == asked + 7

    assert (await owner.get(url, params={"path": "/etc/passwd"})).status_code == 400


async def test_a_kept_cover_is_only_for_those_who_can_see_it(app: FastAPI, plex: FakePlex) -> None:
    """Album 203 isn't shared with the friend. The owner's copy of its cover isn't given to
    them: their request goes to Plex, with their own token, as it always did."""
    owner, sid = await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    theirs = f"/api/libraries/{await connect(friend)}/image"  # (their own connection to it)
    await run_queued_syncs()
    url = f"/api/libraries/{sid}/image"
    secret = "/library/metadata/203/thumb/1700000000"

    assert (await owner.get(url, params={"path": secret})).status_code == 200
    kept = library_images.kept_path(get_settings(), await library_id(), secret, 256)
    assert kept is not None and kept.exists()
    asked = plex.library.requests["photo"]
    await friend.get(theirs, params={"path": secret})
    assert plex.library.requests["photo"] == asked + 1  # Plex was asked, not the copy
    # What they can both see comes from the one copy.
    assert (await owner.get(url, params={"path": COVER})).status_code == 200
    asked = plex.library.requests["photo"]
    assert (await friend.get(theirs, params={"path": COVER})).status_code == 200
    assert plex.library.requests["photo"] == asked


def test_the_folder_is_kept_under_its_size(tmp_path: Path) -> None:
    now = time.time()
    for n in range(10):
        file = tmp_path / str(n % 2) / f"{n}.jpg"
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(b"x" * 100)
        os.utime(file, (now - 1000 + n, now - 1000 + n))  # (0 is the oldest)
    (tmp_path / "being-written.part").write_bytes(b"x" * 500)

    assert disk_cache.trim(tmp_path, 1000) == 0
    assert disk_cache.trim(tmp_path, 650) == 4
    assert sorted(p.name for p in tmp_path.rglob("*.jpg")) == [f"{n}.jpg" for n in range(4, 10)]
    assert (tmp_path / "being-written.part").exists()
    assert disk_cache.trim(tmp_path / "nowhere", 0) == 0
