"""A quality upgrade of an album, through Lidarr (humpback.better_copy): found by the files'
MusicBrainz tags, its quality beside the profile's aim, the better copies to choose from (by
their format, whatever the profile ranks higher), the worker putting a chosen copy in place
when Lidarr holds it back, and Lidarr looking by itself while the files are below the aim."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from humpback import better_copy
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_files, signed_in
from tests.test_files import make_audio, music, tag_flac  # noqa: F401 - fixtures
from tests.test_lidarr import RADIOHEAD, SETUP, FakeLidarr

GROUP = "b1392450-e666-3926-a536-22c65f834433"
RELEASE = "0b6b4ba0-d36f-47bd-b4ea-6a5b91842d29"
PROFILE = {
    "id": 1,
    "name": "Any",
    "upgradeAllowed": True,
    "cutoff": 4,
    "items": [
        {"quality": {"id": 0, "name": "Unknown"}, "items": [], "allowed": False},
        {"quality": {"id": 2, "name": "MP3-192"}, "items": [], "allowed": True},
        {"quality": {"id": 4, "name": "MP3-320"}, "items": [], "allowed": True},
        {
            "id": 1000, "name": "Lossless", "allowed": True,
            "items": [
                {"quality": {"id": 6, "name": "FLAC"}, "items": [], "allowed": True},
                {"quality": {"id": 21, "name": "FLAC 24bit"}, "items": [], "allowed": True},
            ],
        },
    ],
}  # fmt: skip


def _release(
    guid: str, quality: int, name: str, seeders: int, why: str = "Existing file meets cutoff"
) -> dict[str, Any]:
    return {
        "guid": guid, "indexerId": 3, "indexer": "Indexer", "title": f"OK Computer ({name})",
        "size": 100_000_000, "quality": {"quality": {"id": quality, "name": name}},
        "protocol": "torrent", "seeders": seeders, "leechers": 0, "age": 10,
        "approved": False, "rejections": [why],
    }  # fmt: skip


RELEASES = [
    _release("mp3", 4, "MP3-320", 90),
    _release("flac", 6, "FLAC", 12),
    _release("hires", 21, "FLAC 24bit", 3),
    _release("flac-more", 6, "FLAC", 40),
    # Another edition: Lidarr turns it down for more than its quality.
    _release("anniversary", 6, "FLAC", 99, "Wrong album"),
]

# A profile that ranks lossy above lossless (worst first), aiming for MP3-320.
LOSSY = {
    "id": 1,
    "name": "Lossy",
    "upgradeAllowed": True,
    "cutoff": 4,
    "items": [
        {"quality": {"id": 0, "name": "Unknown"}, "items": [], "allowed": False},
        {
            "id": 1000, "name": "Lossless", "allowed": False,
            "items": [
                {"quality": {"id": 6, "name": "FLAC"}, "items": [], "allowed": False},
                {"quality": {"id": 21, "name": "FLAC 24bit"}, "items": [], "allowed": False},
            ],
        },
        {"quality": {"id": 2, "name": "MP3-192"}, "items": [], "allowed": True},
        {"quality": {"id": 4, "name": "MP3-320"}, "items": [], "allowed": True},
    ],
}  # fmt: skip


class CopyLidarr(FakeLidarr):
    """The fake Lidarr, with an album's files, quality profiles and the download queue."""

    def __init__(self, router: respx.MockRouter) -> None:
        self.files: list[dict[str, Any]] = []
        self.queue: list[dict[str, Any]] = []
        self.importable: list[dict[str, Any]] = []
        self.profile = dict(PROFILE)
        super().__init__(router)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        params = dict(request.url.params)
        if request.headers.get("X-Api-Key") == SETUP["api_key"]:
            if path == "/trackfile":
                return httpx.Response(200, json=self.files)
            if path == "/qualityprofile/1":
                return httpx.Response(200, json=self.profile)
            if path == "/queue/details":
                return httpx.Response(200, json=self.queue)
            if path == "/manualimport":
                found = [i for i in self.importable if i["downloadId"] == params["downloadId"]]
                return httpx.Response(200, json=found)
            if path == "/release" and request.method == "GET":
                return httpx.Response(200, json=RELEASES)
            if path == "/album" and "artistId" in params:
                return httpx.Response(200, json=list(self.albums.values()))
        return super().handle(request)

    def has(self, *, monitored: bool = False) -> None:
        self.albums[7] = {
            "id": 7, "title": "OK Computer", "foreignAlbumId": GROUP, "monitored": monitored,
            "artistId": 1, "artist": {"id": 1, "foreignArtistId": RADIOHEAD, "qualityProfileId": 1},
            "releases": [{"foreignReleaseId": RELEASE, "monitored": True}],
        }  # fmt: skip

    def holds(self, folder: str, quality: int, name: str, *, below: bool, mark: str = "") -> None:
        self.files = [
            {
                "id": n, "albumId": 7, "path": f"{folder}/{mark}{key}.flac",
                "quality": {"quality": {"id": quality, "name": name}},
                "qualityCutoffNotMet": below,
            }
            for n, key in enumerate((300, 301), start=1)
        ]  # fmt: skip


@pytest.fixture
def fake_lidarr(plex: FakePlex) -> CopyLidarr:
    return CopyLidarr(plex.router)


def _tagged(root: Path, **tags: str) -> None:
    for key in (300, 301):
        tag_flac(root / f"{key}.flac", **tags)


@pytest.mark.db
async def test_a_better_copy_of_an_album(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    fake_lidarr: CopyLidarr,
) -> None:
    _tagged(
        music,
        musicbrainz_releasegroupid=GROUP,
        musicbrainz_albumid=RELEASE,
        musicbrainz_albumartistid=RADIOHEAD,
    )
    owner, sid = await owner_with_files(app, music)
    url = f"/api/libraries/{sid}/library/albums/200/better-copy"

    # Lidarr's, for admins, once it's connected.
    assert (await owner.get(url)).status_code == 404
    assert (await owner.put("/api/admin/lidarr", json=SETUP, headers=CSRF)).status_code == 200
    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.get(url)).status_code in (403, 404)

    # Only for albums Lidarr has, with these files.
    assert (await owner.get(url)).json()["state"] == "absent"
    fake_lidarr.has()
    assert (await owner.get(url)).json()["state"] == "no_files"
    fake_lidarr.holds("/data/music", 4, "MP3-320", below=False, mark="Copy of ")
    assert (await owner.get(url)).json()["state"] == "elsewhere"
    refused = await owner.get(f"{url}/releases")
    assert refused.status_code == 409 and "somewhere else" in refused.json()["detail"]

    # As good as the profile aims for: Lidarr won't look by itself, but the better copies
    # its indexers have are there to choose from, the best first.
    fake_lidarr.holds("/data/music", 4, "MP3-320", below=False)
    copy = (await owner.get(url)).json()
    assert copy == {
        "state": "found", "album_id": 7, "qualities": ["MP3-320"], "profile": "Any",
        "aim": "MP3-320", "wanted": False, "downloading": [], "upgrades": [],
    }  # fmt: skip
    search = await owner.post(f"{url}/search", headers=CSRF)
    assert search.status_code == 409 and "choose a copy" in search.json()["detail"]
    # By their format, the best first (hi-res, then FLAC by seeders); not the MP3-320 (no
    # better), nor the other edition.
    found = (await owner.get(f"{url}/releases")).json()
    assert [r["guid"] for r in found] == ["hires", "flac-more", "flac"]
    assert [r["quality"] for r in found] == ["FLAC 24bit", "FLAC", "FLAC"]
    assert all(r["profile_takes"] for r in found)

    # A profile that ranks FLAC below MP3: still offered, but Lidarr won't put it in place.
    fake_lidarr.profile = dict(LOSSY)
    found = (await owner.get(f"{url}/releases")).json()
    assert [r["guid"] for r in found] == ["hires", "flac-more", "flac"]
    assert not any(r["profile_takes"] for r in found)
    fake_lidarr.profile = dict(PROFILE)

    # Chosen: Lidarr downloads it, it's kept until it's in place, and what's downloading is
    # shown.
    grab = {"guid": "flac-more", "indexer_id": 3, "title": "OK Computer (FLAC)", "quality": "FLAC"}
    assert (await owner.post(f"{url}/grab", json=grab, headers=CSRF)).status_code == 204
    assert fake_lidarr.grabbed == [{"guid": "flac-more", "indexerId": 3}]
    assert (await owner.get(url)).json()["upgrades"] == [
        {"title": "OK Computer (FLAC)", "quality": "FLAC", "state": "waiting", "note": None}
    ]
    fake_lidarr.queue = [
        {
            "albumId": 7, "title": "OK Computer (FLAC)", "status": "downloading",
            "trackedDownloadState": "downloading", "size": 400, "sizeleft": 300,
            "quality": {"quality": {"id": 6, "name": "FLAC"}},
        }
    ]  # fmt: skip
    assert (await owner.get(url)).json()["downloading"] == [
        {"title": "OK Computer (FLAC)", "quality": "FLAC", "state": "downloading", "progress": 0.25}
    ]

    # Below the aim: Lidarr looks by itself, and keeps the album monitored for later ones.
    fake_lidarr.queue = []
    fake_lidarr.profile = {**PROFILE, "cutoff": 1000}
    fake_lidarr.holds("/data/music", 4, "MP3-320", below=True)
    copy = (await owner.get(url)).json()
    assert copy["aim"] == "Lossless" and copy["wanted"] is True
    assert (await owner.post(f"{url}/search", headers=CSRF)).status_code == 204
    assert fake_lidarr.albums[7]["monitored"] is True
    assert fake_lidarr.commands[-1] == {"name": "AlbumSearch", "albumIds": [7]}

    # A profile that doesn't allow upgrades: Lidarr wouldn't, so it isn't asked to.
    fake_lidarr.profile = {**PROFILE, "cutoff": 1000, "upgradeAllowed": False}
    assert (await owner.get(url)).json()["wanted"] is False


class _Client:
    """Enough of LidarrClient to find an album by its artist's albums."""

    def __init__(self, albums: list[dict[str, Any]]) -> None:
        self.albums = albums

    async def album(self, mbid: str) -> dict[str, Any] | None:
        return next((a for a in self.albums if a["foreignAlbumId"] == mbid), None)

    async def artist(self, mbid: str) -> dict[str, Any] | None:
        return {"id": 1} if mbid == RADIOHEAD else None

    async def artist_albums(self, artist_id: int) -> list[dict[str, Any]]:
        return self.albums


def test_finding_the_album_without_its_release_group() -> None:
    other = {"id": 6, "foreignAlbumId": "x", "releases": [{"foreignReleaseId": "y"}]}
    ok = {"id": 7, "foreignAlbumId": GROUP, "releases": [{"foreignReleaseId": RELEASE}]}
    client: Any = _Client([other, ok])

    def find(**said: str | None) -> Any:
        ids = better_copy.Ids(**{"release": None, "group": None, "artist": None, **said})
        return asyncio.run(better_copy.find(client, ids))

    assert find(group=GROUP)["id"] == 7
    assert find(release=RELEASE, artist=RADIOHEAD)["id"] == 7
    assert find(release=RELEASE) is None  # (no artist to look among)
    assert find(release="z", artist=RADIOHEAD) is None


def test_qualities_by_the_profile() -> None:
    assert better_copy.ranks(PROFILE) == {0: 0, 2: 1, 4: 2, 6: 3, 21: 3}
    assert better_copy.aim(PROFILE) == "MP3-320"
    assert better_copy.aim({**PROFILE, "cutoff": 1000}) == "Lossless"
    copy = better_copy.Copy(
        "found",
        profile=PROFILE,
        files=[
            {"quality": {"quality": {"id": 6, "name": "FLAC"}}},
            {"quality": {"quality": {"id": 2, "name": "MP3-192"}}},
        ],
    )
    assert copy.qualities() == ["MP3-192", "FLAC"]
    # Better than the worst file: MP3-320 replaces the MP3-192 one.
    assert copy.better(RELEASES[0]) and copy.better(RELEASES[1])
    assert not copy.better({"quality": {"quality": {"id": 2, "name": "MP3-192"}}})
    # The profile puts the FLAC 24bit in place by itself only above every file (the FLAC).
    assert not copy.profile_takes(RELEASES[2])
    assert better_copy.cutoff_place(PROFILE) == 2 and better_copy.cutoff_place(LOSSY) == 3


def test_where_a_download_is() -> None:
    state = better_copy.download_state
    assert state({"status": "queued"}) == "queued"
    assert state({"status": "downloading", "trackedDownloadState": "downloading"}) == "downloading"
    assert state({"status": "completed", "trackedDownloadState": "importPending"}) == "importing"
    assert state({"status": "failed"}) == "failed"
    assert better_copy.progress({"size": 0, "sizeleft": 0}) is None
    assert better_copy.progress({"size": 200, "sizeleft": 50}) == 0.75


def test_same_files() -> None:
    assert better_copy.same_files(["/data/music/A/B/01.flac"], ["A/B/01.flac"])
    assert better_copy.same_files(["C:\\Music\\A\\B\\01.flac"], ["A/B/01.flac"])
    assert not better_copy.same_files(["/data/music/A/C/01.flac"], ["A/B/01.flac"])
    assert not better_copy.same_files(["/data/music/A/B/101.flac"], ["B/01.flac"])


def _held(download_id: str = "dl-1") -> dict[str, Any]:
    """A FLAC download Lidarr holds back: its profile doesn't rank it above the files."""
    return {
        "albumId": 7, "downloadId": download_id, "title": "OK Computer (FLAC)",
        "status": "completed", "trackedDownloadState": "importPending",
        "trackedDownloadStatus": "warning", "size": 400, "sizeleft": 0,
        "quality": {"quality": {"id": 6, "name": "FLAC"}},
        "statusMessages": [{"messages": ["Not an upgrade for existing track file(s)"]}],
    }  # fmt: skip


@pytest.mark.db
async def test_a_copy_lidarr_holds_back_is_put_in_place(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    fake_lidarr: CopyLidarr,
) -> None:
    from humpback import lidarr
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker

    _tagged(
        music,
        musicbrainz_releasegroupid=GROUP,
        musicbrainz_albumid=RELEASE,
        musicbrainz_albumartistid=RADIOHEAD,
    )
    owner, sid = await owner_with_files(app, music)
    url = f"/api/libraries/{sid}/library/albums/200/better-copy"
    assert (await owner.put("/api/admin/lidarr", json=SETUP, headers=CSRF)).status_code == 200
    fake_lidarr.has(monitored=True)
    fake_lidarr.profile = dict(LOSSY)
    fake_lidarr.holds("/data/music", 4, "MP3-320", below=False)
    grab = {"guid": "flac", "indexer_id": 3, "title": "OK Computer (FLAC)", "quality": "FLAC"}
    assert (await owner.post(f"{url}/grab", json=grab, headers=CSRF)).status_code == 204

    async def run() -> dict[str, int]:
        async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
            found = await lidarr.connected(db, get_settings(), http)
            assert found is not None
            return dict(await better_copy.finish(db, found.client))

    async def upgrade() -> dict[str, Any]:
        upgrades: list[dict[str, Any]] = (await owner.get(url)).json()["upgrades"]
        return upgrades[0]

    # Still downloading: nothing to do.
    fake_lidarr.queue = [{**_held(), "status": "downloading", "trackedDownloadState": "downloading",
                          "trackedDownloadStatus": "ok", "sizeleft": 100}]  # fmt: skip
    assert await run() == {}
    assert (await upgrade())["state"] == "waiting"

    # Downloaded, and held back: Lidarr is told to import it in place of the old files (only
    # the files it could match to the album's tracks).
    fake_lidarr.queue = [_held()]
    fake_lidarr.importable = [
        {
            "path": "/downloads/OK Computer/01.flac", "downloadId": "dl-1", "artist": {"id": 1},
            "album": {"id": 7}, "albumReleaseId": 70, "tracks": [{"id": 300}],
            "quality": {"quality": {"id": 6, "name": "FLAC"}},
        },
        {
            "path": "/downloads/OK Computer/cover.flac", "downloadId": "dl-1",
            "artist": {"id": 1}, "album": None, "tracks": [],
        },
    ]  # fmt: skip
    assert await run() == {"importing": 1}
    command = fake_lidarr.commands[-1]
    assert command["name"] == "ManualImport" and command["replaceExistingFiles"] is True
    assert [f["path"] for f in command["files"]] == ["/downloads/OK Computer/01.flac"]
    assert command["files"][0]["trackIds"] == [300] and command["files"][0]["albumId"] == 7
    assert (await upgrade())["state"] == "importing"

    # In place: done, and Lidarr stops watching the album, or its profile would swap it back.
    fake_lidarr.queue = []
    fake_lidarr.holds("/data/music", 6, "FLAC", below=True)
    assert await run() == {"done": 1}
    done = await upgrade()
    assert done["state"] == "done" and "no longer watches" in (done["note"] or "")
    assert fake_lidarr.albums[7]["monitored"] is False
    assert await run() == {}


@pytest.mark.db
async def test_a_copy_lidarr_couldnt_match_or_that_failed(
    app: FastAPI,
    plex: FakePlex,
    music: Path,  # noqa: F811
    fake_lidarr: CopyLidarr,
) -> None:
    from humpback import lidarr
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker

    _tagged(
        music,
        musicbrainz_releasegroupid=GROUP,
        musicbrainz_albumid=RELEASE,
        musicbrainz_albumartistid=RADIOHEAD,
    )
    owner, sid = await owner_with_files(app, music)
    url = f"/api/libraries/{sid}/library/albums/200/better-copy"
    assert (await owner.put("/api/admin/lidarr", json=SETUP, headers=CSRF)).status_code == 200
    fake_lidarr.has(monitored=True)
    fake_lidarr.profile = dict(LOSSY)
    fake_lidarr.holds("/data/music", 4, "MP3-320", below=False)

    async def run() -> None:
        async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
            found = await lidarr.connected(db, get_settings(), http)
            assert found is not None
            await better_copy.finish(db, found.client)

    grab = {"guid": "flac", "indexer_id": 3, "title": "OK Computer (FLAC)", "quality": "FLAC"}
    assert (await owner.post(f"{url}/grab", json=grab, headers=CSRF)).status_code == 204
    # Choosing another gives up on the first.
    assert (await owner.post(f"{url}/grab", json=grab, headers=CSRF)).status_code == 204
    first, second = reversed((await owner.get(url)).json()["upgrades"])
    assert first["state"] == "failed" and first["note"] == "Another copy was chosen."
    assert second["state"] == "waiting"

    # Lidarr couldn't match the files to the album: left to import in Lidarr.
    fake_lidarr.queue = [_held()]
    fake_lidarr.importable = []
    await run()
    failed = (await owner.get(url)).json()["upgrades"][0]
    assert failed["state"] == "failed" and "Activity" in (failed["note"] or "")
    assert fake_lidarr.albums[7]["monitored"] is True


def test_qualities_by_their_format() -> None:
    rank = better_copy.format_rank
    order = ["Unknown", "MP3-192", "MP3-VBR-V0", "AAC-256", "MP3-320", "FLAC", "FLAC 24bit"]
    assert sorted(order, key=rank) == order
    assert rank("ALAC") == rank("FLAC") and rank("OGG Vorbis Q10") > rank("MP3-320")
    assert rank(None) == (0, 0)
    assert better_copy.only_quality({"rejections": []})
    assert better_copy.only_quality({"rejections": ["FLAC is not wanted in profile"]})
    assert not better_copy.only_quality(
        {"rejections": ["FLAC is not wanted in profile", "Wrong album"]}
    )
    assert better_copy.held_back(_held())
    assert not better_copy.held_back({**_held(), "trackedDownloadStatus": "ok"})
    assert better_copy.held_back({"trackedDownloadState": "importBlocked"})
