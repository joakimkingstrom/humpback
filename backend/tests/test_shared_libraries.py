"""Libraries shared between paired servers: the app sharing its own with a person at
"Away" (the catalogue, links to play with, the day's allowance, taking it back), and the
app's people having Away's library as part of their own (offers, the copy of the catalogue,
doubles, who sees it, playing straight from Away)."""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update

from humpback import sonic_file
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import ItemTag, Notification, Peer, PeerGrant, Tag, Track, TrackAnalysis
from humpback.federation import analysis, serving, shared, signing, totals
from humpback.federation.signing import key_id
from humpback.player.own_ears import OwnEars
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import signed_in
from tests.test_federation import URL, Away
from tests.test_files import picture_bytes
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import PLAYER, _keys, _library
from tests.test_sonic_file import SCHEMA

pytestmark = pytest.mark.db
MINE = "/api/shared-libraries"
RADIOHEAD = "mb:a74b1b7f-71a5-4011-9441-d0b5e4122711"
OK_COMPUTER = "mb:22222222-2222-4222-8222-222222222222"
KARMA_POLICE = "mb:33333333-3333-4333-8333-333333333333"
COVER = "c" * 40


async def _pair(owner: httpx.AsyncClient, plex: FakePlex) -> tuple[Away, int]:
    away = Away(owner, plex)
    made = await owner.post(f"{URL}/invites", json={"note": "For Away"}, headers=CSRF)
    assert (await away.pair_with(made.json()["link"])).status_code == 200
    (peer,) = (await owner.get(URL)).json()["peers"]
    return away, peer["id"]


async def _get(away: Away, path: str, query: str = "", person: str | None = None) -> httpx.Response:
    assert away.home is not None
    headers = signing.sign(
        away.private,
        away.id,
        method="GET",
        path=path,
        query=query,
        to=key_id(away.home),
        person=person,
    )
    return await away.client.get(f"{path}?{query}" if query else path, headers=headers)


# --- the app shares its library -------------------------------------------------------------


async def test_who_is_there_is_shown_only_when_allowed_and_names_are_checked(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    plex.router.post(f"{away.address}/federation/shares/changed").mock(side_effect=away._signed)
    pairing = f"{URL}/pairings/{peer}"

    # Asked here: the names are shown to it only once an admin says so ...
    assert (await _get(away, "/federation/people")).status_code == 403
    assert (await owner.get(URL)).json()["peers"][0]["shows_people"] is False
    changed = await owner.patch(pairing, json={"shows_people": True}, headers=CSRF)
    assert changed.status_code == 200 and changed.json()["shows_people"] is True
    assert (await _get(away, "/federation/people")).json() == {"people": ["owner"]}
    # ... and whether a name is here it may always ask (case aside).
    assert (await _get(away, "/federation/people/known", "name=OWNER")).json() == {"known": True}
    assert (await _get(away, "/federation/people/known", "name=nobody")).json() == {"known": False}

    # Asked of it: its names, when it shows them.
    assert (await owner.get(f"{pairing}/people")).json() == {"listed": False, "people": []}
    away.shows = True
    assert (await owner.get(f"{pairing}/people")).json() == {
        "listed": True,
        "people": ["anna", "Bob", "carl"],
    }
    # A name nobody has there isn't shared with.
    typo = await owner.post(f"{pairing}/grants", json={"person": "ana"}, headers=CSRF)
    assert typo.status_code == 422 and typo.json()["detail"] == "No one at Away signs in as ana."
    made = await owner.post(f"{pairing}/grants", json={"person": "BOB"}, headers=CSRF)
    assert made.status_code == 201 and made.json()["person"] == "BOB"


async def test_a_library_is_shared_with_a_named_person(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    told = plex.router.post(f"{away.address}/federation/shares/changed").mock(
        side_effect=away._signed
    )
    grants = f"{URL}/pairings/{peer}/grants"

    # Nothing is shared by pairing alone.
    said = (await _get(away, "/federation/shares")).json()
    assert said["people"] == [] and said["library"]["tracks"] == 5
    refused = await _get(away, "/federation/catalogue", "kind=track", "anna")
    assert refused.status_code == 403

    made = await owner.post(grants, json={"person": "Anna"}, headers=CSRF)
    assert made.status_code == 201, made.text
    assert told.call_count == 1  # (Away is told, so Anna sees it at once)
    again = await owner.post(grants, json={"person": "anna"}, headers=CSRF)
    assert again.json()["id"] == made.json()["id"]  # (the same person, however it's typed)
    mine = (await owner.get(URL)).json()
    assert (mine["shared_with"], mine["most_people"], mine["has_library"]) == (1, 10, True)
    # Everyone it's shared with, at every paired server (for Users & access).
    (everyone,) = (await owner.get(f"{URL}/grants")).json()
    assert (everyone["person"], everyone["server"], everyone["peer_id"]) == ("Anna", "Away", peer)
    said = (await _get(away, "/federation/shares")).json()
    assert said["people"] == ["Anna"]
    version = said["library"]["version"]

    # The catalogue, for her only: each item with the identity it has here.
    for nobody in (None, "bob"):
        refused = await _get(away, "/federation/catalogue", "kind=artist", nobody)
        assert refused.status_code == 403
    artists = (await _get(away, "/federation/catalogue", "kind=artist", "anna")).json()["items"]
    assert {a["title"]: a["identity"] for a in artists}["Radiohead"] == RADIOHEAD
    assert [a["genres"] for a in artists if a["title"] == "Portishead"] == [["Trip Hop"]]
    # An artist with more genres than the other server takes (Various Artists can have
    # hundreds): given with the most it takes.
    async with get_sessionmaker()() as db:
        portishead = next(a["key"] for a in artists if a["title"] == "Portishead")
        library_id = await db.scalar(select(Track.library_id).limit(1))
        assert library_id is not None
        for n in range(60):
            tag = Tag(library_id=library_id, kind="genre", name=f"Genre {n:02}")
            db.add(tag)
            await db.flush()
            db.add(ItemTag(library_id=library_id, item_key=portishead, tag_id=tag.id))
        await db.commit()
    artists = (await _get(away, "/federation/catalogue", "kind=artist", "anna")).json()["items"]
    (many,) = [a["genres"] for a in artists if a["title"] == "Portishead"]
    assert len(many) == serving.MOST_GENRES
    albums = (await _get(away, "/federation/catalogue", "kind=album", "anna")).json()["items"]
    ok = next(a for a in albums if a["title"] == "OK Computer")
    assert ok["identity"] == OK_COMPUTER
    assert ok["artist"] == next(a["key"] for a in artists if a["title"] == "Radiohead")
    tracks = (await _get(away, "/federation/catalogue", "kind=track", "anna")).json()["items"]
    assert len(tracks) == 5
    karma = next(t for t in tracks if t["title"] == "Karma Police")
    assert (karma["identity"], karma["album"], karma["suffix"]) == (KARMA_POLICE, ok["key"], "flac")
    assert "file_path" not in karma and "part_key" not in karma
    # In pages, by key.
    after = sorted(t["key"] for t in tracks)[2]
    rest = await _get(away, "/federation/catalogue", f"kind=track&after={after}", "anna")
    assert len(rest.json()["items"]) == 2

    # A link to play one track with: asked for on her behalf, opened by her own app.
    for nobody in (None, "bob"):
        no = await away.ask("POST", "/federation/stream", {"track": karma["key"]}, person=nobody)
        assert no.status_code == 403
    unknown = await away.ask("POST", "/federation/stream", {"track": 999_999}, person="anna")
    assert unknown.status_code == 404
    got = await away.ask("POST", "/federation/stream", {"track": karma["key"]}, person="anna")
    assert got.status_code == 200, got.text
    token = got.json()["token"]
    file = folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac"
    anyone = client_for(app)  # (no session: the link is what lets her app in)
    whole = await anyone.get(f"/federation/play/{token}")
    assert whole.status_code == 200, whole.text
    assert whole.content == file.read_bytes()
    assert whole.headers["access-control-allow-origin"] == "*"
    part = await anyone.get(f"/federation/play/{token}", headers={"Range": "bytes=0-99"})
    assert (part.status_code, part.content) == (206, file.read_bytes()[:100])
    # A link altered, or for another track, is no link.
    head = token.split(".")[0]
    assert (await anyone.get(f"/federation/play/{head}.{'0' * 64}")).status_code == 403
    other = serving.link_token(get_settings(), made.json()["id"], 999_999, None)
    assert (await anyone.get(f"/federation/play/{other}")).status_code == 404
    late = serving.link_token(get_settings(), made.json()["id"], karma["key"], None, now=0)
    assert (await anyone.get(f"/federation/play/{late}")).status_code == 403

    # What she's been sent is counted, and seen by the admin here.
    (hers,) = (await owner.get(grants)).json()
    size = file.stat().st_size
    # (The whole file once, and a hundred bytes of it: one track started.)
    assert (hers["bytes_today"], hers["bytes_sent"]) == (size + 100, size + 100)
    assert hers["tracks_sent"] == 1
    assert hers["last_used_at"] is not None

    # Past the day's allowance: no more today.
    less = await owner.patch(f"{URL}/pairings/{peer}", json={"stream_mb_per_day": 0}, headers=CSRF)
    assert (less.json()["stream_mb_per_day"], less.json()["requests_per_hour"]) == (0, 600)
    assert (await anyone.get(f"/federation/play/{token}")).status_code == 429
    no = await away.ask("POST", "/federation/stream", {"track": karma["key"]}, person="anna")
    assert no.status_code == 429
    await owner.patch(f"{URL}/pairings/{peer}", json={"stream_mb_per_day": 2000}, headers=CSRF)
    assert (await anyone.get(f"/federation/play/{token}")).status_code == 200

    # Nothing has changed in the library: the same version. A scan that changes it: another.
    assert (await _get(away, "/federation/shares")).json()["library"]["version"] == version

    # Taken back: at once, the link she already has included.
    gone = await owner.delete(f"{grants}/{hers['id']}", headers=CSRF)
    assert gone.status_code == 204 and told.call_count == 3
    assert (await anyone.get(f"/federation/play/{token}")).status_code == 403
    assert (await _get(away, "/federation/shares")).json()["people"] == []
    refused = await _get(away, "/federation/catalogue", "kind=track", "anna")
    assert refused.status_code == 403


async def test_a_library_is_shared_with_ten_people_at_most(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    plex.router.post(f"{away.address}/federation/shares/changed").mock(side_effect=away._signed)
    away.people = [f"friend{n}" for n in range(11)]
    grants = f"{URL}/pairings/{peer}/grants"
    for n in range(10):
        made = await owner.post(grants, json={"person": f"friend{n}"}, headers=CSRF)
        assert made.status_code == 201
    one_more = await owner.post(grants, json={"person": "friend10"}, headers=CSRF)
    assert one_more.status_code == 409 and "10 people" in one_more.json()["detail"]
    # (Someone it's already shared with isn't one more.)
    assert (await owner.post(grants, json={"person": "friend3"}, headers=CSRF)).status_code == 201


def test_only_a_few_tracks_are_sent_to_one_person_at_once() -> None:
    serving._sending.clear()
    assert all(serving.begin(7, track) for track in (1, 2, 3, 4))
    assert serving.begin(7, 1)  # (a track already being sent: another range of it)
    assert not serving.begin(7, 5)
    assert serving.begin(8, 5)  # (someone else's)
    serving.end(7, 2)
    assert serving.begin(7, 5)
    serving._sending.clear()


# --- the app's people have Away's library ---------------------------------------------------


class Library:
    """Away's library, as it tells the app of it."""

    def __init__(self, away: Away, plex: FakePlex) -> None:
        self.away = away
        self.people = ["owner"]
        self.version = "v1"
        self.catalogues = 0
        self.links: list[tuple[str | None, Any]] = []
        self.artists = [
            {"key": 10, "identity": RADIOHEAD, "title": "Radiohead", "genres": ["Rock"]},
            {"key": 11, "identity": "name:bjork", "title": "Björk", "picture": COVER,
             "genres": ["Art Pop"]},
        ]  # fmt: skip
        self.albums = [
            {"key": 20, "identity": OK_COMPUTER, "title": "OK Computer", "artist": 10,
             "year": 1997},
            {"key": 21, "identity": "mb:kid-a", "title": "Kid A", "artist": 10, "year": 2000,
             "tracks": 1, "genres": ["Electronic"]},
            {"key": 22, "identity": "name:bjork|debut|1993", "title": "Debut", "artist": 11,
             "year": 1993, "tracks": 1, "picture": COVER},
        ]  # fmt: skip
        self.tracks = [
            # One the app has itself, one it lacks on an album it has, and two new to it.
            {"key": 30, "identity": KARMA_POLICE, "title": "Karma Police", "album": 20,
             "artist": 10, "number": 6, "suffix": "flac"},
            {"key": 31, "identity": "mb:airbag", "title": "Airbag", "album": 20, "artist": 10,
             "number": 1, "duration_ms": 284_000, "suffix": "flac"},
            {"key": 32, "identity": "mb:everything", "title": "Everything in Its Right Place",
             "album": 21, "artist": 10, "number": 1, "suffix": "mp3"},
            {"key": 33, "identity": "mb:human", "title": "Human Behaviour", "album": 22,
             "artist": 11, "number": 1, "suffix": "flac"},
        ]  # fmt: skip
        at = away.address
        plex.router.get(f"{at}/federation/shares").mock(side_effect=self._shares)
        plex.router.get(url__startswith=f"{at}/federation/catalogue").mock(side_effect=self._page)
        plex.router.post(f"{at}/federation/stream").mock(side_effect=self._link)
        plex.router.get(f"{at}/federation/picture/{COVER}").mock(side_effect=self._picture)
        # (Nothing of its is analysed, unless a test says so: `_with_analysis`.)
        plex.router.get(url__startswith=f"{at}/federation/analysis").mock(
            return_value=httpx.Response(200, json={"version": 0, "items": []})
        )

    def _shares(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        library = {"name": "Away's music", "version": self.version, "artists": len(self.artists),
                   "albums": len(self.albums), "tracks": len(self.tracks)}  # fmt: skip
        return httpx.Response(200, json={"library": library, "people": self.people})

    def _page(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        person = request.headers["humpback-on-behalf-of"]
        if person not in self.people:
            return httpx.Response(403, json={"detail": "The library isn't shared with them"})
        self.catalogues += 1
        kind, after = request.url.params["kind"], int(request.url.params["after"])
        items = {"artist": self.artists, "album": self.albums, "track": self.tracks}[kind]
        # (Two to a page: the app has to ask on.)
        return httpx.Response(200, json={"items": [i for i in items if i["key"] > after][:2]})

    def _link(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        self.links.append(
            (request.headers.get("humpback-on-behalf-of"), json.loads(request.content))
        )
        return httpx.Response(200, json={"token": f"abc{len(self.links)}.{'f' * 64}"})

    def _picture(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        return httpx.Response(200, content=picture_bytes(400, 400, "JPEG", "red"))

    async def changed(self) -> None:
        """Tell the app who it's shared with has changed, as Away does."""
        assert (await self.away.ask("POST", "/federation/shares/changed")).status_code == 204


async def _job(peer: int, always: bool = False) -> None:
    from humpback.worker import refresh_shared_library

    await refresh_shared_library.func(peer_id=peer, always=always)


async def _titles(client: httpx.AsyncClient, sid: int, what: str, **params: Any) -> list[str]:
    got = await client.get(f"/api/libraries/{sid}/library/{what}", params={"limit": 200, **params})
    assert got.status_code == 200, got.text
    return sorted(item["title"] for item in got.json()["items"])


async def test_a_friends_library_becomes_part_of_ones_own(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    friend = await signed_in(app, "friend", admin=owner)
    theirs = next(
        s["id"] for s in (await friend.get("/api/libraries")).json() if s["kind"] == "own"
    )
    away, peer = await _pair(owner, plex)
    library = Library(away, plex)
    shared.forget_links()

    # Away shares its library with "owner": told, the app asks, and the offer is theirs alone.
    assert (await owner.get(MINE)).json() == {"libraries": [], "most": 10}
    await library.changed()
    (offer,) = (await owner.get(MINE)).json()["libraries"]
    assert (offer["server"], offer["name"], offer["accepted"]) == ("Away", "Away's music", False)
    assert (await friend.get(MINE)).json()["libraries"] == []
    # ...and a notification tells them, to add it from the bell (theirs alone, too).
    (told,) = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["offer"]]
    assert told["offer"] == offer["id"] and told["level"] == "info"
    assert told["title"] == "Away shares a library with you"
    assert told["detail"].startswith("Away's music. Add it")
    assert not [n for n in (await friend.get("/api/notifications")).json()["items"] if n["offer"]]
    assert (await friend.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)).status_code == 404
    before = await _titles(owner, mine, "artists")
    assert "Björk" not in before

    # Accepted: the catalogue is fetched, and Away's music is among the owner's.
    took = await owner.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)
    assert took.status_code == 200, took.text
    # (Taken: the notification's gone, and asking again doesn't bring it back.)
    await library.changed()
    assert not [n for n in (await owner.get("/api/notifications")).json()["items"] if n["offer"]]
    await _job(peer)
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert (has["accepted"], has["artists"], has["albums"], has["tracks"]) == (True, 2, 3, 4)
    assert has["doubles"] == 1 and has["synced_at"] and has["problem"] is None
    # How quickly Away answers is kept; when that's been slow lately, the library says so.
    assert has["slow"] is False
    async with get_sessionmaker()() as db:
        there = await db.get(Peer, peer)
        assert there is not None and there.reply_ms is not None
        quick, there.reply_ms = there.reply_ms, 4000
        await db.commit()
    assert (await owner.get(MINE)).json()["libraries"][0]["slow"] is True
    # Meanwhile stations and DJs leave out the tracks only Away has (not one we have too).
    async with get_sessionmaker()() as db:
        slow = await shared.slow_tracks(db, sid)
        titles = set(
            await db.scalars(
                select(Track.title).where(Track.library_id == sid, Track.item_key.in_(slow))
            )
        )
    assert {"Airbag", "Human Behaviour"} <= titles and "Karma Police" not in titles
    async with get_sessionmaker()() as db:
        there = await db.get(Peer, peer)
        assert there is not None
        there.reply_ms = quick
        await db.commit()
    assert await _titles(owner, mine, "artists") == sorted([*before, "Björk"])
    albums = await _titles(owner, mine, "albums")
    assert {"Kid A", "Debut", "OK Computer", "Dummy"} <= set(albums)
    assert albums.count("OK Computer") == 1  # (the album both have is one album)
    tracks = await _titles(owner, mine, "tracks")
    assert {"Airbag", "Everything in Its Right Place", "Human Behaviour"} <= set(tracks)
    assert tracks.count("Karma Police") == 1
    servers = {s["id"]: s for s in (await owner.get("/api/libraries")).json()}
    assert servers[mine]["music_section_keys"] == ["1", "shared"]
    assert servers[mine]["shared"] == "all"
    # "Only mine": Away's music is left out (still accepted, and kept so when the catalogue
    # is read again), until it's switched back.
    only = await owner.put(f"/api/libraries/{mine}/shared", json={"shown": False}, headers=CSRF)
    assert only.status_code == 200, only.text
    assert only.json()["shared"] == "mine" and only.json()["music_section_keys"] == ["1"]
    assert await _titles(owner, mine, "artists") == before
    await _job(peer, always=True)
    assert await _titles(owner, mine, "artists") == before
    assert (await owner.get(MINE)).json()["libraries"][0]["accepted"] is True
    back = await owner.put(f"/api/libraries/{mine}/shared", json={"shown": True}, headers=CSRF)
    assert back.json()["shared"] == "all"
    assert await _titles(owner, mine, "artists") == sorted([*before, "Björk"])
    # Away's library on its own: only what Away has (the album both have among it).
    assert has["peer_id"] == peer
    alone = await owner.put(
        f"/api/libraries/{mine}/shared", json={"shown": True, "friend": peer}, headers=CSRF
    )
    assert (alone.json()["shared"], alone.json()["shared_friend"]) == ("all", peer)
    assert "Björk" in await _titles(owner, mine, "artists")
    away_albums = await _titles(owner, mine, "albums")
    assert {"Kid A", "Debut", "OK Computer"} <= set(away_albums) and "Dummy" not in away_albums
    stranger = await owner.put(
        f"/api/libraries/{mine}/shared", json={"shown": True, "friend": peer + 99}, headers=CSRF
    )
    assert stranger.status_code == 404
    everything = await owner.put(
        f"/api/libraries/{mine}/shared", json={"shown": True}, headers=CSRF
    )
    assert everything.json()["shared_friend"] is None
    assert "Dummy" in await _titles(owner, mine, "albums")

    # My library has none of Away's music in it, also once the catalogue is read again;
    # everything again is a switch away.
    made = await owner.put(
        f"/api/libraries/{mine}/my-library", json={"rule": {"way": "everything"}}, headers=CSRF
    )
    assert made.status_code == 200 and made.json()["on"] is True, made.text
    assert await _titles(owner, mine, "artists") == before
    await _job(peer, always=True)
    assert await _titles(owner, mine, "artists") == before
    [now] = [s for s in (await owner.get("/api/libraries")).json() if s["id"] == mine]
    assert (now["shared"], now["my_library_on"]) == ("mine", True)
    all_of_it = await owner.put(f"/api/libraries/{mine}/shared", json={"shown": True}, headers=CSRF)
    assert (all_of_it.json()["shared"], all_of_it.json()["my_library_on"]) == ("all", False)
    assert "Björk" in await _titles(owner, mine, "artists")

    # The header's search: only one's own music to start with; friends' when asked, or
    # when the person prefers it.
    async def searched(**params: Any) -> list[str]:
        got = await owner.get(
            f"/api/libraries/{mine}/library/search", params={"q": "Björk", **params}
        )
        assert got.status_code == 200, got.text
        return [a["title"] for a in got.json()["artists"]]

    assert await searched() == []
    assert await searched(shared=True) == ["Björk"]
    prefs = (await owner.get("/api/auth/me")).json()["preferences"]
    await owner.put("/api/auth/me/preferences", json={**prefs, "search_shared": True}, headers=CSRF)
    assert await searched() == ["Björk"]
    assert await searched(shared=False) == []
    # Not the friend's: it wasn't shared with them.
    nothing = await friend.put(
        f"/api/libraries/{theirs}/shared", json={"shown": False}, headers=CSRF
    )
    assert nothing.status_code == 409
    assert (
        next(s for s in (await friend.get("/api/libraries")).json() if s["id"] == theirs)["shared"]
        == "none"
    )
    assert await _titles(friend, theirs, "artists") == before
    assert "Airbag" not in await _titles(friend, theirs, "tracks")

    # A track both have plays from here; one only Away has, straight from Away, with a
    # link asked for on the listener's behalf.
    keys = await _keys(sid)
    stream = f"/api/libraries/{mine}/player/tracks/{{}}/stream"
    ours = await owner.get(stream.format(keys["Karma Police"]), params={"player": PLAYER})
    assert ours.status_code == 200 and library.links == []
    there = await owner.get(stream.format(keys["Airbag"]), params={"player": PLAYER})
    assert there.status_code == 307, there.text
    assert there.headers["location"] == f"{away.address}/federation/play/abc1.{'f' * 64}"
    assert library.links == [("owner", {"track": 31, "target": None})]
    # The player says which tracks play from a friend's library, and whose.
    queue = await owner.post(
        f"/api/libraries/{mine}/player/queues",
        json={"kind": "songs", "item_keys": [keys["Karma Police"], keys["Airbag"]]},
        headers={**CSRF, "X-Humpback-Player": PLAYER},
    )
    assert queue.status_code == 200, queue.text
    assert {i["title"]: i["friend"] for i in queue.json()["items"]} == {
        "Karma Police": None,
        "Airbag": "Away",
    }
    # (Asked again straight away, as a player does when it seeks: the same link.)
    await owner.get(stream.format(keys["Airbag"]), params={"player": PLAYER})
    assert len(library.links) == 1
    # (And one track played from a friend's library, for the server's achievements.)
    async with get_sessionmaker()() as db:
        assert (await totals.get(db)).get(totals.PLAYED) == 1
    lower = await owner.get(stream.format(keys["Airbag"]), params={"player": PLAYER, "t": "aac128"})
    assert lower.status_code == 307
    assert library.links[-1] == ("owner", {"track": 31, "target": "aac128"})
    # The friend can't play it: it isn't theirs to see.
    no = await friend.get(
        f"/api/libraries/{theirs}/player/tracks/{keys['Airbag']}/stream", params={"player": PLAYER}
    )
    assert no.status_code == 404

    # Its pictures come from Away the first time, and are kept.
    image = await owner.get(
        f"/api/libraries/{mine}/image", params={"path": f"/own/p{peer}/{COVER}", "size": 256}
    )
    assert image.status_code == 200, image.text
    assert image.headers["content-type"] == "image/jpeg"

    # A rating is the listener's own, kept here.
    rated = await owner.post(
        f"/api/libraries/{mine}/ratings",
        json={"item_key": keys["Airbag"], "rating": 10},
        headers=CSRF,
    )
    assert rated.status_code == 200, rated.text

    # Nothing changed at Away: nothing fetched again. Changed: fetched, and what's gone goes.
    fetched = library.catalogues
    await _job(peer)
    assert library.catalogues == fetched
    library.version = "v2"
    library.tracks = [t for t in library.tracks if t["key"] != 33]
    library.albums = [a for a in library.albums if a["key"] != 22]
    library.artists = [a for a in library.artists if a["key"] != 11]
    await _job(peer)
    assert library.catalogues > fetched
    assert "Björk" not in await _titles(owner, mine, "artists")
    assert "Human Behaviour" not in await _titles(owner, mine, "tracks")
    assert "Airbag" in await _titles(owner, mine, "tracks")

    # The same recording as one of ours, on another release: Away's copy is hidden (and an
    # album with nothing else on it), ours shown. Away's library on its own has it.
    library.version = "v3"
    library.albums += [
        {"key": 23, "identity": "mb:oknotok", "title": "OKNOTOK", "artist": 10, "year": 2017},
        {"key": 24, "identity": "mb:android-single", "title": "Paranoid Android (single)",
         "artist": 10, "year": 1997},
    ]  # fmt: skip
    library.tracks += [
        {"key": 34, "identity": "mb:oknotok-2", "title": "Paranoid Android", "album": 23,
         "artist": 10, "number": 2, "duration_ms": 1500, "suffix": "flac"},
        {"key": 35, "identity": "mb:lift", "title": "Lift", "album": 23, "artist": 10,
         "number": 13, "duration_ms": 250_000, "suffix": "flac"},
        {"key": 36, "identity": "mb:android-1", "title": "Paranoid Android", "album": 24,
         "artist": 10, "number": 1, "duration_ms": 900, "suffix": "flac"},
    ]  # fmt: skip
    await _job(peer)
    tracks = await _titles(owner, mine, "tracks", versions="all")
    assert tracks.count("Paranoid Android") == 1 and "Lift" in tracks
    albums = await _titles(owner, mine, "albums")
    assert "OKNOTOK" in albums and "Paranoid Android (single)" not in albums
    await owner.put(
        f"/api/libraries/{mine}/shared", json={"shown": True, "friend": peer}, headers=CSRF
    )
    assert (await _titles(owner, mine, "tracks", versions="all")).count("Paranoid Android") == 2
    assert "Paranoid Android (single)" in await _titles(owner, mine, "albums")
    await owner.put(f"/api/libraries/{mine}/shared", json={"shown": True}, headers=CSRF)
    # Ours no longer the same (a longer cut, say): Away's shown again.
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Track)
            .where(Track.library_id == sid, Track.section_key == "1",
                   Track.title == "Paranoid Android")
            .values(duration_ms=400_000)
        )  # fmt: skip
        await shared.hide_doubles(db, sid)
        await db.commit()
    assert (await _titles(owner, mine, "tracks", versions="all")).count("Paranoid Android") == 3
    assert "Paranoid Android (single)" in await _titles(owner, mine, "albums")

    # Away takes it back: its music leaves the owner's library, ours stays.
    library.people = []
    await library.changed()
    assert (await owner.get(MINE)).json()["libraries"] == []
    assert await _titles(owner, mine, "artists") == before
    tracks = await _titles(owner, mine, "tracks")
    assert "Airbag" not in tracks and "Karma Police" in tracks
    servers = {s["id"]: s for s in (await owner.get("/api/libraries")).json()}
    assert servers[mine]["music_section_keys"] == ["1"] and servers[mine]["shared"] == "none"
    gone = await owner.get(stream.format(keys["Airbag"]), params={"player": PLAYER})
    assert gone.status_code == 404


async def test_leaving_a_shared_library_and_ending_the_pairing(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, _ = await _library(app, plex, folder)
    friend = await signed_in(app, "friend", admin=owner)
    theirs = next(
        s["id"] for s in (await friend.get("/api/libraries")).json() if s["kind"] == "own"
    )
    away, peer = await _pair(owner, plex)
    library = Library(away, plex)
    library.people = ["owner", "Friend"]
    await library.changed()
    # The friend ignores the notification; the offer's still theirs to take.
    (told,) = [n for n in (await friend.get("/api/notifications")).json()["items"] if n["offer"]]
    ignored = await friend.post(f"/api/notifications/{told['id']}/dismiss", headers=CSRF)
    assert ignored.status_code == 204
    assert not [n for n in (await friend.get("/api/notifications")).json()["items"] if n["offer"]]
    for client in (owner, friend):
        (offer,) = (await client.get(MINE)).json()["libraries"]
        await client.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)
    await _job(peer)
    assert "Björk" in await _titles(owner, mine, "artists")
    assert "Björk" in await _titles(friend, theirs, "artists")

    # One of them leaves: it's still the other's, and still offered to the one who left.
    (has,) = (await friend.get(MINE)).json()["libraries"]
    left = await friend.delete(f"{MINE}/{has['id']}", headers=CSRF)
    assert [(s["accepted"]) for s in left.json()["libraries"]] == [False]
    # (Left on purpose: not told of it again.)
    await library.changed()
    assert not [n for n in (await friend.get("/api/notifications")).json()["items"] if n["offer"]]
    assert "Björk" not in await _titles(friend, theirs, "artists")
    assert "Björk" in await _titles(owner, mine, "artists")

    # The pairing ended: everything it shared is gone.
    plex.router.delete(f"{away.address}/federation/pairing").mock(side_effect=away._signed)
    assert (await owner.delete(f"{URL}/pairings/{peer}", headers=CSRF)).status_code == 204
    assert (await owner.get(MINE)).json()["libraries"] == []
    assert "Björk" not in await _titles(owner, mine, "artists")
    async with get_sessionmaker()() as db:
        assert (await db.scalar(select(Peer.id))) is None
        # (No offers left: none of their notifications either.)
        offers = Notification.key.startswith("shared:offer:")
        assert (await db.scalar(select(func.count()).select_from(Notification).where(offers))) == 0
        assert (await db.scalar(select(PeerGrant.id))) is None


async def test_a_catalogue_that_cant_be_read_changes_nothing(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    library = Library(away, plex)
    await library.changed()
    (offer,) = (await owner.get(MINE)).json()["libraries"]
    await owner.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)
    library.tracks[1]["picture"] = "../../etc/passwd"
    await _job(peer)
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert has["synced_at"] is None and "can't be read" in has["problem"]
    assert "Björk" not in await _titles(owner, mine, "artists")


async def test_a_server_with_no_music_of_its_own_can_have_a_friends(
    app: FastAPI, plex: FakePlex
) -> None:
    from tests.test_sync import owner_with_library

    owner, _ = await owner_with_library(app, plex)
    assert (await owner.get(URL)).json()["has_library"] is False  # (nothing of its own to share)
    away, peer = await _pair(owner, plex)
    library = Library(away, plex)
    await library.changed()
    (offer,) = (await owner.get(MINE)).json()["libraries"]
    assert (await owner.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)).status_code == 200
    await _job(peer)
    mine = next(s for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    assert mine["music_section_keys"] == ["1", "shared"]
    assert await _titles(owner, mine["id"], "artists") == ["Björk", "Radiohead"]
    assert len(await _titles(owner, mine["id"], "tracks")) == 4
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert has["doubles"] == 0
    assert (await owner.get(URL)).json()["has_library"] is False


# --- the sound analysis comes with it -------------------------------------------------------


@pytest.fixture
def sonic_dir() -> Iterator[Path]:
    """DATA_DIR/sonic, empty before and after (the numbers kept there outlive a test)."""
    kept = get_settings().data_dir / "sonic"
    shutil.rmtree(kept, ignore_errors=True)
    sonic_file._load.cache_clear()
    yield kept
    shutil.rmtree(kept, ignore_errors=True)
    sonic_file._load.cache_clear()


def _results(path: Path, sounds: dict[str, list[float]], version: int = 1) -> None:
    """A results file with these files analysed (by their paths)."""
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for n, (file, numbers) in enumerate(sounds.items()):
        audio = f"flac-md5:{n:032x}"
        db.execute(
            "INSERT INTO tracks (audio_id, duration_s, sample_rate, channels, codec,"
            " analysis_version, analysed_at) VALUES (?, 240, 44100, 2, 'flac', ?, '')",
            (audio, version),
        )
        db.execute("INSERT INTO files VALUES (?, 1, 1, ?)", (file, audio))
        db.execute("INSERT INTO measures VALUES (?, 'loudness_lufs', ?, NULL)", (audio, -9.5))
        db.execute("INSERT INTO styles VALUES (?, 'Rock---Indie', 0.8)", (audio,))
        for kind in ("effnet_track", "effnet", "clap"):
            data = np.asarray(numbers, dtype="<f2").tobytes()
            db.execute("INSERT INTO vectors VALUES (?, ?, 'm', 4, 1, ?)", (audio, kind, data))
    db.commit()
    db.close()


async def _analysed(path: Path) -> dict[int, int]:
    async with get_sessionmaker()() as db:
        return await sonic_file.read(db, path, get_settings().data_dir)


async def test_the_analysis_is_given_with_a_shared_library(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    karma = str(folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac")
    first = str(folder / "Portishead" / "Dummy" / "01 Mysterons.flac")
    _results(tmp_path / "sonic.db", {karma: [1, 0, 0, 0], first: [0, 1, 0, 0]}, version=3)
    assert (await _analysed(tmp_path / "sonic.db"))[sid] == 2
    away, peer = await _pair(owner, plex)
    await owner.post(f"{URL}/pairings/{peer}/grants", json={"person": "anna"}, headers=CSRF)

    # For the person it's shared with: which tracks are analysed, by which version.
    assert (await _get(away, "/federation/analysis", "", "bob")).status_code == 403
    said = (await _get(away, "/federation/analysis", "", "anna")).json()
    assert said["version"] == 3
    assert sorted(key for key, _ in said["items"]) == sorted(
        [keys["Karma Police"], keys["Mysterons"]]
    )
    after = min(key for key, _ in said["items"])
    more = (await _get(away, "/federation/analysis", f"after={after}", "anna")).json()
    assert len(more["items"]) == 1

    # And those tracks' measurements, styles and the numbers they're compared by.
    wanted = f"keys={keys['Karma Police']},{keys['Glory Box']}"
    (item,) = (await _get(away, "/federation/analysis", wanted, "anna")).json()["items"]
    assert item["key"] == keys["Karma Police"] and item["audio_id"].startswith("flac-md5:")
    assert item["measures"] == {"loudness_lufs": -9.5}
    assert item["styles"] == [["Rock---Indie", 0.8]]
    assert sorted(item["numbers"]) == ["clap", "effnet_track"]  # (not the classifiers' set)
    numbers = np.frombuffer(base64.b64decode(item["numbers"]["effnet_track"]), dtype="<f2")
    assert numbers.tolist() == [1, 0, 0, 0]


def _f2(numbers: list[float]) -> str:
    return base64.b64encode(np.asarray(numbers, dtype="<f2").tobytes()).decode()


def _with_analysis(library: Library, plex: FakePlex) -> dict[str, Any]:
    """Away's analysis of its tracks: Airbag and Everything… sound alike, Human Behaviour
    doesn't; Karma Police (which the app has itself) is analysed there too."""
    sounds = {30: [0, 0, 0, 1], 31: [1, 0, 0, 0], 32: [0.9, 0.1, 0, 0], 33: [0, 0, 1, 0]}
    state: dict[str, Any] = {"version": 1, "asked": [], "sounds": sounds}

    def answer(request: httpx.Request) -> httpx.Response:
        assert library.away.home is not None
        library.away._read(request, library.away.home)
        params = request.url.params
        if "keys" in params:
            wanted = [int(key) for key in params["keys"].split(",")]
            state["asked"].append(wanted)
            items: list[Any] = [
                {
                    "key": key,
                    "audio_id": f"away:{key}",
                    "measures": {"loudness_lufs": -8.0, "key": "C major", "nan": float("inf")},
                    "styles": [["Rock---Art Rock", 0.7]],
                    "numbers": {"effnet_track": _f2(sounds[key]), "clap": _f2(sounds[key])},
                }
                for key in wanted
                if key in sounds
            ]
            return httpx.Response(200, content=json.dumps({"version": 1, "items": items}))
        after = int(params.get("after", 0))
        listed = [[key, f"away:{key}"] for key in sorted(sounds) if key > after][:2]
        return httpx.Response(200, json={"version": state["version"], "items": listed})

    plex.router.get(url__startswith=f"{library.away.address}/federation/analysis").mock(
        side_effect=answer
    )
    return state


async def test_a_friends_tracks_join_what_goes_by_sound(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    friend = await signed_in(app, "friend", admin=owner)
    away, peer = await _pair(owner, plex)
    library = Library(away, plex)
    theirs = _with_analysis(library, plex)
    await library.changed()
    (offer,) = (await owner.get(MINE)).json()["libraries"]
    await owner.post(f"{MINE}/{offer['id']}/accept", headers=CSRF)
    await _job(peer)

    # The tracks played from Away have Away's analysis here; the one we have ourselves doesn't.
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert (has["analysed"], has["analysis_note"]) == (3, None)
    assert theirs["asked"] == [[31, 32, 33]]
    keys = await _keys(sid)
    async with get_sessionmaker()() as db:
        rows = {
            row.item_key: row
            for row in await db.scalars(
                select(TrackAnalysis).where(TrackAnalysis.library_id == sid)
            )
        }
    assert set(rows) == {
        keys["Airbag"],
        keys["Everything in Its Right Place"],
        keys["Human Behaviour"],
    }
    airbag = rows[keys["Airbag"]]
    assert airbag.audio_id == "away:31"
    assert airbag.measures == {"loudness_lufs": -8.0, "key": "C major"}  # (no infinities)
    assert airbag.styles == [["Rock---Art Rock", 0.7]]

    # Copied in with our own numbers (there are none here: it works without an analyser),
    # they answer what sounds alike, across what's Away's.
    assert await _analysed(tmp_path / "none.db") == {}
    async with get_sessionmaker()() as db:
        data_dir = get_settings().data_dir
        near = await sonic_file.sounds_like(db, data_dir, sid, keys["Airbag"], "effnet_track", 5)
        assert near[0][0] == keys["Everything in Its Right Place"]
        me = (await owner.get("/api/auth/me")).json()["id"]
        other = (await friend.get("/api/auth/me")).json()["id"]
        # The DJs' ears answer only with what the listener can see.
        assert keys["Everything in Its Right Place"] in await OwnEars(
            db, data_dir, sid, me
        ).nearest(keys["Airbag"])
        assert await OwnEars(db, data_dir, sid, other).nearest(keys["Airbag"]) == []
    shown = await owner.get(f"/api/libraries/{mine}/sonic/tracks/{keys['Airbag']}/sounds-like")
    if shown.status_code == 200:
        assert shown.json()[0]["item_key"] == keys["Everything in Its Right Place"]

    # Nothing new at Away: nothing asked for again. A track that goes takes its analysis.
    await _job(peer)
    assert theirs["asked"] == [[31, 32, 33]]
    library.version = "v2"
    library.tracks = [t for t in library.tracks if t["key"] != 33]
    del theirs["sounds"][33]
    await _job(peer)
    async with get_sessionmaker()() as db:
        left = set(
            await db.scalars(select(TrackAnalysis.item_key).where(TrackAnalysis.library_id == sid))
        )
    assert left == {keys["Airbag"], keys["Everything in Its Right Place"]}
    assert sonic_file.peer_has(sonic_file.peer_file(get_settings().data_dir, peer)) == {
        "effnet_track": {"away:31", "away:32"},
        "clap": {"away:31", "away:32"},
    }

    # Our own music analysed by another version than Away's: Away's numbers aren't kept.
    karma = str(folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac")
    _results(tmp_path / "sonic.db", {karma: [0, 0, 0, 1]}, version=2)
    assert (await _analysed(tmp_path / "sonic.db"))[sid] == 1
    await _job(peer)
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert has["analysed"] == 0 and "another version" in has["analysis_note"]
    async with get_sessionmaker()() as db:
        left = set(
            await db.scalars(select(TrackAnalysis.item_key).where(TrackAnalysis.library_id == sid))
        )
    assert left == {keys["Karma Police"]}  # (our own, from our own file)
    # The same version: taken again.
    theirs["version"] = 2
    await _job(peer)
    (has,) = (await owner.get(MINE)).json()["libraries"]
    assert (has["analysed"], has["analysis_note"]) == (2, None)
    # ...and our own look at our own file leaves Away's alone.
    assert (await _analysed(tmp_path / "sonic.db"))[sid] == 1
    async with get_sessionmaker()() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrackAnalysis)
                .where(TrackAnalysis.library_id == sid)
            )
        ) == 3
        near = await sonic_file.sounds_like(
            db, get_settings().data_dir, sid, keys["Airbag"], "effnet_track", 5
        )
    assert [key for key, _ in near] == [keys["Everything in Its Right Place"], keys["Karma Police"]]

    # The pairing ended: its numbers go at the worker's next look.
    plex.router.delete(f"{away.address}/federation/pairing").mock(side_effect=away._signed)
    await owner.delete(f"{URL}/pairings/{peer}", headers=CSRF)
    async with get_sessionmaker()() as db:
        await analysis.tidy(db, get_settings().data_dir)
    assert sonic_file.peer_files(get_settings().data_dir) == []


def test_a_catalogue_with_too_many_genres_is_read_all_the_same() -> None:
    """A server from before it gave at most 50 genres (Various Artists can have hundreds):
    the first 50 are kept, rather than the whole page refused."""
    found = shared._ArtistIn.model_validate(
        {"key": 1, "identity": "name:va", "title": "Various Artists",
         "genres": [f"Genre {n}" for n in range(432)]}
    )  # fmt: skip
    assert found.genres == [f"Genre {n}" for n in range(50)]
    album = shared._AlbumIn.model_validate(
        {"key": 2, "identity": "name:va|x", "title": "X", "artist": 1,
         "genres": [f"Genre {n}" for n in range(60)]}
    )  # fmt: skip
    assert len(album.genres) == 50
