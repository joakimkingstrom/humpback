"""Public links: an admin setting (only with an https address), a link to an album or a song
(or a mix tape or a CD, made from a playlist) that anyone can listen to without logging in,
within its plays an hour, until it's revoked or it expires; a soniverse to look around (nothing
on it plays); and nothing else works without logging in."""

from __future__ import annotations

import base64
import datetime as dt
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select, update

from humpback import origins, sharing
from humpback.db import get_sessionmaker
from humpback.db.models import (
    LibraryConnection,
    Playlist,
    ShareLink,
    ShareVisitor,
    SonicNeighbour,
    SoniversePoint,
    User,
)
from tests.fakes import CSRF, FakePlex, client_for, sample_image
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sync import run_queued_syncs

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    # (Before too: a test run before this one in the same worker may have added an https one.)
    origins.forget()
    yield
    origins.forget()


async def test_public_links(app: FastAPI, plex: FakePlex) -> None:
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data, 301: data[:500]}
    owner, sid = await owner_with_own_library(app)

    # Off, and only possible with an https address.
    status = (await owner.get("/api/sharing")).json()
    assert (status["enabled"], status["can_enable"]) == (False, False)
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000}
    assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 422
    shared = {"kind": "album", "item_key": 200, "expiry": "never"}
    url = f"/api/libraries/{sid}/shares"
    assert (await owner.post(url, json=shared, headers=CSRF)).status_code == 403
    origins.add("https://music.example.org")
    turned = await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    assert turned.status_code == 200, turned.text
    assert turned.json()["address"] == "https://music.example.org"

    made = await owner.post(url, json=shared, headers=CSRF)
    assert made.status_code == 201, made.text
    link = made.json()
    assert (link["title"], link["subtitle"], link["by"]) == ("OK Computer", "Radiohead", "owner")
    assert len(link["token"]) >= 30
    # Kept as its hash and encrypted, never as it is.
    async with get_sessionmaker()() as db:
        row = await db.scalar(select(ShareLink))
        assert row is not None and link["token"] not in (row.token_hash, row.token_enc)
        assert row.token_hash == sharing.token_hash(link["token"])

    # Anyone (no login) can listen: what it is, and its songs in ranges.
    stranger = client_for(app)
    page = await stranger.get(f"/api/s/{link['token']}")
    assert page.status_code == 200, page.text
    assert page.headers["x-robots-tag"].startswith("noindex")
    assert [t["title"] for t in page.json()["tracks"]] == ["Paranoid Android", "Karma Police"]
    song = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert song.status_code == 200 and song.content == data
    part = await stranger.get(
        f"/api/s/{link['token']}/tracks/0/stream", headers={"Range": "bytes=100-199"}
    )
    assert part.status_code == 206 and part.content == data[100:200]
    assert (await stranger.get(f"/api/s/{link['token']}/tracks/9/stream")).status_code == 404
    # Plays are counted (a range further on isn't a new play), never refused: no plays an hour.
    # Safari's first look (bytes 0-1) isn't a play, nor starting the same track again at once.
    probe = await stranger.get(
        f"/api/s/{link['token']}/tracks/1/stream", headers={"Range": "bytes=0-1"}
    )
    assert probe.status_code == 206
    assert (await stranger.get(f"/api/s/{link['token']}/tracks/1/stream")).status_code == 200
    again = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert again.status_code == 200
    listed = (await owner.get("/api/shares")).json()
    assert [(x["title"], x["plays"]) for x in listed] == [("OK Computer", 2)]

    # Nothing else works without logging in.
    assert (await stranger.get(f"/api/libraries/{sid}/player/tracks/300/stream")).status_code == 401
    assert (await stranger.get("/api/shares")).status_code == 401
    assert (await stranger.get("/api/s/not-a-token")).status_code == 404

    # Someone else can't revoke it; its maker can, and it stops working.
    friend = await signed_in(app, "friend", admin=owner)
    await connection(friend)
    await run_queued_syncs()
    assert (await friend.delete(f"/api/shares/{link['id']}", headers=CSRF)).status_code == 404
    assert (await owner.delete(f"/api/shares/{link['id']}", headers=CSRF)).status_code == 204
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404
    assert (await owner.get("/api/shares")).json() == []


async def test_links_made_under_another_key_are_still_listed(app: FastAPI, plex: FakePlex) -> None:
    """After APP_SECRET_KEY has changed a link's address can't be read any more: the list
    shows it all the same (it was an error for the whole list), and it can be revoked."""
    from sqlalchemy import update

    from humpback.security.crypto import TokenCipher

    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000}
    assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 200
    made = await owner.post(
        f"/api/libraries/{sid}/shares",
        json={"kind": "album", "item_key": 200, "expiry": "never"},
        headers=CSRF,
    )
    assert made.status_code == 201, made.text
    other = TokenCipher(b"k" * 32)
    async with get_sessionmaker()() as db:
        sealed = sharing.seal_token(other, made.json()["token"])
        await db.execute(update(ShareLink).values(token_enc=sealed))
        await db.commit()

    listed = await owner.get("/api/shares")
    assert listed.status_code == 200, listed.text
    assert [(x["title"], x["token"]) for x in listed.json()] == [("OK Computer", "")]
    gone = await owner.delete(f"/api/shares/{made.json()['id']}", headers=CSRF)
    assert gone.status_code == 204


async def test_a_link_ends(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "7", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    body = {"kind": "song", "item_key": 304, "expiry": "1"}
    link = (await owner.post(f"/api/libraries/{sid}/shares", json=body, headers=CSRF)).json()
    assert link["subtitle"] == "Portishead" and link["expires_at"] is not None
    stranger = client_for(app)
    assert (await stranger.get(f"/api/s/{link['token']}")).json()["tracks"][0][
        "title"
    ] == "Glory Box"
    # Past its day: gone.
    async with get_sessionmaker()() as db:
        past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
        await db.execute(update(ShareLink).values(expires_at=past))
        await db.commit()
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404
    # And when public links are turned off, none works.
    async with get_sessionmaker()() as db:
        await db.execute(update(ShareLink).values(expires_at=None))
        await db.commit()
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 200
    await owner.put("/api/admin/sharing", json={**on, "enabled": False}, headers=CSRF)
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404


def test_what_fits_on_a_mix() -> None:
    four = 4 * 60_000
    # A tape: side A takes what fits in 45 minutes (11 of these), side B the rest.
    assert sharing.side_split([four] * 14) == 11
    assert sharing.mix_fits("tape", [four] * 20)  # (11 + 9: 36 minutes on side B)
    assert not sharing.mix_fits("tape", [10 * 60_000] * 10)  # (4 a side, then two left over)
    assert sharing.mix_fits("cd", [60_000] * 40)  # (only the time counts: 40 minutes of tracks)
    assert not sharing.mix_fits("cd", [60_000] * 75)  # (75 minutes)
    # A CD: 74 minutes.
    assert sharing.mix_fits("cd", [four] * 18)
    assert not sharing.mix_fits("cd", [four] * 19)
    # The sides its maker chose: side B can be fuller than side A, but neither past 45 minutes.
    assert sharing.side_split([four] * 14, side_a=2) == 2
    assert sharing.mix_fits("tape", [four] * 12, side_a=1)  # (4 minutes, then 44)
    assert not sharing.mix_fits("tape", [four] * 14, side_a=1)  # (52 minutes on side B)


async def test_mix_tapes(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {304: b"glory box", 300: b"paranoid android"}
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None
        playlist = Playlist(connection_id=conn.id, name="Drive", song_keys=[300, 304, 301])
        db.add(playlist)
        await db.commit()
        playlist_id = playlist.id

    look = {"title": "For Ana", "note": "winter 2026", "message": "x Sam", "hand": "shadows"}
    picture = "data:image/png;base64," + base64.b64encode(sample_image()).decode()
    tape = {"kind": "tape", "item_key": playlist_id, "songs": [304, 300], "look": look}
    url = f"/api/libraries/{sid}/shares"
    made = await owner.post(url, json={**tape, "picture": picture}, headers=CSRF)
    assert made.status_code == 201, made.text
    link = made.json()
    assert (link["kind"], link["title"], link["subtitle"]) == ("tape", "For Ana", "winter 2026")

    # Its page: the songs in the order they were put on, each with its own artist, and the look.
    stranger = client_for(app)
    page = (await stranger.get(f"/api/s/{link['token']}")).json()
    assert [(t["title"], t["artist"]) for t in page["tracks"]] == [
        ("Glory Box", "Portishead"),
        ("Paranoid Android", "Radiohead"),
    ]
    assert page["look"]["hand"] == "shadows" and page["look"]["sound"] == "played"
    # Its own colours (a custom paper, a pen), and the picture over the whole front.
    custom = {**look, "paper": "#e8d5f0", "ink": "purple", "cover": "full", "shell": "clear"}
    made = await owner.post(url, json={**tape, "look": custom}, headers=CSRF)
    assert made.status_code == 201, made.text
    again = (await stranger.get(f"/api/s/{made.json()['token']}")).json()["look"]
    chosen = (again["paper"], again["ink"], again["cover"], again["shell"])
    assert chosen == ("#e8d5f0", "purple", "full", "clear")
    bad = await owner.post(url, json={**tape, "look": {**look, "paper": "red; x"}}, headers=CSRF)
    assert bad.status_code == 422
    assert page["picture"] is True
    cover = await stranger.get(f"/api/s/{link['token']}/cover")
    assert cover.status_code == 200 and cover.content[:2] == b"\xff\xd8"  # (a JPEG)
    song = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert song.status_code == 200 and song.content == b"glory box"

    # A CD, without a picture.
    cd = await owner.post(url, json={**tape, "kind": "cd"}, headers=CSRF)
    assert cd.status_code == 201, cd.text
    cd_page = (await stranger.get(f"/api/s/{cd.json()['token']}")).json()
    assert cd_page["kind"] == "cd" and cd_page["picture"] is False
    assert (await stranger.get(f"/api/s/{cd.json()['token']}/cover")).status_code == 404

    # Not without songs or a look; not a song twice; not someone else's playlist; not a
    # picture that isn't one.
    for bad, code in (
        ({**tape, "songs": None}, 422),
        ({**tape, "look": None}, 422),
        ({**tape, "songs": [300, 300]}, 422),
        ({**tape, "songs": [300, 999]}, 404),
        ({**tape, "item_key": playlist_id + 1}, 404),
        ({**tape, "picture": "data:image/png;base64,bm90IGFuIGltYWdl"}, 422),
    ):
        response = await owner.post(url, json=bad, headers=CSRF)
        assert response.status_code == code, (bad, response.text)


async def test_a_mix_in_a_font_of_its_own(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """A mix's note in one of the fonts offered in Settings (not one that comes with the app):
    its file comes from this server, to the maker (signed in) and to whoever opens the link."""
    from humpback.config import get_settings

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    plex.router.get("https://fonts.googleapis.com/css2").respond(
        200, text="@font-face { src: url(https://fonts.gstatic.com/s/pacifico/v1/a.ttf); }"
    )
    plex.router.get("https://fonts.gstatic.com/s/pacifico/v1/a.ttf").respond(
        200, content=b"pacifico-ttf"
    )
    owner, sid = await owner_with_own_library(app)

    # The maker: an offered font (Pacifico is among the default handwriting ones), not others.
    got = await owner.get("/api/artwork/fonts/file", params={"family": "Pacifico"})
    assert got.status_code == 200 and got.content == b"pacifico-ttf"
    assert got.headers["content-type"] == "font/ttf"
    other = await owner.get("/api/artwork/fonts/file", params={"family": "Comic Neue"})
    assert other.status_code == 404
    assert (await client_for(app).get("/api/artwork/fonts/file?family=Pacifico")).status_code == 401

    # A tape with its note in Pacifico: the link serves that font, and only that one.
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None
        playlist = Playlist(connection_id=conn.id, name="Drive", song_keys=[300, 304])
        db.add(playlist)
        await db.commit()
        playlist_id = playlist.id
    url = f"/api/libraries/{sid}/shares"
    tape = {"kind": "tape", "item_key": playlist_id, "songs": [304, 300]}
    bad = {**tape, "look": {"title": "For Ana", "hand": "font:../../etc"}}
    assert (await owner.post(url, json=bad, headers=CSRF)).status_code == 422
    made = await owner.post(
        url, json={**tape, "look": {"title": "For Ana", "hand": "font:Pacifico"}}, headers=CSRF
    )
    assert made.status_code == 201, made.text
    token = made.json()["token"]
    stranger = client_for(app)
    assert (await stranger.get(f"/api/s/{token}")).json()["look"]["hand"] == "font:Pacifico"
    font = await stranger.get(f"/api/s/{token}/font")
    assert font.status_code == 200 and font.content == b"pacifico-ttf"
    # One of the app's own handwritings: nothing to fetch.
    plain = await owner.post(
        url, json={**tape, "look": {"title": "For Ana", "hand": "caveat"}}, headers=CSRF
    )
    assert (await stranger.get(f"/api/s/{plain.json()['token']}/font")).status_code == 404


async def test_a_links_numbers(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its maker sees how often it was opened, from how many addresses and which countries
    (never the addresses), how long it was listened to, and what it sent."""

    class Place:
        def __init__(self, code: str) -> None:
            self.country_code = code

    class Geo:
        def place(self, address: str) -> Place | None:
            return {"203.0.113.5": Place("NO"), "198.51.100.7": Place("SE")}.get(address)

    monkeypatch.setattr(sharing, "geo_lookup", lambda _settings: Geo())
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    shared = {"kind": "album", "item_key": 200, "expiry": "never"}
    link = (await owner.post(f"/api/libraries/{sid}/shares", json=shared, headers=CSRF)).json()
    page = f"/api/s/{link['token']}"

    def someone(address: str) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=app, client=(address, 4321))
        return httpx.AsyncClient(transport=transport, base_url="http://testserver")

    norway, sweden = someone("203.0.113.5"), someone("198.51.100.7")
    await norway.get(page)
    await norway.get(page)  # (the same person again soon: one open)
    await sweden.get(page)
    await sweden.get(page)
    await someone("192.0.2.9").get(page)  # (somewhere not known)
    song = await norway.get(f"{page}/tracks/0/stream")
    assert song.status_code == 200
    assert (
        await norway.post(f"{page}/listened", json={"seconds": 30}, headers=CSRF)
    ).status_code == 204
    assert (
        await sweden.post(f"{page}/listened", json={"seconds": 45}, headers=CSRF)
    ).status_code == 204
    too_long = await sweden.post(f"{page}/listened", json={"seconds": 600}, headers=CSRF)
    assert too_long.status_code == 422

    mine = (await owner.get("/api/shares")).json()[0]
    assert (mine["opens"], mine["visitors"], mine["listened_s"]) == (3, 3, 75)
    assert mine["bytes_sent"] == len(data)
    assert mine["last_opened_at"] is not None
    assert {(c["code"], c["visitors"]) for c in mine["countries"]} == {
        ("NO", 1),
        ("SE", 1),
        (None, 1),
    }
    # Kept: a hash per link, and the country; not the address.
    async with get_sessionmaker()() as db:
        kept = list(await db.scalars(select(ShareVisitor)))
        assert len(kept) == 3
        assert all("203.0.113.5" not in v.visitor and len(v.visitor) == 32 for v in kept)

    # Revoked: the numbers go with it (no longer listed), and it stops counting.
    await owner.delete(f"/api/shares/{link['id']}", headers=CSRF)
    assert (
        await norway.post(f"{page}/listened", json={"seconds": 5}, headers=CSRF)
    ).status_code == 404


async def test_a_soniverse_link(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(LibraryConnection.library_id).limit(1))
        assert library_id is not None
        for key, x in ((100, 0.1), (101, -0.4), (102, 0.7)):
            db.add(
                SoniversePoint(
                    library_id=library_id,
                    artist_item_key=key,
                    x=x, y=0, z=0, u=x, v=0, crowd3=0.5, crowd2=0.5,
                    genre="rock",
                    style="Alternative Rock",
                )
            )  # fmt: skip
        db.add(SonicNeighbour(library_id=library_id, artist_item_key=100, neighbour_item_key=101))
        await db.commit()

    # Made with what it shows: names, and no track counts unless asked.
    url = f"/api/libraries/{sid}/shares"
    made = await owner.post(url, json={"kind": "soniverse", "item_key": 0}, headers=CSRF)
    assert made.status_code == 201, made.text
    link = made.json()
    assert (link["kind"], link["item_key"], link["title"]) == ("soniverse", library_id, "Soniverse")
    assert link["soniverse"] == {"names": True, "tracks": False}
    token = link["token"]

    anyone = client_for(app)
    page = await anyone.get(f"/api/s/{token}")
    assert page.status_code == 200, page.text
    shared = page.json()
    assert (shared["kind"], shared["by"], shared["tracks"]) == ("soniverse", "owner", [])
    assert shared["soniverse"] == {"names": True, "tracks": False}
    assert page.headers["x-robots-tag"] == "noindex, nofollow"
    found = (await anyone.get(f"/api/s/{token}/soniverse")).json()
    assert found["state"] == "ready"
    # Numbered 0 up, not by their keys; who they sound like, the same way.
    names = {a["key"]: a["name"] for a in found["artists"]}
    assert set(names) == {0, 1, 2}
    radiohead = next(a for a in found["artists"] if a["name"] == "Radiohead")
    assert names[radiohead["near"][0]] == "Portishead"
    assert all(a["tracks"] == 0 for a in found["artists"])
    assert (found["missing"], found["made_at"]) == (0, None)

    # Changed: the same link shows the counts and no names.
    shows = {"names": False, "tracks": True}
    changed = await owner.patch(f"/api/shares/{link['id']}", json=shows, headers=CSRF)
    assert changed.json()["soniverse"] == shows
    found = (await anyone.get(f"/api/s/{token}/soniverse")).json()
    assert {a["name"] for a in found["artists"]} == {""}
    assert sorted(a["tracks"] for a in found["artists"]) == [1, 1, 4]

    # Nothing on it plays, and it has no cover.
    assert (await anyone.get(f"/api/s/{token}/tracks/0/stream")).status_code == 404
    assert (await anyone.get(f"/api/s/{token}/cover")).status_code == 404
    # Only a soniverse's link has one; and only its maker changes it.
    album = await owner.post(url, json={"kind": "album", "item_key": 200}, headers=CSRF)
    assert (await anyone.get(f"/api/s/{album.json()['token']}/soniverse")).status_code == 404
    other = f"/api/shares/{album.json()['id']}"
    assert (await owner.patch(other, json=shows, headers=CSRF)).status_code == 422
    assert (await anyone.patch(f"/api/shares/{link['id']}", json=shows)).status_code in (401, 403)

    # Stopped: gone at once.
    await owner.delete(f"/api/shares/{link['id']}", headers=CSRF)
    assert (await anyone.get(f"/api/s/{token}/soniverse")).status_code == 404
    assert (
        await owner.patch(f"/api/shares/{link['id']}", json=shows, headers=CSRF)
    ).status_code == 404


async def test_a_link_opened_in_an_app(app: FastAPI, plex: FakePlex) -> None:
    """An app asks what a link is in the person's own library, and opens its page there. Not
    there (another's library, a mix, a link that's ended): it shows what anyone sees."""
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)

    async def link(body: dict[str, Any]) -> dict[str, Any]:
        made = await owner.post(f"/api/libraries/{sid}/shares", json=body, headers=CSRF)
        assert made.status_code == 201, made.text
        out: dict[str, Any] = made.json()
        return out

    album = await link({"kind": "album", "item_key": 200})
    song = await link({"kind": "song", "item_key": 304})
    map_ = await link({"kind": "soniverse", "item_key": 0})
    look = {"title": "For you", "side_a": 1}
    mix = await link({"kind": "tape", "item_key": 0, "songs": [300, 301], "look": look})

    async def here(client: httpx.AsyncClient, shared: dict[str, Any]) -> httpx.Response:
        return await client.get(f"/api/shares/here/{shared['token']}")

    found = await here(owner, album)
    assert found.status_code == 200, found.text
    whole = {"library_id": sid, "kind": "album", "item_key": 200, "album_item_key": 200}
    assert found.json() == whole
    track = (await here(owner, song)).json()
    assert (track["kind"], track["item_key"]) == ("song", 304)
    assert track["album_item_key"] is not None
    assert (await here(owner, map_)).json()["kind"] == "soniverse"
    assert (await here(owner, mix)).status_code == 404
    # (Asking isn't opening it.)
    listed = (await owner.get("/api/shares")).json()
    assert [x["opens"] for x in listed] == [0, 0, 0, 0]

    # Someone else with this library has it there too. Not signed in, or signed in without
    # the library: what anyone sees, and no more.
    assert (await here(client_for(app), album)).status_code == 401
    friend = await signed_in(app, "friend", admin=owner)
    assert (await here(friend, album)).json() == whole
    async with get_sessionmaker()() as db:
        friends = select(User.id).where(User.username == "friend").scalar_subquery()
        await db.execute(delete(LibraryConnection).where(LibraryConnection.user_id == friends))
        await db.commit()
    assert (await here(friend, album)).status_code == 404
    assert (await friend.get(f"/api/s/{album['token']}")).status_code == 200
    # Another server's link, and one that's been revoked.
    assert (await owner.get("/api/shares/here/not-a-token")).status_code == 404
    assert (await owner.delete(f"/api/shares/{album['id']}", headers=CSRF)).status_code == 204
    assert (await here(owner, album)).status_code == 404
