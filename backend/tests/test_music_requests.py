"""Music requests: asking, the admins' queue, adding within limits, and what people may do."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from plekstender import music_requests as mr
from tests.fakes import CSRF, FakePlex, sign_in
from tests.test_lidarr import METADATA, MUSE, NEW_ALBUM, OK_COMPUTER, FakeLidarr, connected
from tests.test_lidarr import fake_lidarr as fake_lidarr
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


def album(mbid: str, title: str, artist: str = "Radiohead") -> dict[str, Any]:
    return {"kind": "album", "mbid": mbid, "title": title, "artist": artist}


@pytest.fixture
def kinds() -> Any:
    """OK Computer an album of 12 songs, Coming Soon a single."""
    METADATA[OK_COMPUTER] |= {"albumType": "Album", "releases": [{"trackCount": 12}]}
    METADATA[NEW_ALBUM] |= {"albumType": "Single", "releases": [{"trackCount": 2}]}
    yield
    for mbid in (OK_COMPUTER, NEW_ALBUM):
        for key in ("albumType", "releases"):
            METADATA[mbid].pop(key, None)


def test_release_kinds() -> None:
    assert mr.release_kind({"albumType": "Album"}) == "album"
    assert mr.release_kind({"albumType": "EP", "secondaryTypes": ["Live"]}) == "live"
    assert (
        mr.release_kind({"albumType": "Album", "secondaryTypes": ["Compilation"]}) == "compilation"
    )
    assert mr.release_kind({"albumType": "Album", "secondaryTypes": ["Remix"]}) == "other"
    assert mr.release_kind({"albumType": "Broadcast"}) == "other"


def test_limits() -> None:
    limits = mr.Limits(albums=2, tracks=20, gigabytes=1, kinds=["album", "ep"])
    assert mr.over(limits, mr.Usage(0, 0, 0), "album", 12) is None
    assert (
        mr.over(limits, mr.Usage(0, 0, 0), "compilation", 12)
        == "Compilations need an admin's approval."
    )
    assert "2 of 2 albums" in (mr.over(limits, mr.Usage(2, 0, 0), "album", 1) or "")
    assert "8 tracks" in (mr.over(limits, mr.Usage(1, 12, 0), "album", 12) or "")
    assert "1 GB" in (mr.over(limits, mr.Usage(1, 1, 1_000_000_000), "album", 1) or "")
    monday = mr.period_start("week", dt.datetime(2026, 11, 29, 15, tzinfo=dt.UTC))
    assert monday == dt.datetime(2026, 11, 23, tzinfo=dt.UTC)
    assert mr.period_start("month", dt.datetime(2026, 11, 29, 15, tzinfo=dt.UTC)).day == 1


async def test_asking_and_the_admins_deciding(
    app: FastAPI, plex: FakePlex, fake_lidarr: FakeLidarr, kinds: Any
) -> None:
    owner, friend = await connected(app, plex)
    # Someone who may only ask: it waits, and admins hear about it.
    asked = await friend.post(
        "/api/requests", json={**album(OK_COMPUTER, "OK Computer"), "note": "Please!"}, headers=CSRF
    )
    assert asked.status_code == 201, asked.text
    request = asked.json()
    assert (request["status"], request["direct"], request["release_kind"], request["tracks"]) == (
        "waiting",
        False,
        "album",
        12,
    )
    again = await friend.post("/api/requests", json=album(OK_COMPUTER, "OK Computer"), headers=CSRF)
    assert again.json()["id"] == request["id"]  # asking twice: the same request
    assert fake_lidarr.added == []
    bell = (await owner.get("/api/notifications")).json()
    assert any(n["title"] == "1 music request waiting" for n in _items(bell))

    # The admin approves: to Lidarr, monitored and searched for; the asker hears about it.
    waiting = (await owner.get("/api/requests")).json()
    assert [(r["title"], r["user"], r["note"]) for r in waiting] == [
        ("OK Computer", "friend", "Please!")
    ]
    approved = (
        await owner.post(f"/api/requests/{request['id']}/approve", json={}, headers=CSRF)
    ).json()
    assert (approved["status"], approved["decided_by"]) == ("approved", "owner")
    assert fake_lidarr.added[0]["addOptions"] == {"searchForNewAlbum": True}
    told = _items((await friend.get("/api/notifications")).json())
    assert any(n["title"] == "Request approved: Radiohead · OK Computer" for n in told)
    assert not any(
        "waiting" in n["title"] for n in _items((await owner.get("/api/notifications")).json())
    )

    # Declined, with why; a waiting one can be taken back.
    other = (
        await friend.post("/api/requests", json=album(NEW_ALBUM, "Coming Soon"), headers=CSRF)
    ).json()
    declined = await owner.post(
        f"/api/requests/{other['id']}/decline", json={"reason": "Not out yet"}, headers=CSRF
    )
    assert (declined.json()["status"], declined.json()["reply"]) == ("declined", "Not out yet")
    assert (
        await owner.post(f"/api/requests/{other['id']}/approve", json={}, headers=CSRF)
    ).status_code == 409
    third = (
        await friend.post("/api/requests", json=album(NEW_ALBUM, "Coming Soon"), headers=CSRF)
    ).json()
    assert (await friend.delete(f"/api/requests/{third['id']}", headers=CSRF)).status_code == 204
    mine = (await friend.get("/api/requests/me")).json()
    assert [r["status"] for r in mine["requests"]] == ["declined", "approved"]
    # Only admins decide.
    assert (await friend.get("/api/requests")).status_code == 403


async def test_adding_within_limits(
    app: FastAPI, plex: FakePlex, fake_lidarr: FakeLidarr, kinds: Any
) -> None:
    owner, friend = await connected(app, plex)
    people = (await owner.get("/api/admin/music-permissions")).json()
    assert people["default"]["permission"] == "request"
    friend_id = next(p["id"] for p in people["people"] if p["username"] == "friend")
    own = {"permission": "add", "limits": {"period": "month", "albums": 1, "kinds": ["album"]}}
    assert (
        await owner.put(
            f"/api/admin/music-permissions/people/{friend_id}", json={"own": own}, headers=CSRF
        )
    ).status_code == 200

    # An album, within the limits: straight to Lidarr.
    added = (
        await friend.post("/api/requests", json=album(OK_COMPUTER, "OK Computer"), headers=CSRF)
    ).json()
    assert (added["status"], added["direct"]) == ("approved", True)
    assert len(fake_lidarr.added) == 1
    me = (await friend.get("/api/requests/me")).json()
    assert (me["permission"]["permission"], me["usage"]["albums"], me["usage"]["tracks"]) == (
        "add",
        1,
        12,
    )
    # Beyond them (one album a month, and singles aren't allowed): a request instead.
    single = (
        await friend.post("/api/requests", json=album(NEW_ALBUM, "Coming Soon"), headers=CSRF)
    ).json()
    assert (single["status"], single["direct"]) == ("waiting", False)
    assert len(fake_lidarr.added) == 1
    # Artists always wait for an admin; approved, with the albums chosen.
    artist = (
        await friend.post(
            "/api/requests", json={"kind": "artist", "mbid": MUSE, "title": "Muse"}, headers=CSRF
        )
    ).json()
    assert artist["status"] == "waiting"
    approved = await owner.post(
        f"/api/requests/{artist['id']}/approve", json={"monitor": "all"}, headers=CSRF
    )
    assert approved.json()["status"] == "approved"

    # Nothing at all: no requests.
    off = {"permission": "none", "limits": {}}
    await owner.put(
        f"/api/admin/music-permissions/people/{friend_id}", json={"own": off}, headers=CSRF
    )
    refused = await friend.post("/api/requests", json=album(NEW_ALBUM, "Coming Soon"), headers=CSRF)
    assert refused.status_code == 403
    # Back to the default.
    await owner.put(
        f"/api/admin/music-permissions/people/{friend_id}", json={"own": None}, headers=CSRF
    )
    assert (await friend.get("/api/requests/me")).json()["permission"]["permission"] == "request"


async def test_without_lidarr_admins_mark_them_done(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    asked = (
        await friend.post("/api/requests", json=album(OK_COMPUTER, "OK Computer"), headers=CSRF)
    ).json()
    assert asked["status"] == "waiting"
    done = (await owner.post(f"/api/requests/{asked['id']}/approve", json={}, headers=CSRF)).json()
    assert done["status"] == "done"


async def test_searching_musicbrainz_without_lidarr(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from plekstender import musicbrainz

    monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
    musicbrainz.clear_cache()

    def mb(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/artist"):
            return httpx.Response(
                200,
                json={
                    "artists": [
                        {"id": MUSE, "name": "Muse", "score": 100, "disambiguation": "UK rock band"}
                    ]
                },
            )
        return httpx.Response(200, json={"release-groups": [{
            "id": OK_COMPUTER, "title": "OK Computer", "primary-type": "Album",
            "first-release-date": "1997-05-21",
            "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
        }]})  # fmt: skip

    plex.router.get(url__startswith="https://musicbrainz.org/ws/2/").mock(side_effect=mb)
    owner, _ = await owner_with_library(app, plex)
    found = (await owner.get("/api/requests/search", params={"q": "ok computer"})).json()
    assert [(r["kind"], r["title"], r["artist"], r["year"], r["release_kind"]) for r in found] == [
        ("artist", "Muse", None, None, None),
        ("album", "OK Computer", "Radiohead", 1997, "album"),
    ]


def _items(bell: Any) -> list[dict[str, Any]]:
    return bell["items"] if isinstance(bell, dict) else bell


async def test_downloads_count_towards_the_gigabytes(
    app: FastAPI, plex: FakePlex, fake_lidarr: FakeLidarr, kinds: Any
) -> None:
    from plekstender.worker import check_music_request_downloads

    owner, friend = await connected(app, plex)
    own = {"permission": "add", "limits": {"period": "week", "gigabytes": 1}}
    await owner.put("/api/admin/music-permissions/default", json=own, headers=CSRF)
    added = (
        await friend.post("/api/requests", json=album(OK_COMPUTER, "OK Computer"), headers=CSRF)
    ).json()
    assert (added["status"], added["direct"]) == ("approved", True)

    # Not all its tracks yet: still approved.
    await check_music_request_downloads.func()
    assert (await friend.get("/api/requests/me")).json()["requests"][0]["status"] == "approved"
    # All of them: downloaded, with its size, and the person who added it is told.
    lidarr_album = fake_lidarr.albums[1]
    lidarr_album["statistics"] = {
        "trackFileCount": 12,
        "totalTrackCount": 12,
        "sizeOnDisk": 1_500_000_000,
    }
    await check_music_request_downloads.func()
    me = (await friend.get("/api/requests/me")).json()
    assert (me["requests"][0]["status"], me["requests"][0]["size_bytes"]) == (
        "downloaded",
        1_500_000_000,
    )
    assert me["usage"]["gigabytes"] == 1.5
    told = _items((await friend.get("/api/notifications")).json())
    assert any(n["title"] == "Downloaded: Radiohead · OK Computer" for n in told)
    # Its gigabyte this week used: the next one is a request.
    single = (
        await friend.post("/api/requests", json=album(NEW_ALBUM, "Coming Soon"), headers=CSRF)
    ).json()
    assert single["status"] == "waiting"

    # Removed from Lidarr: it won't come.
    approved = await owner.post(f"/api/requests/{single['id']}/approve", json={}, headers=CSRF)
    assert approved.json()["status"] == "approved"
    del fake_lidarr.albums[2]
    await check_music_request_downloads.func()
    mine = {r["title"]: r for r in (await friend.get("/api/requests/me")).json()["requests"]}
    assert (mine["Coming Soon"]["status"], mine["Coming Soon"]["reply"]) == (
        "failed",
        "It was removed from Lidarr.",
    )
