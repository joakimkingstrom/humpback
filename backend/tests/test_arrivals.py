"""New arrivals tagged by themselves (humpback.tags.arrivals): files that turn up in a music
folder with "Tag new arrivals" on get their MusicBrainz release's tags when it's a clear
match, and are left to check when it isn't."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from mutagen.flac import FLAC
from sqlalchemy import func, select

from humpback.db import get_sessionmaker
from humpback.db.models import MediaFile, TagArrival, TagChangeSet
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_files
from tests.test_files import (  # noqa: F401 - fixtures
    OK_TITLES,
    RELEASE_ID,
    FakeMusicBrainz,
    make_audio,
    mb,
    music,
    tag_flac,
)

URL = "/api/own-library"


async def _scan(owner: httpx.AsyncClient, sid: int) -> dict[str, Any]:
    from humpback.worker import scan_music_files

    scan = (await owner.post(f"/api/libraries/{sid}/files/scans", headers=CSRF)).json()
    await scan_music_files.func(scan_id=scan["id"])
    async with get_sessionmaker()() as db:
        from humpback.db.models import FileScan

        done = await db.get(FileScan, scan["id"])
        assert done is not None and done.status == "succeeded", done and done.error
        return dict(done.stats or {})


async def _states() -> dict[str, int]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(select(TagArrival.state, func.count()).group_by(TagArrival.state))
        return {state: n for state, n in rows.all()}


async def _run() -> dict[str, int]:
    from humpback.config import get_settings
    from humpback.tags import arrivals

    async with (
        httpx.AsyncClient(headers={"User-Agent": "Humpback/test"}) as http,
        get_sessionmaker()() as db,
    ):
        return await arrivals.run(db, http, get_settings())


async def _told(owner: httpx.AsyncClient) -> list[tuple[str, str, bool]]:
    """The admins' notifications: level, title, and whether it's resolved."""
    items = (await owner.get("/api/notifications")).json()["items"]
    return [(n["level"], n["title"], n["resolved_at"] is not None) for n in items if n["instance"]]


def _album(root: Path, name: str, titles: list[str], **tags: str) -> list[Path]:
    paths = []
    for n, title in enumerate(titles, start=1):
        path = root / name / f"{n:02d} {title}.flac"
        make_audio(path)
        tag_flac(path, title=title.lower(), tracknumber=str(n), **tags)
        paths.append(path)
    return paths


@pytest.mark.db
async def test_new_arrivals_get_their_release_tags(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    mb: FakeMusicBrainz,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from humpback.tags import arrivals
    from humpback.worker import apply_tag_changes

    owner, sid = await owner_with_files(app, music)
    [folder] = (await owner.get(URL)).json()["folders"]
    assert folder["tag_arrivals"] is False

    # Off: what arrives isn't noted.
    _album(music, "Before", ["One"], artist="Someone", album="Before")
    assert "arrived" not in await _scan(owner, sid)
    assert await _states() == {}

    # On (it needs changing files allowed, too): only paths not seen before are arrivals.
    resp = await owner.put(
        f"{URL}/folders/{folder['id']}",
        json={"tag_editing": True, "tag_arrivals": True},
        headers=CSRF,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["folders"][0]["tag_arrivals"] is True
    # A release whose ID is in the files, every track there: a clear match.
    clear = _album(
        music,
        "Radiohead/OK Computer (download)",
        OK_TITLES,
        artist="Radiohead",
        albumartist="Radiohead",
        album="OK Computer (download)",
        musicbrainz_albumid=RELEASE_ID,
    )
    # Two files no release is sure for: left to check.
    _album(music, "Mystery/Unknown", ["Alpha", "Beta"], artist="Mystery", album="Unknown")
    stats = await _scan(owner, sid)
    assert stats["arrived"] == 14
    assert await _states() == {"waiting": 14}

    # Not before their folders have been quiet a while (downloads arrive a file at a time).
    assert (await _run())["tagged"] == 0
    assert await _states() == {"waiting": 14}
    monkeypatch.setattr(arrivals, "SETTLE", dt.timedelta(0))
    result = await _run()
    assert (result["tagged"], result["check"]) == (1, 1)
    assert await _states() == {"tagged": 12, "check": 2}

    async with get_sessionmaker()() as db:
        [change_set] = list(await db.scalars(select(TagChangeSet)))
    assert change_set.user_id is None
    assert change_set.description == ("New arrivals: MusicBrainz release OK Computer to 12 files")
    await apply_tag_changes.func(set_id=change_set.id)
    airbag = FLAC(clear[0])
    assert airbag["title"] == ["Airbag"]
    assert airbag["album"] == ["OK Computer"]
    assert airbag["musicbrainz_releasetrackid"] == ["00000000-0000-4000-8000-000000000001"]
    assert airbag["tracknumber"] == ["1"]  # ("1" already is track 1)

    # The list to check: the album, why, and the release found.
    base = f"/api/libraries/{sid}/files"
    found = (await owner.get(f"{base}/arrivals")).json()
    assert (found["folders"], found["waiting"], found["tagged"]) == (1, 0, 12)
    [unsure] = found["check"]
    assert (unsure["title"], unsure["artist"], unsure["files"]) == ("Unknown", "Mystery", 2)
    assert unsure["note"] and unsure["source"] == "search"
    # The admins are told there's one to check, until it's checked.
    assert await _told(owner) == [("warning", "New arrivals to check (1)", False)]
    checked = await owner.post(
        f"{base}/arrivals/checked", json={"ids": unsure["ids"]}, headers=CSRF
    )
    assert checked.status_code == 204
    assert (await owner.get(f"{base}/arrivals")).json()["check"] == []
    assert await _told(owner) == [("warning", "New arrivals to check (1)", True)]

    # Written files are read again, but they aren't new: nothing arrives.
    assert "arrived" not in await _scan(owner, sid)

    # Switched off, what's waiting is forgotten.
    _album(music, "Late", ["Two"], artist="Someone", album="Late")
    assert (await _scan(owner, sid))["arrived"] == 1
    await owner.put(f"{URL}/folders/{folder['id']}", json={"tag_arrivals": False}, headers=CSRF)
    assert "waiting" not in await _states()


@pytest.mark.db
async def test_an_album_someone_has_played_is_left_as_it_is(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    mb: FakeMusicBrainz,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from humpback.db.models import Track, UserItemState
    from humpback.tags import arrivals

    owner, sid = await owner_with_files(app, music)
    [folder] = (await owner.get(URL)).json()["folders"]
    await owner.put(
        f"{URL}/folders/{folder['id']}",
        json={"tag_editing": True, "tag_arrivals": True},
        headers=CSRF,
    )
    paths = _album(
        music,
        "Radiohead/OK Computer (again)",
        OK_TITLES,
        artist="Radiohead",
        albumartist="Radiohead",
        album="OK Computer (again)",
        musicbrainz_albumid=RELEASE_ID,
    )
    await _scan(owner, sid)
    async with get_sessionmaker()() as db:
        key = await db.scalar(
            select(MediaFile.item_key).where(MediaFile.path.endswith(paths[0].name))
        )
        track = await db.get(Track, (sid, key))
        assert track is not None
        # (Played once: the row the library keeps for the track, or a new one.)
        state = await db.scalar(
            select(UserItemState).where(
                UserItemState.library_id == sid, UserItemState.item_key == key
            )
        )
        if state is None:
            user = await db.scalar(select(UserItemState.user_id).limit(1))
            state = UserItemState(
                user_id=user,
                library_id=sid,
                item_key=key,
                item_type="track",
                section_key="own",
                seen_at=dt.datetime.now(dt.UTC),
            )
            db.add(state)
        state.view_count = 1
        await db.commit()
    monkeypatch.setattr(arrivals, "SETTLE", dt.timedelta(0))
    stats = await _run()
    assert (stats["left"], stats["check"], stats["tagged"]) == (1, 0, 0)
    # Nobody is asked to check it.
    assert (await owner.get(f"/api/libraries/{sid}/files/arrivals")).json()["check"] == []
    assert "left" in await _states()


def test_lidarr_says_which_release_and_which_file_is_which(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lidarr's paths are where it has the music mounted: a file is Lidarr's when Lidarr's
    path ends with the file's path in the music folder."""
    import asyncio

    from humpback import lidarr
    from humpback.tags import arrivals

    class Client:
        async def imported_since(self, since: dt.datetime) -> list[dict[str, Any]]:
            return [
                {"albumId": 7, "data": {"importedPath": "/data/music/A/B/01 x.flac"}},
                {"albumId": 7, "data": {"importedPath": "/data/music/A/B/02 y.flac"}},
                {"albumId": 9, "data": {"importedPath": "/data/music/C/D/01 z.flac"}},
            ]

        async def album_by_id(self, album_id: int) -> dict[str, Any]:
            return {
                "releases": [
                    {"foreignReleaseId": "not-this-one", "monitored": False},
                    {"foreignReleaseId": f"release-{album_id}", "monitored": True},
                ]
            }

        async def tracks(self, album_id: int) -> list[dict[str, Any]]:
            return [
                {"trackFileId": 70, "foreignTrackId": "track-1"},
                {"trackFileId": 71, "foreignTrackId": "track-2"},
                {"trackFileId": None, "foreignTrackId": "track-3"},  # (not downloaded)
            ]

        async def track_files(self, album_id: int) -> list[dict[str, Any]]:
            return [
                {"id": 70, "path": "/data/music/A/B/01 x.flac"},
                {"id": 71, "path": "/data/music/A/B/02 y.flac"},
            ]

    class Found:
        client = Client()

    async def connected(*_: Any) -> Found:
        return Found()

    monkeypatch.setattr(lidarr, "connected", connected)
    now = dt.datetime.now(dt.UTC)

    def arrived(file_id: int, path: str, album: int) -> arrivals._Arrived:
        return arrivals._Arrived(
            TagArrival(id=file_id, folder_id=1, path=path, found_at=now),
            MediaFile(id=file_id, folder_id=1, path=path, tags={}),
            album,
        )

    given = asyncio.run(
        arrivals._from_lidarr(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            [
                arrived(1, "A/B/01 x.flac", 500),
                arrived(2, "A/B/02 y.flac", 500),
                arrived(3, "elsewhere/E/01 q.flac", 501),  # not Lidarr's
            ],
        )
    )
    assert given == {
        500: arrivals.release_match.Given("release-7", "lidarr", {1: "track-1", 2: "track-2"})
    }


@pytest.mark.db
async def test_an_album_that_fails_doesnt_hold_up_the_rest_or_wait_forever(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    mb: FakeMusicBrainz,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No loop: an album that fails is left to check, and the rest go on; one MusicBrainz
    doesn't answer for waits six hours at most."""
    from sqlalchemy import update

    from humpback import musicbrainz
    from humpback.tags import arrivals

    owner, sid = await owner_with_files(app, music)
    [folder] = (await owner.get(URL)).json()["folders"]
    await owner.put(
        f"{URL}/folders/{folder['id']}",
        json={"tag_editing": True, "tag_arrivals": True},
        headers=CSRF,
    )
    _album(
        music, "Radiohead/OK Computer", OK_TITLES,
        artist="Radiohead", albumartist="Radiohead", album="OK Computer",
        musicbrainz_albumid=RELEASE_ID,
    )  # fmt: skip
    _album(music, "Mystery/Unknown", ["Alpha", "Beta"], artist="Mystery", album="Unknown")
    assert (await _scan(owner, sid))["arrived"] == 14
    monkeypatch.setattr(arrivals, "SETTLE", dt.timedelta(0))
    tag_album = arrivals._tag_album

    # MusicBrainz away: everything waits, and the run stops asking.
    async def away(*args: Any, **kwargs: Any) -> Any:
        raise musicbrainz.MusicBrainzError("503")

    monkeypatch.setattr(arrivals, "_tag_album", away)
    assert (await _run())["waiting"] == 14
    assert await _states() == {"waiting": 14}

    # One album breaks: it's left to check, and the other is tagged all the same.
    async def mystery_breaks(*args: Any, **kwargs: Any) -> Any:
        if any("Mystery" in a.media.path for a in args[5]):
            raise RuntimeError("something unexpected")
        return await tag_album(*args, **kwargs)

    monkeypatch.setattr(arrivals, "_tag_album", mystery_breaks)
    result = await _run()
    assert (result["tagged"], result["check"]) == (1, 1)
    assert await _states() == {"tagged": 12, "check": 2}
    found = (await owner.get(f"/api/libraries/{sid}/files/arrivals")).json()
    assert [a["note"] for a in found["check"]] == [arrivals.NOTES["error"]]
    assert await _told(owner) == [("warning", "New arrivals to check (1)", False)]

    # MusicBrainz away for more than six hours: left to check, not asked about forever.
    _album(music, "Later/Album", ["Gamma"], artist="Later", album="Album")
    assert (await _scan(owner, sid))["arrived"] == 1
    monkeypatch.setattr(arrivals, "_tag_album", away)
    assert (await _run())["waiting"] == 1
    async with get_sessionmaker()() as db:
        await db.execute(
            update(TagArrival)
            .where(TagArrival.state == "waiting")
            .values(found_at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=7))
        )
        await db.commit()
    assert (await _run())["check"] == 1
    assert await _states() == {"tagged": 12, "check": 3}
    found = (await owner.get(f"/api/libraries/{sid}/files/arrivals")).json()
    assert arrivals.NOTES["unanswered"] in [a["note"] for a in found["check"]]
    assert await _told(owner) == [("warning", "New arrivals to check (2)", False)]
