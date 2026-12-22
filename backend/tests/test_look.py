"""The quick look: folders that changed are told from the folders alone, and read by a small
scan of just those."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.db import get_sessionmaker
from humpback.db.models import FileScan, MediaFile, MusicDir, Track
from humpback.tags import look
from humpback.tags.scan import Scope, walk_all
from tests.fakes import CSRF, FakePlex, sample_image
from tests.test_files import make_audio, tag_flac
from tests.test_own_library import DUMMY, folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library


def test_a_scope_is_some_folders_files() -> None:
    scope = Scope(frozenset({"", "A/One"}), frozenset({"B"}))
    assert scope.has("loose.flac") and scope.has("A/One/01.flac")
    assert not scope.has("A/Two/01.flac") and not scope.has("A/One/CD1/01.flac")
    assert scope.has("B/x.flac") and scope.has("B/deep/down/x.flac") and not scope.has("Bb/x.flac")
    assert Scope.of({"flat": {"A": 1.0}, "deep": ["B"]}) == Scope(
        frozenset({"A"}), frozenset({"B"})
    )


def test_what_changed_is_told_from_the_folders_dates() -> None:
    before = {"": 1.0, "A": 2.0, "A/One": 3.0, "B": 4.0, "B/Two": 5.0, "B/Two/CD1": 6.0}
    now = {"": 1.0, "A": 2.5, "A/One": 3.0, "A/New": 9.0}
    # A folder with another date, a new one; and of those gone, only the topmost.
    assert look.changed(before, now) == {"flat": {"A": 2.5, "A/New": 9.0}, "deep": ["B"]}
    assert look.changed(before, before) == {"flat": {}, "deep": []}


def test_a_scope_is_all_that_is_walked(tmp_path: Path) -> None:
    for name in ("A/One/1.flac", "A/One/CD2/2.flac", "A/Two/3.flac", "B/4.flac", "5.flac"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "A/One/1.lrc").write_text("la")

    def found(scope: Scope | None) -> list[str]:
        return sorted(f.path for f in walk_all(tmp_path, scope).audio)

    assert len(found(None)) == 5 and set(walk_all(tmp_path).dirs) == {
        "", "A", "A/One", "A/One/CD2", "A/Two", "B",
    }  # fmt: skip
    assert found(Scope(frozenset({"A/One"}))) == ["A/One/1.flac"]
    assert list(walk_all(tmp_path, Scope(frozenset({"A/One"}))).lyrics) == ["A/One/1.lrc"]
    assert found(Scope(frozenset({""}), frozenset({"A/One"}))) == [
        "5.flac", "A/One/1.flac", "A/One/CD2/2.flac",
    ]  # fmt: skip
    assert found(Scope(frozenset({"gone"}), frozenset({"also gone"}))) == []


async def _titles(sid: int) -> set[str]:
    async with get_sessionmaker()() as db:
        return set(await db.scalars(select(Track.title).where(Track.library_id == sid)))


async def _looked() -> list[FileScan]:
    """A look, and what it queued run."""
    from humpback.worker import look_at_music_folders, scan_music_files

    ids = await look_at_music_folders()
    for scan_id in ids:
        await scan_music_files.func(scan_id=scan_id)
    async with get_sessionmaker()() as db:
        return [scan for scan_id in ids if (scan := await db.get(FileScan, scan_id))]


@pytest.mark.db
async def test_new_music_is_found_without_reading_the_whole_folder(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    before = await _titles(sid)
    # The full scan kept every folder's date: nothing has changed since.
    async with get_sessionmaker()() as db:
        kept = set(await db.scalars(select(MusicDir.path)))
    assert {"", "Radiohead", "Radiohead/OK Computer", "Portishead/Dummy"} <= kept
    assert await _looked() == []

    # An album arrives: its folder, and the artist's it's in, are what's read.
    make_audio(folder / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(
        folder / "Portishead" / "Third" / "01 Silence.flac",
        title="Silence", **DUMMY | {"album": "Third", "date": "2008"},
    )  # fmt: skip
    (scan,) = await _looked()
    assert (scan.kind, scan.status) == ("quick", "succeeded"), scan.error
    assert set(scan.params["flat"]) == {"Portishead", "Portishead/Third"}
    assert scan.params["deep"] == []
    assert (scan.stats["files"], scan.stats["read"], scan.stats["library_tracks"]) == (
        1, 1, len(before) + 1,
    )  # fmt: skip
    assert await _titles(sid) == before | {"Silence"}
    albums = (await owner.get(f"/api/libraries/{mine}/library/albums")).json()
    assert "Third" in {a["title"] for a in albums["items"]}

    # Read once more at the next look (files may have been arriving still): nothing new,
    # so the library isn't put together again, and the folders are settled.
    (again,) = await _looked()
    assert (again.kind, again.stats["changed"]) == ("quick", 0)
    assert "library_tracks" not in again.stats
    assert await _looked() == []
    # (The scan people see as the last one is still the full one.)
    status = (await owner.get("/api/own-library")).json()
    assert status["scan_status"] == "succeeded"

    # A track taken out, and a whole album with its folder.
    (folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac").unlink()
    shutil.rmtree(folder / "Portishead" / "Third")
    (scan,) = await _looked()
    assert set(scan.params["flat"]) == {"Portishead", "Radiohead/OK Computer"}
    assert scan.params["deep"] == ["Portishead/Third"]
    assert scan.stats["removed"] == 2
    assert await _titles(sid) == before - {"Karma Police"}
    await _looked()
    assert await _looked() == []
    async with get_sessionmaker()() as db:
        assert "Portishead/Third" not in set(await db.scalars(select(MusicDir.path)))
        # What wasn't looked at is as it was.
        assert await db.scalar(
            select(MediaFile.id).where(MediaFile.path == "Portishead/Dummy/11 Glory Box.flac")
        )

    # A folder that isn't there (not mounted) is left alone: nothing is taken out.
    shutil.move(str(folder), str(folder) + ".away")
    assert await _looked() == []
    assert await _titles(sid) == before - {"Karma Police"}


@pytest.mark.db
async def test_a_picture_written_again_as_it_was_isnt_a_change(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    """A picture written again with the same content (as artwork jobs and other programs do)
    gives the folder a new date, but the library isn't built again for it; a new picture is."""
    await _library(app, plex, folder)
    artist = folder / "Radiohead"
    stamp = iter(range(2_000_000_000, 2_000_000_100))

    def write(data: bytes) -> None:
        # (As humpback.artwork.folders writes it: beside it, then over it.)
        (artist / ".artist.jpg.new").write_bytes(data)
        (artist / ".artist.jpg.new").replace(artist / "artist.jpg")
        at = next(stamp)
        os.utime(artist / "artist.jpg", (at, at))
        os.utime(artist, (at, at))

    write(sample_image("JPEG"))
    (scan,) = await _looked()
    assert scan.stats["changed"] == 1 and "library_tracks" in scan.stats
    (again,) = await _looked()
    assert again.stats["changed"] == 0
    assert await _looked() == []

    # The same picture again: read, found as it was, and the folder settled straight away.
    write(sample_image("JPEG"))
    (scan,) = await _looked()
    assert (scan.stats["images"], scan.stats["changed"]) == (1, 0)
    assert "library_tracks" not in scan.stats
    assert await _looked() == []

    # Another picture: the library is built again.
    write(sample_image("JPEG", (200, 200)))
    (scan,) = await _looked()
    assert scan.stats["changed"] == 1 and "library_tracks" in scan.stats


@pytest.mark.db
async def test_quick_scans_and_re_scans_are_switched_on_their_own(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    """A folder can have quick scans without re-scans, or re-scans without quick scans."""
    owner, _mine, sid = await _library(app, plex, folder)
    before = await _titles(sid)
    (one,) = (await owner.get("/api/own-library")).json()["folders"]
    assert (one["quick_auto"], one["scan_auto"]) == (True, True)

    # Re-scans off: quick scans still find new music.
    off = await owner.put(
        f"/api/own-library/folders/{one['id']}", json={"scan_auto": False}, headers=CSRF
    )
    assert [(f["quick_auto"], f["scan_auto"]) for f in off.json()["folders"]] == [(True, False)]
    make_audio(folder / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(
        folder / "Portishead" / "Third" / "01 Silence.flac",
        title="Silence", **DUMMY | {"album": "Third", "date": "2008"},
    )  # fmt: skip
    (scan,) = await _looked()
    assert scan.kind == "quick"
    assert await _titles(sid) == before | {"Silence"}
    await _looked()

    # Quick scans off, re-scans on: nothing is looked at.
    swapped = await owner.put(
        f"/api/own-library/folders/{one['id']}",
        json={"quick_auto": False, "scan_auto": True},
        headers=CSRF,
    )
    assert [(f["quick_auto"], f["scan_auto"]) for f in swapped.json()["folders"]] == [(False, True)]
    shutil.rmtree(folder / "Portishead" / "Third")
    assert await _looked() == []
    assert await _titles(sid) == before | {"Silence"}
    # On again, the next look catches up.
    await owner.put(
        f"/api/own-library/folders/{one['id']}", json={"quick_auto": True}, headers=CSRF
    )
    await _looked()
    assert await _titles(sid) == before


@pytest.mark.db
async def test_a_quick_scan_that_fails_isnt_tried_again_until_something_else_changes(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No loop: a small scan that fails waits for a change, and the admins are told."""
    from humpback.tags import scan as scan_

    owner, _mine, sid = await _library(app, plex, folder)
    before = await _titles(sid)
    reading = scan_._scan

    async def broken(*args: object, **kwargs: object) -> dict[str, int]:
        raise RuntimeError("a file the reader can't take")

    monkeypatch.setattr(scan_, "_scan", broken)
    make_audio(folder / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(
        folder / "Portishead" / "Third" / "01 Silence.flac",
        title="Silence", **DUMMY | {"album": "Third", "date": "2008"},
    )  # fmt: skip
    (failed,) = await _looked()
    assert (failed.kind, failed.status) == ("quick", "failed")
    told = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["instance"]]
    assert [(n["level"], n["title"], n["resolved_at"]) for n in told] == [
        ("error", "Scanning music failed", None)
    ]
    assert "once something in it changes" in told[0]["detail"]
    assert told[0]["link"] == "/settings/common/library/folders"

    # The same folders with the same dates: not asked for again, minute after minute.
    assert await _looked() == []
    assert await _looked() == []

    # Something else changes: read again, the album that failed with it. Fixed: so is the
    # notification.
    monkeypatch.setattr(scan_, "_scan", reading)
    (folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac").unlink()
    (scan,) = await _looked()
    assert scan.status == "succeeded", scan.error
    assert {"Portishead/Third", "Radiohead/OK Computer"} <= set(scan.params["flat"])
    assert await _titles(sid) == (before | {"Silence"}) - {"Karma Police"}
    told = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["instance"]]
    assert [n["resolved_at"] is not None for n in told] == [True]
