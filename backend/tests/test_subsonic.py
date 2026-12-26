"""The Subsonic API: a library of Humpback's own for other people's apps, signed in to
with a password made for the app."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Listen, Track, TrackAnalysis, UserItemState
from tests.fakes import CSRF, FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _keys, _library

pytestmark = pytest.mark.db


async def _full_length(sid: int) -> None:
    """The test's files last a second, and short tracks are never picked."""
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).where(Track.library_id == sid).values(duration_ms=200_000))
        await db.commit()


async def _app_password(owner: httpx.AsyncClient) -> tuple[str, str]:
    """(the name to sign in with, a password made for an app)."""
    made = await owner.post("/api/app-passwords", json={"name": "Symfonium"}, headers=CSRF)
    assert made.status_code == 201, made.text
    listed = (await owner.get("/api/app-passwords")).json()
    assert listed["available"] is True
    assert [p["name"] for p in listed["passwords"]] == ["Symfonium"]
    assert listed["passwords"][0]["password"] is None  # (shown once, when it's made)
    return listed["username"], made.json()["password"]


class Rest:
    """A Subsonic app: every call signed in to with the salted token."""

    def __init__(self, client: httpx.AsyncClient, name: str, password: str) -> None:
        self.client = client
        salt = "c19b2d"
        token = hashlib.md5((password + salt).encode(), usedforsecurity=False).hexdigest()
        self.auth: dict[str, Any] = {
            "u": name, "t": token, "s": salt, "v": "1.16.1", "c": "tests", "f": "json"
        }  # fmt: skip

    async def raw(self, method: str, **params: Any) -> httpx.Response:
        return await self.client.get(f"/rest/{method}", params={**self.auth, **params})

    async def ok(self, method: str, **params: Any) -> dict[str, Any]:
        got = (await self.raw(method, **params)).json()["subsonic-response"]
        assert got["status"] == "ok", got
        return dict(got)

    async def failed(self, method: str, **params: Any) -> dict[str, Any]:
        got = (await self.raw(method, **params)).json()["subsonic-response"]
        assert got["status"] == "failed", got
        return dict(got["error"])


async def test_signing_in_is_with_a_password_made_for_the_app(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    name, password = await _app_password(owner)
    rest = Rest(owner, name, password)

    pong = await rest.ok("ping")
    assert (pong["version"], pong["type"], pong["openSubsonic"]) == ("1.16.1", "humpback", True)
    assert (await rest.ok("ping.view"))["status"] == "ok"

    # The same, the other ways an app may sign in: the password as it is (or in hex), or
    # alone as an API key; and asked with a form instead of in the address.
    for auth in (
        {"u": name.upper(), "p": password},
        {"u": name, "p": "enc:" + password.encode().hex()},
        {"apiKey": password},
    ):
        got = await owner.get("/rest/ping", params={"f": "json", **auth})
        assert got.json()["subsonic-response"]["status"] == "ok", auth
    posted = await owner.post("/rest/ping", data={"f": "json", "apiKey": password})
    assert posted.json()["subsonic-response"]["status"] == "ok"
    info = await owner.get("/rest/tokenInfo", params={"f": "json", "apiKey": password})
    assert info.json()["subsonic-response"]["tokenInfo"] == {"username": name}

    # XML unless JSON is asked for.
    xml = await owner.get("/rest/getLicense", params={"apiKey": password})
    assert xml.headers["content-type"].startswith("application/xml")
    root = ElementTree.fromstring(xml.text)  # noqa: S314 - our own answer
    assert root.tag == "{http://subsonic.org/restapi}subsonic-response"
    assert root.attrib["status"] == "ok"
    assert root[0].tag.endswith("license") and root[0].attrib["valid"] == "true"

    # What anybody may ask; and what nobody may without signing in.
    public = await owner.get("/rest/getOpenSubsonicExtensions", params={"f": "json"})
    names = [e["name"] for e in public.json()["subsonic-response"]["openSubsonicExtensions"]]
    assert {"apiKeyAuthentication", "formPost", "sonicSimilarity"} <= set(names)

    async def error(**auth: str) -> int:
        got = await owner.get("/rest/ping", params={"f": "json", **auth})
        assert got.status_code == 200
        return int(got.json()["subsonic-response"]["error"]["code"])

    assert await error() == 10
    assert await error(u=name, p="not-it") == 40
    assert await error(u=name, t="0" * 32, s="abc") == 40
    assert await error(u="nobody", p=password) == 40
    assert await error(apiKey="not-it") == 44
    assert await error(apiKey=password, u=name) == 43
    assert (await rest.failed("getJukeboxStatus"))["code"] == 0

    # Taken away: the app is out.
    listed = (await owner.get("/api/app-passwords")).json()["passwords"]
    assert listed[0]["last_used_at"] is not None
    gone = await owner.delete(f"/api/app-passwords/{listed[0]['id']}", headers=CSRF)
    assert gone.status_code == 204
    assert (await rest.failed("ping"))["code"] == 40


async def test_the_library_is_there_to_browse_and_search(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    await _full_length(sid)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)

    index = (await rest.ok("getArtists"))["artists"]["index"]
    by_letter = {i["name"]: [a["name"] for a in i["artist"]] for i in index}
    assert by_letter["P"] == ["Portishead"] and by_letter["R"] == ["Radiohead"]
    radiohead = next(a for i in index for a in i["artist"] if a["name"] == "Radiohead")
    assert radiohead["id"].startswith("ar-") and radiohead["albumCount"] == 1
    assert (await rest.ok("getIndexes"))["indexes"]["index"] == index

    artist = (await rest.ok("getArtist", id=radiohead["id"]))["artist"]
    (album,) = artist["album"]
    assert (album["name"], album["artist"], album["songCount"]) == ("OK Computer", "Radiohead", 2)
    assert album["artistId"] == radiohead["id"]

    songs = (await rest.ok("getAlbum", id=album["id"]))["album"]["song"]
    assert [(s["track"], s["title"]) for s in songs] == [
        (2, "Paranoid Android"),
        (6, "Karma Police"),
    ]
    karma = songs[1]
    assert karma["id"] == f"tr-{keys['Karma Police']}"
    assert (karma["album"], karma["artist"], karma["albumId"]) == (
        "OK Computer", "Radiohead", album["id"]
    )  # fmt: skip
    assert (karma["suffix"], karma["contentType"], karma["isDir"]) == ("flac", "audio/flac", False)
    assert karma["duration"] >= 1 and karma["size"] > 0
    assert (await rest.ok("getSong", id=karma["id"]))["song"] == karma

    # The older, folder way.
    folder_of = (await rest.ok("getMusicDirectory", id=radiohead["id"]))["directory"]
    assert [c["title"] for c in folder_of["child"]] == ["OK Computer"]
    inside = (await rest.ok("getMusicDirectory", id=album["id"]))["directory"]
    assert [c["title"] for c in inside["child"]] == ["Paranoid Android", "Karma Police"]
    assert (await rest.ok("getMusicFolders"))["musicFolders"]["musicFolder"][0]["id"] == 1

    # A track's guest is in its artist's name.
    found = (await rest.ok("search3", query="mysterons"))["searchResult3"]
    assert [(s["title"], s["artist"]) for s in found["song"]] == [
        ("Mysterons", "Portishead feat. A Guest")
    ]
    assert found["song"][0]["displayAlbumArtist"] == "Portishead"
    both = (await rest.ok("search3", query="radiohead karma"))["searchResult3"]
    assert [s["title"] for s in both["song"]] == ["Karma Police"]
    assert [
        a["name"] for a in (await rest.ok("search2", query="dum"))["searchResult2"]["album"]
    ] == ["Dummy"]

    # Nothing typed: everything, in pages (how an app copies the library).
    everything = (await rest.ok("search3", query='""', songCount=500))["searchResult3"]
    assert len(everything["song"]) == len(keys)
    one = (await rest.ok("search3", query="", songCount=1, songOffset=1, albumCount=0))[
        "searchResult3"
    ]
    assert [s["id"] for s in one["song"]] == [everything["song"][1]["id"]]
    assert one["album"] == []

    # The lists.
    for kind in ("random", "newest", "alphabeticalByName", "alphabeticalByArtist"):
        listed = (await rest.ok("getAlbumList2", type=kind))["albumList2"]["album"]
        assert {a["name"] for a in listed} >= {"OK Computer", "Dummy"}, kind
    by_name = (await rest.ok("getAlbumList", type="alphabeticalByName", size=1))["albumList"]
    assert [a["title"] for a in by_name["album"]] == ["Dummy"]
    assert (await rest.ok("getAlbumList2", type="frequent"))["albumList2"]["album"] == []
    assert (await rest.failed("getAlbumList2", type="byMood"))["code"] == 0
    assert len((await rest.ok("getRandomSongs", size=2))["randomSongs"]["song"]) == 2
    assert isinstance((await rest.ok("getGenres"))["genres"]["genre"], list)
    top = (await rest.ok("getTopSongs", artist="radiohead"))["topSongs"]["song"]
    assert {s["title"] for s in top} == {"Paranoid Android", "Karma Police"}

    # Ids that aren't anything here.
    assert (await rest.failed("getAlbum", id=radiohead["id"]))["code"] == 70
    assert (await rest.failed("getSong", id="tr-999999999"))["code"] == 70
    assert (await rest.failed("getSong"))["code"] == 10

    # In XML a list is the element repeated, and what's missing isn't there.
    xml = await owner.get("/rest/getAlbum", params={**rest.auth, "f": "xml", "id": album["id"]})
    ns = "{http://subsonic.org/restapi}"
    root = ElementTree.fromstring(xml.text)  # noqa: S314 - our own answer
    element = root.find(f"{ns}album")
    assert element is not None and element.attrib["name"] == "OK Computer"
    assert [s.attrib["title"] for s in element.findall(f"{ns}song")] == [
        "Paranoid Android",
        "Karma Police",
    ]
    assert "starred" not in element.attrib


async def test_it_plays_rates_and_counts(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)
    karma = f"tr-{keys['Karma Police']}"
    file = folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac"

    whole = await rest.raw("stream", id=karma)
    assert whole.status_code == 200, whole.text
    assert whole.content == file.read_bytes()
    assert whole.headers["content-type"] == "audio/flac"
    part = await owner.get(
        "/rest/stream.view", params={**rest.auth, "id": karma}, headers={"Range": "bytes=0-99"}
    )
    assert (part.status_code, part.content) == (206, file.read_bytes()[:100])
    assert (await rest.raw("download", id=karma, maxBitRate=96)).content == file.read_bytes()
    # A bitrate the file is over: converted (AAC).
    lower = await rest.raw("stream", id=karma, maxBitRate=64)
    assert lower.status_code == 200, lower.text
    assert lower.headers["content-type"] == "audio/mp4"
    assert (await rest.raw("stream", id=karma, maxBitRate=64, format="raw")).content == (
        file.read_bytes()
    )
    assert (await rest.failed("stream", id="tr-999999999"))["code"] == 70
    assert (await rest.failed("getCoverArt", id=karma))["code"] == 70  # (no picture in it)

    async def rating(title: str) -> float | None:
        async with get_sessionmaker()() as db:
            found: float | None = await db.scalar(
                select(UserItemState.user_rating).where(
                    UserItemState.library_id == sid, UserItemState.item_key == keys[title]
                )
            )
            return found

    # Ratings are half Humpback's; a star is five stars.
    await rest.ok("setRating", id=karma, rating=4)
    assert await rating("Karma Police") == 8.0
    song = (await rest.ok("getSong", id=karma))["song"]
    assert song["userRating"] == 4 and "starred" not in song
    await rest.ok("unstar", id=karma)  # (not a star: it stays)
    assert await rating("Karma Police") == 8.0
    await rest.ok("star", id=karma)
    assert await rating("Karma Police") == 10.0
    song = (await rest.ok("getSong", id=karma))["song"]
    assert song["userRating"] == 5 and song["starred"]
    starred = (await rest.ok("getStarred2"))["starred2"]
    assert [s["id"] for s in starred["song"]] == [karma] and starred["album"] == []
    await rest.ok("unstar", id=karma)
    assert await rating("Karma Police") is None
    await rest.ok("setRating", id=karma, rating=3)
    await rest.ok("setRating", id=karma, rating=0)
    assert await rating("Karma Police") is None

    # Rating with likes (a like at four stars): a star saves a like, and any like is a star.
    prefs = (await owner.get("/api/auth/me")).json()["preferences"]
    thumbs = {**prefs, "ratings": {"scale": "thumbs", "like": 8}}
    assert (await owner.put("/api/auth/me/preferences", json=thumbs, headers=CSRF)).is_success
    await rest.ok("star", id=karma)
    assert await rating("Karma Police") == 8.0
    await rest.ok("setRating", id=karma, rating=3)  # (three stars: a like too)
    assert (await rest.ok("getSong", id=karma))["song"]["starred"]
    starred = (await rest.ok("getStarred2"))["starred2"]
    assert [s["id"] for s in starred["song"]] == [karma]
    await rest.ok("setRating", id=karma, rating=1)  # (a dislike: no star)
    assert "starred" not in (await rest.ok("getSong", id=karma))["song"]
    await rest.ok("star", id=karma)
    await rest.ok("unstar", id=karma)
    assert await rating("Karma Police") is None
    await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)

    # A play the app counted: in the history, once however often it's told.
    at = 1_780_000_000_000
    await rest.ok("scrobble", id=karma, submission="false")
    for _ in range(2):
        await rest.ok("scrobble", id=karma, time=at)
    async with get_sessionmaker()() as db:
        plays = list(
            await db.scalars(select(Listen).where(Listen.item_key == keys["Karma Police"]))
        )
    assert [(p.source, p.track_name, int(p.listened_at.timestamp())) for p in plays] == [
        ("own", "Karma Police", at // 1000)
    ]
    assert [(p.client, p.network) for p in plays] == [("tests", "lan")]  # (the app's name)
    assert (await rest.ok("getSong", id=karma))["song"]["playCount"] == 1
    recent = (await rest.ok("getAlbumList2", type="recent"))["albumList2"]["album"]
    assert [a["name"] for a in recent] == ["OK Computer"]


async def test_playlists_are_each_persons_own(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)
    karma, glory, android = (
        f"tr-{keys[t]}" for t in ("Karma Police", "Glory Box", "Paranoid Android")
    )

    made = await rest.raw("createPlaylist", name="Late", songId=[karma, glory])
    playlist = made.json()["subsonic-response"]["playlist"]
    assert playlist["id"].startswith("pl-") and playlist["songCount"] == 2
    assert [e["id"] for e in playlist["entry"]] == [karma, glory]
    listed = (await rest.ok("getPlaylists"))["playlists"]["playlist"]
    assert [(p["name"], p["songCount"]) for p in listed] == [("Late", 2)]

    await rest.ok(
        "updatePlaylist",
        playlistId=playlist["id"],
        name="Later",
        comment="For the small hours",
        songIndexToRemove=0,
        songIdToAdd=android,
    )
    now = (await rest.ok("getPlaylist", id=playlist["id"]))["playlist"]
    assert (now["name"], now["comment"]) == ("Later", "For the small hours")
    assert [e["id"] for e in now["entry"]] == [glory, android]

    # With its id, createPlaylist puts these in place of what it had.
    await rest.raw("createPlaylist", playlistId=playlist["id"], songId=[karma])
    again = (await rest.ok("getPlaylist", id=playlist["id"]))["playlist"]
    assert [e["id"] for e in again["entry"]] == [karma]

    await rest.ok("deletePlaylist", id=playlist["id"])
    assert (await rest.ok("getPlaylists"))["playlists"].get("playlist", []) == []
    assert (await rest.failed("getPlaylist", id=playlist["id"]))["code"] == 70


async def test_the_play_queue_carries_on_from_one_device_to_another(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    import datetime as dt

    from humpback.db.models import OwnQueue, User

    owner, _, sid = await _library(app, plex, folder)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)
    karma, glory, android = (
        f"tr-{keys[t]}" for t in ("Karma Police", "Glory Box", "Paranoid Android")
    )
    assert "playQueue" not in await rest.ok("getPlayQueue")  # (nothing saved yet)

    await rest.ok("savePlayQueue", id=[karma, glory, karma], current=glory, position=81_000)
    queue = (await rest.ok("getPlayQueue"))["playQueue"]
    assert [e["id"] for e in queue["entry"]] == [karma, glory, karma]
    assert (queue["current"], queue["position"], queue["changedBy"]) == (glory, 81_000, "tests")
    by_index = (await rest.ok("getPlayQueueByIndex"))["playQueueByIndex"]
    assert (by_index["currentIndex"], by_index["position"]) == (1, 81_000)
    await rest.ok("savePlayQueueByIndex", id=[karma, glory, karma], currentIndex=2, position=5)
    assert (await rest.ok("getPlayQueueByIndex"))["playQueueByIndex"]["currentIndex"] == 2
    assert (await rest.failed("savePlayQueueByIndex", id=[karma], currentIndex=3))["code"] == 10

    # Played on in Humpback's own player since: that's the one to carry on with.
    async with get_sessionmaker()() as db:
        owner_id = await db.scalar(select(User.id).limit(1))
        assert owner_id is not None
        db.add(
            OwnQueue(
                library_id=sid,
                user_id=owner_id,
                items=[[1, keys["Paranoid Android"]], [2, keys["Karma Police"]]],
                selected_item_id=2,
                playing={"item": 2, "track": keys["Karma Police"], "at_ms": 12_000},
                used_at=dt.datetime.now(dt.UTC) + dt.timedelta(minutes=1),
            )
        )
        await db.commit()
    queue = (await rest.ok("getPlayQueue"))["playQueue"]
    assert [e["id"] for e in queue["entry"]] == [android, karma]
    assert (queue["current"], queue["position"], queue["changedBy"]) == (karma, 12_000, "Humpback")


async def test_bookmarks(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    rest = Rest(owner, *await _app_password(owner))
    glory = f"tr-{(await _keys(sid))['Glory Box']}"
    assert (await rest.ok("getBookmarks"))["bookmarks"].get("bookmark", []) == []
    await rest.ok("createBookmark", id=glory, position=95_000, comment="The drop")
    await rest.ok("createBookmark", id=glory, position=120_000)  # (one a track)
    marks = (await rest.ok("getBookmarks"))["bookmarks"]["bookmark"]
    assert [(m["entry"]["id"], m["position"], m.get("comment")) for m in marks] == [
        (glory, 120_000, None)
    ]
    assert (await rest.failed("createBookmark", id="tr-999999", position=1))["code"] == 70
    await rest.ok("deleteBookmark", id=glory)
    assert (await rest.ok("getBookmarks"))["bookmarks"].get("bookmark", []) == []


async def test_shares_are_humpbacks_public_links(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    from humpback import origins

    owner, _, sid = await _library(app, plex, folder)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)
    glory = f"tr-{keys['Glory Box']}"
    assert (await rest.failed("getShares"))["code"] == 50  # (public links are off)
    origins.add("https://music.example.org")
    try:
        on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000}
        assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 200
        made = (await rest.ok("createShare", id=glory, expires=4_102_444_800_000))["shares"]
        share = made["share"][0]
        assert share["url"].startswith("https://music.example.org/s/")
        assert share["description"] == "Glory Box" and share["expires"].startswith("2100-01-01")
        assert [e["id"] for e in share["entry"]] == [glory]
        # The same link in Humpback's own list, and the other way round.
        assert [s["title"] for s in (await owner.get("/api/shares")).json()] == ["Glory Box"]
        listed = (await rest.ok("getShares"))["shares"]["share"]
        assert [s["id"] for s in listed] == [share["id"]]
        assert (await rest.failed("createShare", id=[glory, glory]))["code"] == 0
        await rest.ok("updateShare", id=share["id"], expires=0)
        assert "expires" not in (await rest.ok("getShares"))["shares"]["share"][0]
        await rest.ok("deleteShare", id=share["id"])
        assert (await rest.ok("getShares"))["shares"].get("share", []) == []
        assert (await owner.get("/api/shares")).json() == []
    finally:
        origins.forget()


async def test_without_a_music_folder_theres_nothing_for_other_apps(
    app: FastAPI, plex: FakePlex
) -> None:
    from tests.test_sync import owner_with_library

    owner, _ = await owner_with_library(app, plex)
    assert (await owner.get("/api/app-passwords")).json()["available"] is False
    made = await owner.post("/api/app-passwords", json={"name": "An app"}, headers=CSRF)
    got = await owner.get("/rest/ping", params={"f": "json", "apiKey": made.json()["password"]})
    error = got.json()["subsonic-response"]["error"]
    assert error["code"] == 0 and "music folder" in error["message"]


async def test_what_sounds_alike_and_the_way_between(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    await _full_length(sid)
    rest = Rest(owner, *await _app_password(owner))
    keys = await _keys(sid)
    android, karma, glory = (
        f"tr-{keys[t]}" for t in ("Paranoid Android", "Karma Police", "Glory Box")
    )
    # Nothing analysed: nothing sounds like anything, and there's no way between.
    assert (await rest.ok("getSimilarSongs2", id=android))["similarSongs2"].get("song", []) == []
    assert (await rest.ok("getSonicSimilarTracks", id=android)).get("sonicMatch", []) == []
    assert (await rest.failed("findSonicPath", startSongId=android, endSongId=glory))["code"] == 70

    # The analysis's numbers, as it keeps them: Karma Police sounds much like Paranoid
    # Android, Mysterons is between that and Glory Box, and the demo is like none of them.
    sounds = {
        "Paranoid Android": [1.0, 0.0, 0.0, 0.0],
        "Karma Police": [0.9, 0.3, 0.0, 0.0],
        "Mysterons": [0.7, 0.7, 0.1, 0.0],
        "Glory Box": [0.0, 1.0, 0.0, 0.0],
        "A demo": [0.0, 0.0, -1.0, 1.0],
    }
    titles = [t for t in sorted(sounds) if t in keys]
    where = get_settings().data_dir / "sonic"
    where.mkdir(parents=True, exist_ok=True)
    name = f"test-{sid}-{folder.parent.name}"
    np.save(where / f"effnet_track-{name}.npy", np.array([sounds[t] for t in titles], dtype="<f2"))
    (where / f"effnet_track-{name}.json").write_text(json.dumps(titles))
    (where / "current.json").write_text(
        json.dumps({"stamp": 1.0, "name": name, "kinds": {"effnet_track": len(titles)}})
    )
    async with get_sessionmaker()() as db:
        for title in titles:
            db.add(TrackAnalysis(library_id=sid, item_key=keys[title], audio_id=title))
        await db.commit()

    alike = (await rest.ok("getSonicSimilarTracks", id=android, count=2))["sonicMatch"]
    assert [m["entry"]["title"] for m in alike] == ["Karma Police", "Mysterons"]
    assert alike[0]["similarity"] > alike[1]["similarity"] > 0.5
    similar = (await rest.ok("getSimilarSongs2", id=android, count=1))["similarSongs2"]["song"]
    assert [s["id"] for s in similar] == [karma]
    # From an album: from one of its tracks.
    album = (await rest.ok("getSong", id=glory))["song"]["albumId"]
    assert (await rest.ok("getSimilarSongs", id=album))["similarSongs"]["song"]

    # The way from one to the other: the two at its ends, each track with how much it
    # sounds like the first. (Nothing from the two's own albums is on the way.)
    path = (await rest.ok("findSonicPath", startSongId=android, endSongId=glory))["sonicMatch"]
    assert (path[0]["entry"]["id"], path[-1]["entry"]["id"]) == (android, glory)
    assert (path[0]["similarity"], path[-1]["similarity"]) == (1.0, 0.0)
    two = await rest.ok("findSonicPath", startSongId=android, endSongId=glory, count=2)
    assert [m["entry"]["id"] for m in two["sonicMatch"]] == [android, glory]
