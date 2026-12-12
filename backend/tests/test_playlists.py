"""Smart playlists: choosing songs, the builder helpers, and writing playlists to Plex."""

from __future__ import annotations

import datetime as dt
import random
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text, update

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Album,
    ItemTag,
    MediaFile,
    Playlist,
    SongCover,
    Tag,
    TrackAnalysis,
    User,
    UserServer,
)
from humpback.playlists.service import build
from humpback.tags.read import LYRICS_READER
from humpback.worker import schedule_due_playlists
from tests.fakes import CSRF, FakePlex, sign_in
from tests.own import owner_with_own_library, signed_in
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


async def preview(client: httpx.AsyncClient, sid: int, **definition: Any) -> dict[str, Any]:
    resp = await client.post(f"/api/servers/{sid}/playlists/preview", json=definition, headers=CSRF)
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


def keys(body: dict[str, Any]) -> list[int]:
    return [s["rating_key"] for s in body["songs"]]


async def run_queued_builds() -> list[Playlist]:
    """What the worker does: build queued playlists."""
    sessions = get_sessionmaker()
    async with sessions() as db:
        ids = list(await db.scalars(select(Playlist.id).where(Playlist.status == "queued")))
    async with httpx.AsyncClient() as http:
        for playlist_id in ids:
            async with sessions() as db:
                await build(db, http, get_settings(), playlist_id, random.Random(1))  # noqa: S311
    async with sessions() as db:
        await db.execute(text("DELETE FROM procrastinate_jobs"))
        await db.commit()
        return list(await db.scalars(select(Playlist).where(Playlist.id.in_(ids))))


async def test_choosing_songs(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)

    # Radiohead: Karma Police (twice; once as the 1997 original), Paranoid Android (rated
    # 10), Lucky. Most popular first.
    body = await preview(owner, sid, artists=[100], order="popular")
    assert keys(body) == [301, 300, 303]
    assert (body["matched"], body["count"], body["artists"]) == (3, 3, 1)
    assert body["duration_ms"] == 3 * 240_000
    assert body["top_artists"] == ["Radiohead"]

    rated = {"min_rating": 8, "include_unrated": False}
    assert keys(await preview(owner, sid, artists=[100], rules=rated)) == [300]
    assert sorted(keys(await preview(owner, sid, artists=[100], rules={"min_rating": 8}))) == [
        300,
        301,
        303,
    ]
    # Top 50% per artist by popularity: of three songs, only the most popular.
    assert keys(await preview(owner, sid, artists=[100], rules={"top_percent": 50})) == [301]
    either = {**rated, "top_percent": 50, "op": "OR"}
    assert sorted(keys(await preview(owner, sid, artists=[100], rules=either))) == [300, 301]
    both = {**rated, "top_percent": 50, "op": "AND"}
    assert await preview(owner, sid, artists=[100], rules=both) == {
        "matched": 0,
        "count": 0,
        "duration_ms": 0,
        "artists": 0,
        "top_artists": [],
        "songs": [],
    }
    # Chosen songs are always in, whatever the rules.
    picked = await preview(owner, sid, artists=[100], tracks=[304], rules=rated)
    assert sorted(keys(picked)) == [300, 304]
    # The limit takes the most popular, or a random few.
    assert keys(await preview(owner, sid, artists=[100], order="popular", limit=2)) == [301, 300]
    assert len(keys(await preview(owner, sid, artists=[100, 101], limit=2))) == 2

    resp = await owner.post(f"/api/servers/{sid}/playlists/preview", json={}, headers=CSRF)
    assert resp.status_code == 422  # nothing chosen

    # A shared user only gets what their access covers (Secret Band is hidden from them).
    friend, _ = await sign_in(app, plex, "friend-token")
    friend_sid = (
        await friend.post("/api/servers", json={"machine_identifier": "home-machine"}, headers=CSRF)
    ).json()["server"]["id"]
    assert keys(await preview(friend, friend_sid, artists=[102])) == []


async def test_fresh_picks(app: FastAPI, plex: FakePlex) -> None:
    """The best songs of albums added lately, picked again at each refresh."""
    owner, sid = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        await db.execute(update(Album).values(added_at=now - dt.timedelta(days=200)))
        added = {201: 3, 202: 10}  # OK Computer OKNOTOK 3 days ago, Dummy 10 days ago
        for key, days in added.items():
            await db.execute(
                update(Album)
                .where(Album.rating_key == key)
                .values(added_at=now - dt.timedelta(days=days))
            )
        await db.commit()

    def new(days: int, per_album: int) -> dict[str, Any]:
        return {"new_albums": {"days": days, "per_album": per_album}, "order": "popular"}

    # Each new album's most popular song. OKNOTOK's Karma Police is its own (the remaster),
    # not the 1997 original, and new albums alone are enough for a playlist.
    assert keys(await preview(owner, sid, **new(30, 1))) == [302, 304]
    assert keys(await preview(owner, sid, **new(30, 2))) == [302, 304, 303]
    assert keys(await preview(owner, sid, **new(5, 3))) == [302, 303]
    assert keys(await preview(owner, sid, **new(1, 3))) == []
    # The rules still apply.
    only_loved = {"min_rating": 8, "include_unrated": False}
    assert keys(await preview(owner, sid, **new(30, 2), rules=only_loved)) == []
    # Nothing chosen at all: refused.
    resp = await owner.post(
        f"/api/servers/{sid}/playlists/preview", json={"order": "popular"}, headers=CSRF
    )
    assert resp.status_code == 422


async def test_songs_about_a_word(app: FastAPI, plex: FakePlex) -> None:
    """Songs with a word in their title, as the word cloud counts them."""
    owner, sid = await owner_with_own_library(app)

    async def songs(*words: str, **more: Any) -> list[int]:
        return keys(await preview(owner, sid, title_words=list(words), order="popular", **more))

    # Karma Police once (its remaster is the same song), whatever the case.
    assert await songs("KARMA") == [301]
    assert await songs("police", "lucky") == [301, 303]
    assert await songs("Remastered") == []  # brackets don't count, as in the cloud
    assert await songs("Kar") == []  # whole words only
    cloud = (await owner.get(f"/api/servers/{sid}/library/stats/words")).json()
    assert next(w["count"] for w in cloud if w["word"].lower() == "karma") == len(
        await songs("karma")
    )
    # The rules still apply; nothing chosen at all is refused.
    assert await songs("karma", rules={"min_rating": 9, "include_unrated": False}) == []
    bad = await owner.post(
        f"/api/servers/{sid}/playlists/preview", json={"title_words": ["a%b"]}, headers=CSRF
    )
    assert bad.status_code == 422


async def test_cover_and_lyrics_rules(app: FastAPI, plex: FakePlex) -> None:
    """Only covers (or none), and only songs whose files have lyrics of a kind."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        us = await db.scalar(select(UserServer).where(UserServer.user_id == user_id))
        assert us is not None
        # Paranoid Android synced, Karma Police plain, Lucky word-synced (and a cover, say);
        # the remaster's file was read before lyrics were looked for.
        for key, kind, reader in (
            (300, "synced", LYRICS_READER),
            (301, "plain", LYRICS_READER),
            (303, "word", LYRICS_READER),
            (302, "word", LYRICS_READER - 1),
        ):
            db.add(
                MediaFile(
                    server_id=us.server_id, path=f"{key}.flac", size=1, mtime=1.0, tags={},
                    rating_key=key, lyrics=kind, reader=reader,
                )
            )  # fmt: skip
        db.add(
            SongCover(
                artist_key="radiohead", title_norm="lucky", status="cover", source="musicbrainz",
                tried="musicbrainz", requests=0, checked_at=dt.datetime.now(dt.UTC),
            )
        )  # fmt: skip
        await db.commit()

    async def songs(**rules: Any) -> list[int]:
        return keys(await preview(owner, sid, artists=[100], order="popular", rules=rules))

    assert await songs() == [301, 300, 303]
    assert await songs(covers="only") == [303]
    assert await songs(covers="none") == [301, 300]
    assert await songs(lyrics="with") == [301, 300, 303]
    assert await songs(lyrics="synced") == [300, 303]
    assert await songs(lyrics="word") == [303]
    assert await songs(lyrics="word", covers="none") == []
    # Chosen songs are always kept.
    kept = await preview(owner, sid, tracks=[301], order="popular", rules={"lyrics": "word"})
    assert keys(kept) == [301]
    # Every cover, no artist chosen (and the rules still apply).
    assert keys(await preview(owner, sid, all_covers=True)) == [303]
    assert keys(await preview(owner, sid, all_covers=True, rules={"lyrics": "synced"})) == [303]
    assert keys(await preview(owner, sid, all_covers=True, rules={"covers": "none"})) == []


async def test_builder_helpers(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/playlists"

    found = (await owner.get(f"{base}/search", params={"q": "head"})).json()
    assert [a["title"] for a in found["artists"]] == ["Radiohead", "Portishead"]
    found = (await owner.get(f"{base}/search", params={"q": "karma"})).json()
    assert [(t["rating_key"], t["artist"]) for t in found["tracks"]] == [(301, "Radiohead")]

    tags = {
        t["name"]: t["id"] for t in (await owner.get(f"/api/servers/{sid}/library/tags")).json()
    }
    trip_hop = (await owner.get(f"{base}/tag-artists", params={"tag_id": tags["Trip Hop"]})).json()
    assert [a["title"] for a in trip_hop] == ["Portishead"]
    rock = (await owner.get(f"{base}/tag-artists", params={"tag_id": tags["Rock"]})).json()
    assert [a["rating_key"] for a in rock] == [100, 102]  # most played first

    # Similar: Plex lists Portishead and Muse for Radiohead; only Portishead is in the
    # library. Sonic: Plex's analysis (Secret Band, Glory Box); Radiohead itself is left out.
    plex.library.nearest[100] = [100, 102, 304]
    resp = await owner.get(f"{base}/suggestions", params={"artists": [100], "tracks": [301]})
    assert resp.status_code == 200, resp.text
    found = resp.json()
    assert [a["title"] for a in found["similar"]] == ["Portishead"]
    assert [a["rating_key"] for a in found["sonic_artists"]] == [102]
    assert [t["rating_key"] for t in found["sonic_tracks"]] == [304]


async def test_playlists_in_plex(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/playlists"
    lib = plex.library

    body = {
        "name": "Radiohead essentials",
        "description": "Best of",
        "definition": {"artists": [100], "order": "popular"},
        "display": {"note": "kept as is"},
        "schedule": "daily",
    }
    resp = await owner.post(base, json=body, headers=CSRF)
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["status"] == "queued"
    unbuilt = await owner.get(f"{base}/{created['id']}/export.m3u8")
    assert unbuilt.status_code == 409
    assert created["exportable"] is False

    [built] = await run_queued_builds()
    assert built.status == "ok", built.error
    key = built.plex_playlist_key
    assert key is not None
    assert lib.playlists[key] == {
        "token": "srv-owner",
        "title": "Radiohead essentials",
        "summary": "Best of",
        "items": [301, 300, 303],
    }
    assert built.last_result["count"] == 3
    assert built.next_run_at is not None and built.last_built_at is not None
    assert built.next_run_at - built.last_built_at == dt.timedelta(days=1)

    # The last build as M3U, with Plex's paths or relative to the library's root folder.
    resp = await owner.get(f"{base}/{created['id']}/export.m3u8")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("audio/x-mpegurl")
    assert 'filename="Radiohead essentials.m3u8"' in resp.headers["content-disposition"]
    assert resp.text.splitlines() == [
        "#EXTM3U",
        "#PLAYLIST:Radiohead essentials",
        "#EXTINF:240,Radiohead - Karma Police",
        "/m/301.flac",
        "#EXTINF:240,Radiohead - Paranoid Android",
        "/m/300.flac",
        "#EXTINF:240,Radiohead - Lucky",
        "/m/303.flac",
    ]
    relative = await owner.get(f"{base}/{created['id']}/export.m3u8", params={"paths": "relative"})
    assert relative.text.splitlines()[3] == "301.flac"
    listed = (await owner.get(base)).json()
    assert listed[0]["exportable"] is True

    detail = (await owner.get(f"{base}/{created['id']}")).json()
    assert [a["title"] for a in detail["seed_artists"]] == ["Radiohead"]
    assert detail["display"] == {"note": "kept as is"}

    # Editing replaces the songs in place: same Plex playlist.
    body["definition"] = {
        "artists": [100],
        "tracks": [304],
        "rules": {"min_rating": 10, "include_unrated": False},
    }
    body["name"] = "Favourites"
    resp = await owner.put(f"{base}/{created['id']}", json=body, headers=CSRF)
    assert resp.status_code == 200, resp.text
    lib.bulk_clear_supported = False  # an older server: entries removed one at a time
    [built] = await run_queued_builds()
    assert built.plex_playlist_key == key
    assert lib.playlists[key]["title"] == "Favourites"
    assert sorted(lib.playlists[key]["items"]) == [300, 304]

    # Deleted in Plex: the next build makes a new one.
    del lib.playlists[key]
    await owner.post(f"{base}/{created['id']}/build", headers=CSRF)
    [built] = await run_queued_builds()
    assert built.status == "ok" and built.plex_playlist_key not in (None, key)
    key = built.plex_playlist_key

    # Nothing matching: Plex is left alone and the playlist shows the error.
    body["definition"] = {"artists": [101], "rules": {"min_rating": 10, "include_unrated": False}}
    await owner.put(f"{base}/{created['id']}", json=body, headers=CSRF)
    [built] = await run_queued_builds()
    assert built.status == "error" and built.error and "No tracks" in built.error
    assert sorted(lib.playlists[key]["items"]) == [300, 304]

    # Daily schedule: due again a day later.
    assert await schedule_due_playlists(dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)) == 0
    assert await schedule_due_playlists(dt.datetime.now(dt.UTC) + dt.timedelta(days=2)) == 1
    [built] = await run_queued_builds()
    assert built.status == "error"  # still nothing matches

    # Other people can't see it.
    friend, _ = await sign_in(app, plex, "friend-token")
    friend_sid = (
        await friend.post("/api/servers", json={"machine_identifier": "home-machine"}, headers=CSRF)
    ).json()["server"]["id"]
    assert (
        await friend.get(f"/api/servers/{friend_sid}/playlists/{created['id']}")
    ).status_code == 404
    assert (await friend.get(f"/api/servers/{friend_sid}/playlists")).json() == []

    listed = (await owner.get(base)).json()
    assert [p["name"] for p in listed] == ["Favourites"]
    resp = await owner.delete(f"{base}/{created['id']}", headers=CSRF)
    assert resp.status_code == 204
    assert key not in lib.playlists
    assert (await owner.get(base)).json() == []


async def test_whole_library_and_the_energy_dial(app: FastAPI, plex: FakePlex) -> None:
    """Every song, like Library Radio; the far ends of the energy dial leave out songs
    clearly the other way (by their artist's moods here)."""
    owner, sid = await owner_with_own_library(app)
    each = [keys(await preview(owner, sid, artists=[a], order="popular")) for a in (100, 101, 102)]
    everything = await preview(owner, sid, whole_library=True, order="popular")
    assert sorted(keys(everything)) == sorted(k for found in each for k in found)
    radiohead, other = set(each[0]), set(each[1])

    async with get_sessionmaker()() as db:
        plex_id = await db.scalar(select(UserServer.server_id).where(UserServer.id == sid))
        loud = Tag(server_id=plex_id, kind="mood", name="Aggressive")
        calm = Tag(server_id=plex_id, kind="mood", name="Peaceful")
        db.add_all([loud, calm])
        await db.flush()
        db.add_all([
            ItemTag(server_id=plex_id, rating_key=100, tag_id=loud.id),
            ItemTag(server_id=plex_id, rating_key=101, tag_id=calm.id),
        ])  # fmt: skip
        await db.commit()

    async def dialled(energy: int) -> set[int]:
        body = await preview(owner, sid, whole_library=True, dials={"energy": energy})
        return set(keys(body))

    assert radiohead <= await dialled(2) and not other & await dialled(2)
    assert other <= await dialled(-2) and not radiohead & await dialled(-2)
    # Not at the far end: everything, just likelier one way.
    assert await dialled(1) == set(keys(everything))


async def test_the_dials_go_by_the_tracks_own_sound(app: FastAPI, plex: FakePlex) -> None:
    """A track with a place on a dial (from our own analysis) is picked by it, whatever the
    words say; the heavy dial has only the places to go on."""
    owner, sid = await owner_with_own_library(app)
    everything = set(keys(await preview(owner, sid, whole_library=True, order="popular")))
    radiohead = keys(await preview(owner, sid, artists=[100], order="popular"))
    quiet, rest = radiohead[0], set(radiohead[1:])

    async with get_sessionmaker()() as db:
        plex_id = await db.scalar(select(UserServer.server_id).where(UserServer.id == sid))
        loud = Tag(server_id=plex_id, kind="mood", name="Aggressive")
        db.add(loud)
        await db.flush()
        db.add(ItemTag(server_id=plex_id, rating_key=100, tag_id=loud.id))
        # One of the "aggressive" artist's tracks is in fact among the calmest and softest.
        db.add(
            TrackAnalysis(
                server_id=plex_id, rating_key=quiet, audio_id="a", energy=-0.9, heavy=-0.8
            )
        )
        await db.commit()

    async def dialled(**dials: int) -> set[int]:
        return set(keys(await preview(owner, sid, whole_library=True, dials=dials)))

    assert quiet in await dialled(energy=-2) and not rest & await dialled(energy=-2)
    assert quiet not in await dialled(energy=2) and rest <= await dialled(energy=2)
    # Heavy: only the placed track can be clearly the other way.
    assert await dialled(heavy=2) == everything - {quiet}
    assert await dialled(heavy=-2) == everything == await dialled(heavy=1)


async def test_a_dial_of_the_servers_own_leans_the_pick(app: FastAPI, plex: FakePlex) -> None:
    """One of the server's own dials (made on the Sonic page) in a playlist: like heavy, by
    the tracks' places on it."""
    owner, sid = await owner_with_own_library(app)
    everything = keys(await preview(owner, sid, whole_library=True, order="popular"))
    dark, bright = everything[0], everything[1]
    async with get_sessionmaker()() as db:
        plex_id = await db.scalar(select(UserServer.server_id).where(UserServer.id == sid))
        for key, place in ((dark, -0.9), (bright, 0.9)):
            db.add(
                TrackAnalysis(
                    server_id=plex_id, rating_key=key, audio_id=str(key), own={"d1": place}
                )
            )
        await db.commit()

    async def dialled(turn: int, slug: str = "d1") -> list[int]:
        return keys(await preview(owner, sid, whole_library=True, own_dials={slug: turn}))

    # The far ends leave out what's clearly the other way; tracks without a place stay.
    assert set(await dialled(2)) == set(everything) - {dark}
    assert set(await dialled(-2)) == set(everything) - {bright}
    assert set(await dialled(1)) == set(everything) == set(await dialled(0))
    # A dial that's gone does nothing; more than eight, or past the ends, isn't taken.
    assert set(await dialled(2, slug="gone")) == set(everything)
    url = f"/api/servers/{sid}/playlists/preview"
    for own in ({"d1": 3}, {f"d{i}": 1 for i in range(9)}):
        bad = await owner.post(url, json={"own_dials": own}, headers=CSRF)
        assert bad.status_code == 422


async def test_a_playlists_songs(app: FastAPI, plex: FakePlex) -> None:
    """The songs of the last build, in the playlist's order, for its page."""
    owner, sid = await owner_with_own_library(app)
    base = f"/api/servers/{sid}/playlists"
    body = {"name": "Radiohead", "definition": {"artists": [100], "order": "popular"}}
    created = (await owner.post(base, json=body, headers=CSRF)).json()
    before = (await owner.get(f"{base}/{created['id']}/songs")).json()
    assert before == {"songs": [], "built": False}

    [built] = await run_queued_builds()
    assert built.status == "ok", built.error
    songs = (await owner.get(f"{base}/{created['id']}/songs")).json()
    assert songs["built"] is True
    assert [s["rating_key"] for s in songs["songs"]] == [301, 300, 303] == built.song_keys
    first = songs["songs"][0]
    assert (first["title"], first["artist"], first["artist_key"]) == (
        "Karma Police",
        "Radiohead",
        100,
    )
    assert first["album_key"] is not None and first["album"]

    # Someone else's playlist isn't found.
    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.get(f"{base}/{created['id']}/songs")).status_code in (403, 404)


async def test_adding_songs_to_a_playlist(app: FastAPI, plex: FakePlex) -> None:
    """The menu's "Add to a playlist": on the end in Plex at once (no rebuild, its order
    stays), and kept by later refreshes; ones it has or you can't see are left out."""
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/playlists"
    body = {"name": "Mine", "definition": {"artists": [100], "order": "popular"}}
    created = (await owner.post(base, json=body, headers=CSRF)).json()
    [built] = await run_queued_builds()
    items = plex.library.playlists[built.plex_playlist_key]["items"]
    assert items == [301, 300, 303]

    add = f"{base}/{created['id']}/songs"
    resp = await owner.post(add, json={"rating_keys": [304, 300, 304]}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert resp.json()["definition"]["tracks"] == [304, 300]  # (in Plex: only the new one)
    assert plex.library.playlists[built.plex_playlist_key]["items"] == [301, 300, 303, 304]
    assert resp.json()["status"] == "ok"  # nothing rebuilt
    # Again: nothing new, nothing sent.
    again = await owner.post(add, json={"rating_keys": [304]}, headers=CSRF)
    assert again.status_code == 200
    assert plex.library.playlists[built.plex_playlist_key]["items"] == [301, 300, 303, 304]
    missing = await owner.post(add, json={"rating_keys": [999_999]}, headers=CSRF)
    assert missing.status_code == 404
    other = await owner.post(f"{base}/9999/songs", json={"rating_keys": [304]}, headers=CSRF)
    assert other.status_code == 404


async def test_a_playlist_made_by_hand(app: FastAPI, plex: FakePlex) -> None:
    """Just tracks, in their order: they can be moved and taken out one by one, and one
    added goes on the end, all written at once. One made from rules can't be changed so."""
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/playlists"
    body = {
        "name": "By hand",
        "definition": {"tracks": [303, 300, 301], "order": "listed", "limit": None},
        "schedule": "manual",
    }
    created = (await owner.post(base, json=body, headers=CSRF)).json()
    assert created["by_hand"] is True
    [built] = await run_queued_builds()
    key = built.plex_playlist_key
    assert plex.library.playlists[key]["items"] == [303, 300, 301]

    songs = f"{base}/{created['id']}/songs"
    # Moved, and one taken out (one twice counts once; one that isn't there is left out).
    resp = await owner.put(songs, json={"rating_keys": [301, 303, 301, 999_999]}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert resp.json()["definition"]["tracks"] == [301, 303]
    assert resp.json()["status"] == "ok"
    assert plex.library.playlists[key]["items"] == [301, 303]
    listed = (await owner.get(songs)).json()["songs"]
    assert [s["rating_key"] for s in listed] == [301, 303]
    # One added from the menu: on the end, and listed at once.
    added = await owner.post(songs, json={"rating_keys": [304]}, headers=CSRF)
    assert added.status_code == 200, added.text
    assert plex.library.playlists[key]["items"] == [301, 303, 304]
    listed = (await owner.get(songs)).json()["songs"]
    assert [s["rating_key"] for s in listed] == [301, 303, 304]
    # None of them known: refused (a playlist isn't emptied this way).
    assert (
        await owner.put(songs, json={"rating_keys": [999_999]}, headers=CSRF)
    ).status_code == 404

    # One made from rules is changed by its rules.
    ruled = {"name": "Rules", "definition": {"artists": [100], "order": "popular"}}
    other = (await owner.post(base, json=ruled, headers=CSRF)).json()
    assert other["by_hand"] is False
    await run_queued_builds()
    refused = await owner.put(
        f"{base}/{other['id']}/songs", json={"rating_keys": [300]}, headers=CSRF
    )
    assert refused.status_code == 409
