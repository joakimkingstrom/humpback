"""A library of Humpback's own: the music folder's files, by their tags, in the tables a
Plex sync fills, with keys that don't depend on where the files are."""

from __future__ import annotations

import datetime as dt
import os
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, text, update

from humpback import own_import, own_library, take_in
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Artist,
    FileScan,
    ItemTag,
    Library,
    RadioStation,
    SimilarArtist,
    Tag,
    Track,
    UserItemState,
)
from tests.fakes import CSRF, FakePlex
from tests.test_files import OK_COMPUTER, make_audio, tag_flac
from tests.test_sync import owner_with_library

URL = "/api/own-library"
DUMMY = {"artist": "Portishead", "album": "Dummy", "date": "1994", "genre": "Trip Hop"}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "music"
    make_audio(root / "Radiohead" / "OK Computer" / "02 Paranoid Android.flac")
    tag_flac(
        root / "Radiohead" / "OK Computer" / "02 Paranoid Android.flac",
        title="Paranoid Android",
        tracknumber="2/12",
        musicbrainz_releasetrackid="11111111-1111-4111-8111-111111111111",
        musicbrainz_albumid="22222222-2222-4222-8222-222222222222",
        musicbrainz_albumartistid="a74b1b7f-71a5-4011-9441-d0b5e4122711",
        **OK_COMPUTER,
    )
    make_audio(root / "Radiohead" / "OK Computer" / "06 Karma Police.flac")
    tag_flac(
        root / "Radiohead" / "OK Computer" / "06 Karma Police.flac",
        title="Karma Police",
        tracknumber="6",
        musicbrainz_releasetrackid="33333333-3333-4333-8333-333333333333",
        musicbrainz_albumid="22222222-2222-4222-8222-222222222222",
        musicbrainz_albumartistid="a74b1b7f-71a5-4011-9441-d0b5e4122711",
        **OK_COMPUTER,
    )
    # No MusicBrainz ids: known by its names. And a guest on one track.
    make_audio(root / "Portishead" / "Dummy" / "11 Glory Box.flac")
    tag_flac(root / "Portishead" / "Dummy" / "11 Glory Box.flac", title="Glory Box", **DUMMY)
    make_audio(root / "Portishead" / "Dummy" / "01 Mysterons.flac")
    tag_flac(
        root / "Portishead" / "Dummy" / "01 Mysterons.flac",
        title="Mysterons",
        tracknumber="1",
        **DUMMY | {"artist": "Portishead feat. A Guest", "albumartist": "Portishead"},
    )
    # The same track twice (an MP3 beside the FLAC), an untagged file, and one that isn't music.
    shutil.copy(
        root / "Portishead" / "Dummy" / "11 Glory Box.flac",
        root / "Portishead" / "Dummy" / "11 Glory Box (copy).flac",
    )
    make_audio(root / "loose" / "A demo.flac")
    (root / "broken.flac").write_bytes(b"not audio at all")
    return root


async def _scanned(owner: Any, *, whole: bool = True) -> dict[str, Any]:
    """What the worker does with the queued scan. A first read is quick (the tags alone):
    `whole`, the rest is read after it, as when Get started is closed."""
    from humpback.worker import scan_music_files

    async with get_sessionmaker()() as db:
        queued = list(await db.scalars(select(FileScan.id).where(FileScan.status == "queued")))
    for scan_id in queued:
        await scan_music_files.func(scan_id=scan_id)
    found: dict[str, Any] = (await owner.get(URL)).json()
    if whole and found["tags_only"]:
        assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
        return await _scanned(owner)
    return found


async def _rows(sql: str, **values: Any) -> list[Any]:
    async with get_sessionmaker()() as db:
        return [tuple(row) for row in (await db.execute(text(sql), values)).all()]


@pytest.mark.db
async def test_the_folders_files_become_a_library(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    owner, _ = await owner_with_library(app, plex)
    assert (await owner.get(URL)).json()["folder"] is None
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 404
    bad = await owner.put(URL, json={"folder": "music"}, headers=CSRF)
    assert bad.status_code == 422

    put = await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert put.status_code == 200, put.text
    assert (put.json()["folder"], put.json()["scan_status"]) == (str(folder), "queued")
    found = await _scanned(owner)
    assert (found["scan_status"], found["scan_error"]) == ("succeeded", None)
    assert found["scan_progress"] == {}  # only filled while the folder is being read
    assert (found["artists"], found["albums"], found["tracks"]) == (3, 3, 5)

    artists = dict(
        await _rows(
            "SELECT a.title, a.mbid FROM artists a JOIN libraries s ON s.id = a.library_id"
            " WHERE s.kind = 'own'"
        )
    )
    assert artists == {
        "Radiohead": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
        "Portishead": None,
        "Unknown artist": None,
    }
    albums = await _rows(
        "SELECT al.title, ar.title, al.year, al.track_count, al.release_type FROM albums al"
        " JOIN libraries s ON s.id = al.library_id"
        " JOIN artists ar ON ar.library_id = al.library_id AND ar.item_key = al.artist_item_key"
        " WHERE s.kind = 'own' ORDER BY 1"
    )
    assert [tuple(a) for a in albums] == [
        ("Dummy", "Portishead", 1994, 2, "Album"),
        ("OK Computer", "Radiohead", 1997, 2, "Album"),
        ("Unknown album", "Unknown artist", None, 1, "Album"),
    ]
    tracks = await _rows(
        "SELECT t.title, t.number, t.original_title, t.file_path, t.file_format, t.duration_ms"
        " FROM tracks t JOIN libraries s ON s.id = t.library_id WHERE s.kind = 'own' ORDER BY 1"
    )
    assert [(t[0], t[1], t[2]) for t in tracks] == [
        ("A demo", None, None),  # (no tags: named by its file)
        ("Glory Box", None, None),
        ("Karma Police", 6, None),
        ("Mysterons", 1, "Portishead feat. A Guest"),
        ("Paranoid Android", 2, None),
    ]
    assert tracks[2][3] == str(folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac")
    assert tracks[2][4] == "flac" and 900 <= tracks[2][5] <= 1100
    # The copy isn't a track of its own, and each track's file knows which it is.
    files = dict(await _rows("SELECT path, item_key FROM media_files WHERE error IS NULL"))
    # (Of two copies the first by its path is the library's, the same one every scan.)
    assert files["Portishead/Dummy/11 Glory Box (copy).flac"] is not None
    assert files["Portishead/Dummy/11 Glory Box.flac"] is None
    # Genres come from the tags, on the album and its artist.
    genres = await _rows(
        "SELECT g.name, count(*) FROM item_tags i JOIN tags g ON g.id = i.tag_id"
        " JOIN libraries s ON s.id = i.library_id WHERE s.kind = 'own' GROUP BY 1 ORDER BY 1"
    )
    assert [tuple(g) for g in genres] == [("Rock", 2), ("Trip Hop", 2)]
    # Plex's library is as it was.
    plex_tracks = await _rows(
        "SELECT count(*) FROM tracks t JOIN libraries s ON s.id = t.library_id"
        " WHERE s.kind = 'plex'"
    )
    assert plex_tracks[0][0] == 6


@pytest.mark.db
async def test_a_setting_changed_while_the_scan_ends_is_applied_by_it(
    app: FastAPI, plex: FakePlex, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cover size changed after the scan began making covers: it makes them again, at the
    new size, before it's done."""
    from humpback import own_library

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    sizes: list[int] = []
    keep = own_library.keep_covers

    async def keep_covers(db: Any, server: Any, data_dir: Path) -> int:
        sizes.append(await own_library.cover_px(db))
        made = await keep(db, server, data_dir)
        if len(sizes) == 1:
            await own_library.set_cover_px(db, 600)  # (as an admin would, meanwhile)
            await db.commit()
        return made

    monkeypatch.setattr(own_library, "keep_covers", keep_covers)
    found = await _scanned(owner)
    assert found["scan_status"] == "succeeded"
    assert sizes == [1000, 600] and found["cover_px"] == 600


@pytest.mark.db
async def test_keys_survive_renaming_and_follow_what_is_there(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    sql = (
        "SELECT t.title, t.item_key FROM tracks t JOIN libraries s ON s.id = t.library_id"
        " WHERE s.kind = 'own'"
    )
    before = dict(await _rows(sql))

    # Files renamed and moved (with and without MusicBrainz ids): the same tracks.
    (folder / "Radiohead").rename(folder / "Radiohead (band)")
    dummy = folder / "Portishead" / "Dummy"
    (dummy / "01 Mysterons.flac").rename(dummy / "1 - Mysterons.flac")
    # One retitled, one deleted (its copy takes its place), one new.
    tag_flac(
        folder / "Radiohead (band)" / "OK Computer" / "06 Karma Police.flac",
        title="Karma Police (Remastered)",
    )
    (dummy / "11 Glory Box.flac").unlink()
    (folder / "loose" / "A demo.flac").unlink()
    make_audio(dummy / "02 Sour Times.flac")
    tag_flac(dummy / "02 Sour Times.flac", title="Sour Times", tracknumber="2", **DUMMY)

    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (2, 2, 5)
    after = dict(await _rows(sql))
    assert after["Paranoid Android"] == before["Paranoid Android"]
    assert after["Mysterons"] == before["Mysterons"]
    # (By its MusicBrainz track id, a new title is the same track; the copy of Glory Box
    # is the Glory Box that was.)
    assert after["Karma Police (Remastered)"] == before["Karma Police"]
    assert after["Glory Box"] == before["Glory Box"]
    assert after["Sour Times"] not in before.values()
    assert "A demo" not in after
    paths = dict(
        await _rows(
            "SELECT t.title, t.file_path FROM tracks t JOIN libraries s ON s.id = t.library_id"
            " WHERE s.kind = 'own'"
        )
    )
    assert paths["Glory Box"].endswith("11 Glory Box (copy).flac")
    assert "Radiohead (band)" in paths["Paranoid Android"]


def test_reading_identities() -> None:
    """Which files are the same artist, album and track, from tags alone."""

    def file(n: int, path: str, **tags: Any) -> tuple[int, str, int, float, int, dict[str, Any]]:
        return (n, path, 1, 100.0 + n, 1000, tags)

    found = own_library.read(
        [
            file(1, "a.flac", artist="The Beatles", album="Help!", title="Help!", date="1965"),
            file(
                2,
                "b.flac",
                artist="Beatles",
                artistsort="Beatles, The",
                album="Help!",
                albumsort="Help",
                title="Yesterday",
                titlesort="Yesterday (Help)",
                date="1965",
            ),
            # (The same title another year is another album: two called "Weezer".)
            file(3, "c.flac", artist="Beatles", album="Help!", title="Help!", date="1987"),
            # A compilation: one album, by its album artist, each track's own artist kept.
            file(
                4, "d.flac", albumartist="Various Artists", artist="ABBA", album="Hits", title="SOS"
            ),
            file(
                5,
                "e.flac",
                albumartist="Various Artists",
                artist="Blur",
                artistsort="Blur",  # (the track's artist, not the album's: not the album's sort)
                album="Hits",
                title="Tender",
            ),
        ],
        "/music",
    )
    assert sorted(a.title for a in found.artists.values()) == ["The Beatles", "Various Artists"]
    # An artist is sorted by what its files say it's sorted by, when they say.
    assert {a.title: a.sort for a in found.artists.values()} == {
        "The Beatles": "Beatles, The",
        "Various Artists": None,
    }
    # (So are albums and tracks.)
    assert sorted((a.title, a.year, a.sort) for a in found.albums.values()) == [
        ("Help!", 1965, "Help"),
        ("Help!", 1987, None),
        ("Hits", None, None),
    ]
    assert [t.row["title_sort"] for t in found.tracks.values() if t.row["title_sort"]] == [
        "Yesterday (Help)"
    ]
    assert sorted((a.title, a.year, a.tracks) for a in found.albums.values()) == [
        ("Help!", 1965, 2),
        ("Help!", 1987, 1),
        ("Hits", None, 2),
    ]
    assert sorted(t.row["original_title"] or "" for t in found.tracks.values()) == [
        "",
        "",
        "",
        "ABBA",
        "Blur",
    ]
    assert found.tracks and all(
        t.row["file_path"].startswith("/music/") for t in found.tracks.values()
    )


def test_genres_written_as_one_value_are_each_their_own() -> None:
    tags = {"artist": "Band", "album": "Record", "title": "Song", "track": 1}
    files = [
        (1, "a.flac", 1, 100.0, 1000, tags | {"genre": ["Indie Pop;Pop Rock; Trip Hop;"]}),
        (2, "b.flac", 1, 101.0, 1000, tags | {"title": "Other", "track": 2, "genre": ["Pop Rock"]}),
    ]
    found = own_library.read(files, "/m")
    [album] = found.albums.values()
    [artist] = found.artists.values()
    assert album.genres == artist.genres == {"Indie Pop", "Pop Rock", "Trip Hop"}


def test_half_tagged_files_are_joined() -> None:
    """One untagged album doesn't make a second artist, and an album tagged from two
    releases (or half tagged) in one folder is one album."""
    budgie, other = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    one, two = "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444"
    group, apart = "55555555-5555-4555-8555-555555555555", "66666666-6666-4666-8666-666666666666"

    def file(n: int, path: str, **tags: Any) -> tuple[int, str, int, float, int, dict[str, Any]]:
        return (n, path, 1, 100.0 + n, 1000, tags)

    def stage(n: int, release: str, group: str, folder: str = "Stage") -> Any:
        return file(
            n,
            f"{folder}/{n:02}.flac",
            artist="Budgie",
            album="The Stage",
            title=f"Song {n}",
            track=n % 10,
            musicbrainz_artistid=budgie,
            musicbrainz_albumid=release,
            musicbrainz_releasegroupid=group,
        )

    found = own_library.read(
        [
            stage(1, one, group),
            stage(2, one, group),
            stage(3, two, group),
            # Half tagged: this one has no ids at all.
            file(4, "Stage/04.flac", artist="budgie", album="The Stage", title="Song 4", track=4),
            # In another folder it stays the release its tags say, and its artist joins.
            file(5, "Loose/05.flac", artist="Budgie", album="Bandolier", title="Napoleon"),
        ],
        "/music",
    )
    assert [(a.title, a.mbid) for a in found.artists.values()] == [("Budgie", budgie)]
    assert sorted((a.title, a.mbid, a.tracks) for a in found.albums.values()) == [
        ("Bandolier", None, 1),
        ("The Stage", one, 4),
    ]

    # Not joined: another release group, the same place twice, or a name two artists have.
    found = own_library.read(
        [
            stage(1, one, group),
            stage(2, two, apart),
            stage(11, one, group, "Again"),
            stage(1, two, group, "Twice"),
            stage(21, one, group, "Twice"),
            file(8, "x.flac", artist="Budgie", album="X", musicbrainz_artistid=other),
            file(9, "y.flac", artist="Budgie", album="Y"),
        ],
        "/music",
    )
    assert sorted((a.mbid or "", a.tracks) for a in found.albums.values() if a.mbid) == [
        (one, 3),
        (two, 2),
    ]
    assert len(found.artists) == 3


@pytest.mark.db
async def test_everyone_sees_it_with_the_covers_from_the_files(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """Each person has a connection to the library and sees all of it, like a Plex library
    of their own; covers are the pictures in the files and beside them."""
    from mutagen.flac import FLAC, Picture

    from tests.fakes import sign_in
    from tests.test_files import picture_bytes

    # An embedded cover on one OK Computer track, a cover.jpg for Dummy, and an artist.jpg.
    audio = FLAC(folder / "Radiohead" / "OK Computer" / "02 Paranoid Android.flac")
    front = Picture()
    front.type, front.mime, front.data = 3, "image/png", picture_bytes(1600, 1600)
    audio.add_picture(front)
    audio.save()
    (folder / "Portishead" / "Dummy" / "cover.jpg").write_bytes(
        picture_bytes(200, 200, "JPEG", "blue")
    )
    (folder / "Portishead" / "artist.jpg").write_bytes(picture_bytes(120, 120, "JPEG", "green"))

    owner, plex_sid = await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    assert [s["kind"] for s in (await owner.get("/api/libraries")).json()] == ["plex"]
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)

    # The owner (an admin) and the friend each have it, beside Plex's; it can't be left.
    servers = (await owner.get("/api/libraries")).json()
    assert [(s["kind"], s["is_owner"]) for s in servers] == [("plex", True), ("own", True)]
    theirs = (await friend.get("/api/libraries")).json()
    assert [(s["kind"], s["is_owner"], s["music_section_keys"]) for s in theirs] == [
        ("own", False, ["1"])
    ]
    sid = theirs[0]["id"]
    assert (await friend.delete(f"/api/libraries/{sid}", headers=CSRF)).status_code == 409
    sections = (await friend.get(f"/api/libraries/{sid}/sections")).json()
    assert [(s["key"], s["selected"]) for s in sections] == [("1", True)]
    # (It's read from the folder, not synced from Plex.)
    sync = await friend.post(f"/api/libraries/{sid}/sync", json={"kind": "full"}, headers=CSRF)
    assert sync.status_code == 409
    counts = (await friend.get(f"/api/libraries/{sid}/sync")).json()["counts"]
    assert (counts["artists"], counts["albums"], counts["tracks"]) == (3, 3, 5)

    artists = (await friend.get(f"/api/libraries/{sid}/library/artists")).json()["items"]
    assert [a["title"] for a in artists] == ["Portishead", "Radiohead", "Unknown artist"]
    albums = {
        a["title"]: a
        for a in (await friend.get(f"/api/libraries/{sid}/library/albums")).json()["items"]
    }
    assert set(albums) == {"Dummy", "OK Computer", "Unknown album"}
    # Covers: the embedded one, the folder's, and none; the artist's picture from artist.jpg.
    assert albums["Unknown album"]["thumb"] is None
    by_name = {a["title"]: a["thumb"] for a in artists}
    assert by_name["Radiohead"] is None and by_name["Portishead"].startswith("/own/")
    image = f"/api/libraries/{sid}/image"
    for title, small, big in (("OK Computer", 300, 1000), ("Dummy", 200, 200)):
        thumb = albums[title]["thumb"]
        assert thumb.startswith("/own/")
        for size, side in ((128, small), (1000, big)):
            got = await friend.get(image, params={"path": thumb, "size": size})
            assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
            from io import BytesIO

            from PIL import Image

            assert Image.open(BytesIO(got.content)).size == (side, side)
    # Kept as large as they are, when the admin says so: made again by the scan that starts.
    assert (await owner.get(URL)).json()["cover_px"] == 1000
    bad = await owner.put(f"{URL}/settings", json={"cover_px": 1234}, headers=CSRF)
    assert bad.status_code == 422
    # (Changed by itself, without pointing the library anywhere: a scan starts that applies it,
    # and changing it again while that one waits starts no other.)
    put = await owner.put(f"{URL}/settings", json={"cover_px": 600}, headers=CSRF)
    assert put.json()["cover_px"] == 600 and put.json()["scan_status"] == "queued"
    put = await owner.put(f"{URL}/settings", json={"cover_px": 0}, headers=CSRF)
    assert put.json()["cover_px"] == 0
    async with get_sessionmaker()() as db:
        waiting = await db.scalar(
            select(func.count()).select_from(FileScan).where(FileScan.status == "queued")
        )
    assert waiting == 1
    await _scanned(owner)
    assert (await owner.get(URL)).json()["cover_px"] == 0  # (not put back by the scan)
    full = await friend.get(image, params={"path": albums["OK Computer"]["thumb"], "size": 1000})
    assert Image.open(BytesIO(full.content)).size == (1600, 1600)
    for size, side in ((128, 300), (600, 600)):  # (smaller where less is asked for)
        less = await friend.get(
            image, params={"path": albums["OK Computer"]["thumb"], "size": size}
        )
        assert Image.open(BytesIO(less.content)).size == (side, side)
    missing = await friend.get(image, params={"path": "/own/" + "0" * 40})
    assert missing.status_code == 404
    assert (await friend.get(image, params={"path": "/own/../x"})).status_code == 400
    # A track has its file's cover, else its album's.
    tracks = dict(
        await _rows(
            "SELECT t.title, t.thumb FROM tracks t JOIN libraries s ON s.id = t.library_id"
            " WHERE s.kind = 'own'"
        )
    )
    assert tracks["Karma Police"] == tracks["Paranoid Android"] == albums["OK Computer"]["thumb"]
    assert tracks["A demo"] is None

    # Someone who comes after the scan is connected when they first look; what a later scan
    # finds is shown to everyone.
    make_audio(folder / "Portishead" / "Dummy" / "02 Sour Times.flac")
    tag_flac(folder / "Portishead" / "Dummy" / "02 Sour Times.flac", title="Sour Times", **DUMMY)
    await owner.post(f"{URL}/scan", headers=CSRF)
    await _scanned(owner)
    counts = (await friend.get(f"/api/libraries/{sid}/sync")).json()["counts"]
    assert counts["tracks"] == 6
    # Plex's library is the owner's still, and nothing of Plex's is asked about this one.
    assert (await owner.get(f"/api/libraries/{plex_sid}/sync")).json()["counts"]["tracks"] == 6


@pytest.mark.db
async def test_plex_only_jobs_leave_it_alone(app: FastAPI, plex: FakePlex, folder: Path) -> None:
    from humpback.worker import capture_connections

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        assert all(conn.library_id != own.id for conn in await capture_connections(db))
    runs = await _rows(
        "SELECT count(*) FROM sync_runs r JOIN library_connections us ON us.id = r.connection_id"
        " WHERE us.connection_kind = 'own'"
    )
    assert runs[0][0] == 0


@pytest.mark.db
async def test_ratings_and_plays_come_over_from_plex(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert (await _scanned(owner))["scan_status"] == "succeeded"
    servers = dict(await _rows("SELECT kind, id FROM libraries"))
    theirs, ours = servers["plex"], servers["own"]

    carried = (
        "SELECT t.title, s.user_rating, s.view_count FROM user_item_state s"
        " JOIN tracks t ON t.library_id = s.library_id AND t.item_key = s.item_key"
        " WHERE s.library_id = :sid AND (s.user_rating IS NOT NULL OR s.view_count > 0)"
    )

    async def had(sid: int) -> dict[str, tuple[Any, ...]]:
        async with get_sessionmaker()() as db:
            rows = await db.execute(text(carried), {"sid": sid})
            return {title: (rating, plays) for title, rating, plays in rows}

    there = await had(theirs)
    # (What the fake Plex has that the folder has too, by its names: nothing ties the paths.)
    here = {r[0] for r in await _rows(f"SELECT title FROM tracks WHERE library_id = {ours}")}  # noqa: S608
    shared = {title: on for title, on in there.items() if title in here}
    assert shared and await had(ours) == {}

    # Two playlists in Plex: one with a track that's here too, one with none of them.
    plex_keys = dict(
        await _rows(f"SELECT title, item_key FROM tracks WHERE library_id = {theirs}")  # noqa: S608
    )
    one_here = next(iter(shared))
    not_here = next(title for title in plex_keys if title not in here)
    token = "srv-owner"
    plex.library.playlists[901] = {
        "token": token,
        "title": "Road trip",
        "summary": "For the car",
        "items": [plex_keys[not_here], plex_keys[one_here]],
    }
    plex.library.playlists[902] = {
        "token": token,
        "title": "Nothing here",
        "summary": "",
        "items": [plex_keys[not_here]],
    }

    # Stations the owner made for the Plex library: one from an artist that's here too (and
    # never playing a track that's here, nor a genre that isn't), one from a track that isn't
    # here, one from a playlist, and a ready-made one.
    artist = (
        await _rows(
            f"SELECT artist_item_key FROM tracks WHERE library_id = {theirs}"  # noqa: S608
            f" AND item_key = {plex_keys[one_here]}"
        )
    )[0][0]

    def spec(kind: str, ref: int | None, left_out: list[dict[str, Any]] | None = None) -> Any:
        return {"source": {"kind": kind, "ref": ref, "name": "It"}, "left_out": left_out or []}

    async with get_sessionmaker()() as db:
        connection = await db.scalar(
            text("SELECT id FROM library_connections WHERE library_id = :s"), {"s": theirs}
        )
        left_out = [
            {"kind": "artist", "key": artist, "name": "Them"},
            {"kind": "artist", "key": 999999, "name": "Not here"},
            {"kind": "mood", "key": 1, "name": "A mood only Plex has"},
        ]
        for name, kind, ref, ready in (
            ("From an artist", "artist", artist, None),
            ("From nowhere", "song", plex_keys[not_here], None),
            ("From a playlist", "playlist", 1, None),
            ("Rediscover", "rediscover", None, "rediscover"),
        ):
            db.add(
                RadioStation(
                    connection_id=connection,
                    name=name,
                    spec=spec(kind, ref, left_out if kind == "artist" else None),
                    rules={},
                    ready_made=ready,
                )
            )
        # (And what Plex says that artist is similar to: one that's here too, one that isn't.)
        await db.execute(delete(SimilarArtist).where(SimilarArtist.library_id == theirs))
        for at, name in enumerate(("Portishead", "Somebody Else")):
            db.add(SimilarArtist(library_id=theirs, artist_item_key=artist, position=at, name=name))
        # (An artist in Plex none of whose tracks are paired, with the name of one here.)
        its_name = await db.scalar(
            select(Artist.title).where(Artist.library_id == theirs, Artist.item_key == artist)
        )
        other = await db.scalar(
            select(Artist.title).where(Artist.library_id == ours, Artist.title != its_name)
        )
        assert other is not None
        db.add(
            Artist(
                library_id=theirs, item_key=987654, section_key="1", title=other.upper(),
                last_seen_at=dt.datetime.now(dt.UTC),
            )
        )  # fmt: skip
        db.add(SimilarArtist(library_id=theirs, artist_item_key=987654, position=0, name="Tricky"))
        # (And what Plex knew about the music: a mood on that artist, and its album live.)
        await db.execute(
            text("UPDATE tracks SET popularity = 5000 WHERE library_id = :s AND item_key = :t"),
            {"s": theirs, "t": plex_keys[one_here]},
        )
        await db.execute(
            text("UPDATE artists SET summary = 'Formed in Bristol.' WHERE library_id = :s"
                 " AND item_key = :a"),
            {"s": theirs, "a": artist},
        )  # fmt: skip
        mood = Tag(library_id=theirs, kind="mood", name="Brooding")
        db.add(mood)
        await db.flush()
        db.add(ItemTag(library_id=theirs, item_key=artist, tag_id=mood.id))
        await db.execute(
            text(
                "UPDATE albums SET release_type = 'Live' WHERE library_id = :s AND item_key ="
                " (SELECT album_item_key FROM tracks WHERE library_id = :s AND item_key = :t)"
            ),
            {"s": theirs, "t": plex_keys[one_here]},
        )
        await db.execute(
            text(
                "UPDATE albums SET studio = 'Go! Beat', critic_rating = 9.0"
                " WHERE library_id = :s AND item_key ="
                " (SELECT album_item_key FROM tracks WHERE library_id = :s AND item_key = :t)"
            ),
            {"s": theirs, "t": plex_keys[one_here]},
        )
        await db.execute(
            text("UPDATE tracks SET added_at = now() - interval '2 years' WHERE library_id = :s"),
            {"s": theirs},
        )
        await db.commit()

    assert (await owner.post(f"{URL}/import/{ours}", headers=CSRF)).status_code == 404
    done = await owner.post(f"{URL}/import/{theirs}", headers=CSRF)
    assert done.status_code == 200, done.text
    found = done.json()
    assert found["stations"] == 1
    # (Every name Plex lists, in its order; and by the artist's name where no track pairs.)
    assert found["similar"] == 2
    # A rating that came over is one rating, not one in each library.
    here = (
        await _rows(
            "SELECT count(*) FILTER (WHERE item_type = 'track'), count(*) FROM user_item_state"
            " WHERE library_id = :ours AND user_rating > 0",
            ours=ours,
        )
    )[0]
    both = (await _rows("SELECT count(*) FROM user_item_state WHERE user_rating > 0"))[0][0]
    shown = (await owner.get("/api/auth/me/profile")).json()
    assert (shown["rated_tracks"], shown["ratings"]) == tuple(here) and 0 < here[1] < both
    # The artist's mood and the album's kind came too, and reading the folder again keeps them.
    assert found["about"] >= 2
    about = (
        "SELECT (SELECT count(*) FROM item_tags i JOIN tags t ON t.id = i.tag_id"
        " WHERE i.library_id = :ours AND t.kind = 'mood' AND t.name = 'Brooding'),"
        " (SELECT count(*) FROM albums WHERE library_id = :ours AND release_type = 'Live')"
    )
    assert await _rows(about, ours=ours) == [(1, 1)]
    # ...and how popular Plex says the track is: its album and artist follow from it.
    assert found["popular"] >= 1
    popular = (
        "SELECT (SELECT count(*) FROM tracks WHERE library_id = :ours AND popularity = 5000),"
        " (SELECT count(*) FROM albums WHERE library_id = :ours AND popularity >= 5000),"
        " (SELECT count(*) FROM artists WHERE library_id = :ours AND popularity >= 5000)"
    )
    assert await _rows(popular, ours=ours) == [(1, 1, 1)]
    async with get_sessionmaker()() as db:
        own = await db.get(Library, ours)
        assert own is not None
        await take_in.retake(db, own)
    assert await _rows(about, ours=ours) == [(1, 1)]
    assert await _rows(popular, ours=ours) == [(1, 1, 1)]
    # ...and when things were added to Plex, the album's label and its critic rating (the
    # files hold none of these: reading the folder again keeps them too).
    facts = (
        "SELECT (SELECT count(*) FROM tracks o JOIN brought_facts b USING (library_id, item_key)"
        "         WHERE o.library_id = :ours AND o.added_at = b.added_at),"
        " (SELECT count(*) FROM tracks WHERE library_id = :ours"
        "   AND added_at < now() - interval '1 year'),"
        " (SELECT count(*) FROM albums WHERE library_id = :ours AND studio = 'Go! Beat'),"
        " (SELECT count(*) FROM albums WHERE library_id = :ours AND critic_rating = 9.0)"
    )
    got = (await _rows(facts, ours=ours))[0]
    assert got[0] >= 1 and got[0] == got[1] and got[2:] == (1, 1), got
    # Reading the folder again with nothing new writes nothing: the rows from the files are
    # compared with what was brought on them, and the genres with those there (a row written
    # again moves: its ctid changes).
    written = (
        "SELECT (SELECT array_agg(ctid::text ORDER BY ctid) FROM tracks WHERE library_id = :ours),"
        " (SELECT array_agg(ctid::text ORDER BY ctid) FROM albums WHERE library_id = :ours),"
        " (SELECT array_agg(ctid::text ORDER BY ctid) FROM artists WHERE library_id = :ours),"
        " (SELECT array_agg(ctid::text ORDER BY ctid) FROM item_tags WHERE library_id = :ours)"
    )
    async with get_sessionmaker()() as db:
        own = await db.get(Library, ours)
        assert own is not None
        await own_library.build(db, own)
        await db.commit()
        before = await _rows(written, ours=ours)
        await own_library.build(db, own)
        await db.commit()
    assert await _rows(written, ours=ours) == before
    assert (await _rows(facts, ours=ours))[0] == got
    # ...and the artist's biography.
    bio = "SELECT count(*) FROM artists WHERE library_id = :ours AND summary = 'Formed in Bristol.'"
    assert await _rows(bio, ours=ours) == [(1,)]
    assert await _rows(
        "SELECT s.name, a.title = :other FROM similar_artists s JOIN artists a"
        " ON a.library_id = s.library_id AND a.item_key = s.artist_item_key"
        " WHERE s.library_id = :ours ORDER BY 2, s.position",
        other=other,
        ours=ours,
    ) == [("Portishead", False), ("Somebody Else", False), ("Tricky", True)]
    came = await _rows(
        "SELECT r.name, r.spec, a.title, r.ready_made FROM radio_stations r"
        " JOIN library_connections us ON us.id = r.connection_id"
        " JOIN libraries s ON s.id = us.library_id AND s.kind = 'own'"
        " JOIN artists a ON a.library_id = us.library_id"
        " AND a.item_key = (r.spec->'source'->>'ref')::bigint"
    )
    their_artist = (
        await _rows(
            f"SELECT title FROM artists WHERE library_id = {theirs} AND item_key = {artist}"  # noqa: S608
        )
    )[0][0]
    assert [(row[0], row[2], row[3]) for row in came] == [("From an artist", their_artist, None)]
    assert [(item["kind"], item["key"]) for item in came[0][1]["left_out"]] == [
        ("artist", came[0][1]["source"]["ref"])
    ]
    assert found["matched"] == 3 and found["tracks"] == 6
    # The three that are no track here are listed, by Plex's names, a page at a time.
    left = (await owner.get(f"{URL}/import/{theirs}/unpaired", params={"limit": 2})).json()
    assert left["total"] == 3 and len(left["items"]) == 2
    assert all(t["title"] and t["artist"] for t in left["items"])
    assert (await owner.get(f"{URL}/import/{ours}/unpaired")).status_code == 404
    assert found["playlists"] == 1
    made = await _rows(
        "SELECT p.title, p.summary, t.title FROM own_playlists p JOIN tracks t"
        " ON t.library_id = p.library_id AND t.item_key = (p.track_keys->>0)::bigint"
    )
    assert [tuple(row) for row in made] == [("Road trip", "For the car", one_here)]
    # (With its picture, as Plex had it.)
    [(playlist, pictured)] = await _rows("SELECT id, pictured_at FROM own_playlists")
    poster = get_settings().data_dir / "own-playlists" / f"{playlist}.jpg"
    assert pictured is not None and poster.read_bytes()[:2] == b"\xff\xd8"
    assert await had(ours) == shared
    assert found["ratings"] >= sum(1 for rating, _ in shared.values() if rating is not None)

    # A rating made here since stays; running it again changes nothing else.
    key = (
        await _rows(
            "SELECT item_key FROM tracks t JOIN libraries s ON s.id = t.library_id"
            " WHERE s.kind = 'own' AND t.title = 'Karma Police'"
        )
    )[0][0]
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "UPDATE user_item_state SET user_rating = 3 WHERE library_id = :s AND item_key = :k"
            ),
            {"s": ours, "k": key},
        )
        await db.commit()
    # What came is remembered, for the import's window to pick up where it was left.
    last = (await owner.get(f"{URL}/import")).json()
    assert last["library_id"] == theirs and last["at"]
    assert (last["matched"], last["ratings"]) == (done.json()["matched"], done.json()["ratings"])
    assert last["pictures_done"] is (done.json()["pictures"] == 0)
    again = (await owner.post(f"{URL}/import/{theirs}", headers=CSRF)).json()
    assert (again["ratings"], again["played"], again["playlists"]) == (0, 0, 0)
    # A playlist that came before pictures did gets its picture when the import is run again.
    poster.unlink()
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE own_playlists SET pictured_at = NULL"))
        await db.commit()
    late = await owner.post(f"{URL}/import/{theirs}", json={"parts": ["playlists"]}, headers=CSRF)
    assert late.json()["playlists"] == 0 and poster.is_file()
    assert (await _rows("SELECT pictured_at FROM own_playlists"))[0][0] is not None
    # Only the parts asked for come: with just the stations named, nothing else is looked at.
    some = await owner.post(f"{URL}/import/{theirs}", json={"parts": ["stations"]}, headers=CSRF)
    assert some.status_code == 200, some.text
    assert some.json()["parts"] == ["stations"]
    assert (some.json()["pictures"], some.json()["matched"] > 0) == (0, True)
    assert again["parts"] == [
        "ratings", "plays", "playlists", "stations", "similar", "about", "pictures",
    ]  # fmt: skip
    odd = await owner.post(f"{URL}/import/{theirs}", json={"parts": ["lyrics"]}, headers=CSRF)
    assert odd.status_code == 422
    assert again["stations"] == 0
    assert (await had(ours))["Karma Police"][0] == 3
    assert await had(theirs) == there

    # Artists' pictures come afterwards (the worker's job, done here by hand): Plex's picture
    # of each artist that's here too, and the large one behind their page.
    assert found["pictures"] >= 1
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE artists SET art = '/library/metadata/1/art/1' WHERE library_id = :s"),
            {"s": theirs},
        )
        await db.commit()
    before = plex.library.requests["photo"]
    async with httpx.AsyncClient() as http, get_sessionmaker()() as db:
        own, their = await db.get(Library, ours), await db.get(Library, theirs)
        assert own and their
        brought = await own_import.pictures_from_plex(db, get_settings(), http, own, their)
        assert brought == found["pictures"]
        assert plex.library.requests["photo"] == before + 2 * brought
        # (Nothing is fetched twice.)
        assert await own_import.pictures_from_plex(db, get_settings(), http, own, their) == 0
    pictures = "SELECT thumb, art FROM artists WHERE library_id = {} AND art IS NOT NULL"
    shown = await _rows(pictures.format(ours))
    assert len(shown) == brought
    assert all(thumb.startswith("/own/") and art.startswith("/own/") for thumb, art in shown)
    mine = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    page = await owner.get(
        f"/api/libraries/{mine}/image", params={"path": shown[0][1], "size": 1600}
    )
    assert page.status_code == 200, (page.text, shown[0])
    assert page.headers["content-type"].startswith("image/")
    # Reading the music folder again makes the library's rows again, and keeps the pictures.
    await owner.post(f"{URL}/scan", headers=CSRF)
    assert (await _scanned(owner))["scan_status"] == "succeeded"
    assert sorted(map(tuple, await _rows(pictures.format(ours)))) == sorted(map(tuple, shown))
    assert (await owner.post(f"{URL}/import/{theirs}", headers=CSRF)).json()["pictures"] == 0

    # An artist.jpg in the music folder comes first, unless Plex's pictures are chosen to.
    from tests.fakes import sample_image

    for name in ("Radiohead", "Portishead"):
        (folder / name / "artist.jpg").write_bytes(sample_image("JPEG", (200, 200)))
    await owner.post(f"{URL}/scan", headers=CSRF)
    assert (await _scanned(owner))["artist_pictures"] == "folder"
    from_plex = {thumb for thumb, _ in shown}
    assert not from_plex & {thumb for thumb, _ in await _rows(pictures.format(ours))}
    chosen = await owner.put(f"{URL}/settings", json={"artist_pictures": "plex"}, headers=CSRF)
    assert chosen.status_code == 200, chosen.text
    assert (await _scanned(owner))["artist_pictures"] == "plex"
    assert {thumb for thumb, _ in await _rows(pictures.format(ours))} == from_plex


@pytest.mark.db
async def test_someone_brings_over_their_own_ratings_and_plays(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """Anyone who's connected the Plex server brings over their own ratings and plays: only
    theirs, and nothing else."""
    from tests.fakes import sign_in
    from tests.test_sync import connect, run_queued_syncs

    owner, _ = await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert (await _scanned(owner))["scan_status"] == "succeeded"
    servers = dict(await _rows("SELECT kind, id FROM libraries"))
    theirs, ours = servers["plex"], servers["own"]
    # The friend rated a track in Plex that's in the folder too.
    title, key = (
        await _rows(
            "SELECT p.title, p.item_key FROM tracks p JOIN tracks o ON o.title = p.title"  # noqa: S608
            f" WHERE p.library_id = {theirs} AND o.library_id = {ours} LIMIT 1"
        )
    )[0]
    plex.library.state["srv-friend"] = {key: {"userRating": 8.0, "viewCount": 3}}

    # Not theirs to bring until they've connected the server.
    mine = f"{URL}/import/{theirs}/mine"
    assert (await friend.post(mine, headers=CSRF)).status_code == 404
    await connect(friend)
    await run_queued_syncs()

    carried = (
        "SELECT u.is_admin, t.title, s.user_rating, s.view_count FROM user_item_state s"  # noqa: S608
        " JOIN users u ON u.id = s.user_id"
        " JOIN tracks t ON t.library_id = s.library_id AND t.item_key = s.item_key"
        f" WHERE s.library_id = {ours} AND (s.user_rating IS NOT NULL OR s.view_count > 0)"
    )
    assert await _rows(carried) == []
    done = await friend.post(mine, headers=CSRF)
    assert done.status_code == 200, done.text
    assert done.json()["matched"] > 0
    assert (done.json()["ratings"], done.json()["played"]) == (1, 1)
    # Theirs, on the track here; the owner's ratings in Plex stayed there.
    assert [tuple(row) for row in await _rows(carried)] == [(False, title, 8.0, 3)]
    # Again: nothing more. Only the ratings, or only the plays, when asked.
    again = await friend.post(mine, json={"parts": ["ratings"]}, headers=CSRF)
    assert (again.json()["ratings"], again.json()["played"]) == (0, 0)
    assert (await friend.post(mine, json={"parts": ["pictures"]}, headers=CSRF)).status_code == 422
    # The whole import is still the admin's.
    assert (await friend.post(f"{URL}/import/{theirs}", headers=CSRF)).status_code == 403


def test_tracks_pair_by_their_files_first() -> None:
    from humpback import own_import
    from humpback.db.models import Library

    plex = Library(library_path_prefix="/data/music", local_path_prefix="/music")
    theirs = [
        (1, "/data/music/A/One.flac", "a", "one", "Album", 10, 20),
        (2, "/data/music/A/Two.flac", "a", "two", "Album", 10, 20),
        (3, "/elsewhere/Three.flac", "a", "three", "Album", 10, 20),
        (4, "/elsewhere/Live.flac", "a", "live", "Album", 10, 20),
        (5, "/elsewhere/Live (2).flac", "a", "live", "Album", 10, 20),
    ]
    ours = [
        (101, "/music/A/One.flac", "a", "renamed since", "Album", 110, 120),
        (102, "/music/A/Two.flac", "a", "two", "Album", 110, 120),
        (103, "/music/A/Three.flac", "a", "three", "Album", 110, 120),
        (104, "/music/A/Live.flac", "a", "live", "Album", 110, 120),
    ]
    pairs = own_import.pair(plex, theirs, ours)
    # By the file where the folders map; by the names where that's one track on each side
    # (two "live" there could be either, so neither).
    assert pairs == {1: 101, 2: 102, 3: 103}
    assert own_import._parents(pairs, theirs, ours, 5) == {10: 110}
    assert own_import._parents(pairs, theirs, ours, 6) == {20: 120}


@pytest.mark.db
async def test_a_second_folder_makes_one_library(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """Two music folders are one library: an artist in both is one artist, the same track
    of the same release is the first folder's file, and another release is another album."""
    from humpback import music_folders

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert (await _scanned(owner))["tracks"] == 5

    more = tmp_path / "more"
    karma = "Radiohead/OK Computer/06 Karma Police.flac"  # the same path as in the first
    make_audio(more / karma)
    tag_flac(
        more / karma,
        title="Karma Police",
        tracknumber="6",
        musicbrainz_releasetrackid="33333333-3333-4333-8333-333333333333",
        musicbrainz_albumid="22222222-2222-4222-8222-222222222222",
        musicbrainz_albumartistid="a74b1b7f-71a5-4011-9441-d0b5e4122711",
        **OK_COMPUTER,
    )
    reissue = "Radiohead/OK Computer (reissue)/06 Karma Police.flac"
    make_audio(more / reissue)
    tag_flac(
        more / reissue,
        title="Karma Police",
        tracknumber="6",
        musicbrainz_releasetrackid="44444444-4444-4444-8444-444444444444",
        musicbrainz_albumid="55555555-5555-4555-8555-555555555555",
        musicbrainz_albumartistid="a74b1b7f-71a5-4011-9441-d0b5e4122711",
        **OK_COMPUTER,
    )
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(
        more / "Portishead" / "Third" / "01 Silence.flac",
        title="Silence",
        **DUMMY | {"album": "Third", "date": "2008"},
    )
    for bad in (str(folder), str(folder / "Radiohead"), str(tmp_path), "more"):
        refused = await owner.post(f"{URL}/folders", json={"path": bad}, headers=CSRF)
        assert refused.status_code == 422, bad
    added = await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    assert added.status_code == 201, added.text
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        first, second = await music_folders.of(db, own.id)
        assert (second.name, second.position, second.scan_auto, second.tag_editing) == (
            "more",
            1,
            True,
            False,
        )
        first_id, second_id = first.id, second.id
        # (The scan it started is of that folder alone: after the first folder's quick
        # read and then its full one.)
        assert list(await db.scalars(select(FileScan.folder_id).order_by(FileScan.id))) == [
            None,
            None,
            second_id,
        ]

    found = await _scanned(owner)
    assert (found["scan_status"], found["scan_error"]) == ("succeeded", None)
    # No new artist; two more albums (the reissue, Third); two more tracks (the same track
    # of the same release isn't one).
    assert (found["artists"], found["albums"], found["tracks"]) == (3, 5, 7)
    files = "SELECT folder_id, count(*) FROM media_files GROUP BY 1 ORDER BY 1"
    assert [tuple(r) for r in await _rows(files)] == [(first_id, 7), (second_id, 3)]
    assert [(f["id"], f["name"], f["path"], f["files"]) for f in found["folders"]] == [
        (first_id, "music", str(folder), 7),
        (second_id, "more", str(more), 3),
    ]
    where = await _rows(
        "SELECT t.file_path FROM tracks t JOIN libraries s ON s.id = t.library_id"
        " WHERE s.kind = 'own' AND t.title IN ('Karma Police', 'Silence')"
    )
    assert sorted(path for (path,) in where) == sorted(
        [str(folder / karma), str(more / reissue), str(more / "Portishead/Third/01 Silence.flac")]
    )

    # A folder that isn't there stops the scan before anything is read: its tracks stay.
    shutil.move(str(more), str(tmp_path / "away"))
    await owner.post(f"{URL}/scan", headers=CSRF)
    failed = await _scanned(owner)
    assert failed["scan_status"] == "failed" and "doesn't exist" in failed["scan_error"]
    assert failed["tracks"] == 7
    # Taken out of the library, its files' rows go, and the scan that follows takes its
    # tracks out. The last folder there is can't be.
    assert (await owner.delete(f"{URL}/folders/0", headers=CSRF)).status_code == 422
    gone = await owner.delete(f"{URL}/folders/{second_id}", headers=CSRF)
    assert gone.status_code == 200, gone.text
    after = await _scanned(owner)
    assert (after["tracks"], [f["id"] for f in after["folders"]]) == (5, [first_id])
    last = await owner.delete(f"{URL}/folders/{first_id}", headers=CSRF)
    assert last.status_code == 422 and "only folder" in last.json()["detail"]
    # One folder scanned by itself.
    assert (await owner.post(f"{URL}/folders/0/scan", headers=CSRF)).status_code == 404
    await owner.post(f"{URL}/folders/{first_id}/scan", headers=CSRF)
    assert (await _scanned(owner))["tracks"] == 5


@pytest.mark.db
async def test_a_folder_added_during_a_scan_is_read_after_it(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """Get started: another folder can be added while the first is being read. Its own scan
    waits for that one (one that hasn't started yet reads it anyway)."""
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    more = tmp_path / "more"
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(more / "Portishead" / "Third" / "01 Silence.flac", title="Silence", **DUMMY)
    other = tmp_path / "other"
    make_audio(other / "Portishead" / "Roseland" / "01 Humming.flac")
    tag_flac(other / "Portishead" / "Roseland" / "01 Humming.flac", title="Humming", **DUMMY)

    async def scans() -> list[Any]:
        return await _rows("SELECT folder_id, status FROM file_scans ORDER BY id")

    async def mark(sql: str) -> None:
        async with get_sessionmaker()() as db:
            await db.execute(text(sql))
            await db.commit()

    # Not started yet: it reads the new folder too.
    added = await owner.post(f"{URL}/folders", json={"path": str(other)}, headers=CSRF)
    assert added.status_code == 201, added.text
    assert await scans() == [(None, "queued")]
    # Under way: the new folder's scan waits behind it.
    await mark("UPDATE file_scans SET status = 'running'")
    added = await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    assert added.status_code == 201, added.text
    two = added.json()["folders"][-1]["id"]
    assert await scans() == [(None, "running"), (two, "queued")]
    # (What's shown is the scan being read; the new folder waits.)
    library = (await owner.get(URL)).json()
    assert library["scan_status"] == "running"
    assert [f["waiting"] for f in library["folders"]] == [False, False, True]
    sid = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    summary = (await owner.get(f"/api/libraries/{sid}/files/summary")).json()
    assert summary["active"]["status"] == "running"

    await mark("UPDATE file_scans SET status = 'queued' WHERE folder_id IS NULL")
    found = await _scanned(owner)
    assert found["scan_status"] == "succeeded"
    assert [f["waiting"] for f in found["folders"]] == [False, False, False]
    # A scan's progress says which folder it's reading.
    progress = await _rows("SELECT progress->>'folder' FROM file_scans WHERE folder_id = :f", f=two)
    assert progress == [(str(two),)]
    titles = await _rows(
        "SELECT t.title FROM tracks t JOIN libraries s ON s.id = t.library_id"
        " WHERE s.kind = 'own' AND t.title IN ('Silence', 'Humming')"
    )
    assert sorted(t for (t,) in titles) == ["Humming", "Silence"]


@pytest.mark.db
async def test_changing_files_in_a_second_folder(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """A file is changed and moved in its own music folder, though a file in another folder
    has the very same path under it."""
    from mutagen.flac import FLAC

    from humpback import music_folders
    from humpback.worker import apply_tag_changes, plan_renames

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    more = tmp_path / "more"
    same = "Radiohead/OK Computer/06 Karma Police.flac"  # in both folders
    make_audio(more / same)
    tag_flac(
        more / same,
        title="Karma Police",
        tracknumber="6",
        musicbrainz_releasetrackid="44444444-4444-4444-8444-444444444444",
        musicbrainz_albumid="55555555-5555-4555-8555-555555555555",
        musicbrainz_albumartistid="a74b1b7f-71a5-4011-9441-d0b5e4122711",
        **OK_COMPUTER,
    )
    (more / same).with_suffix(".lrc").write_text("[00:01.00] Karma police\n")
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        second = (await music_folders.add(db, own, str(more))).id
        first = await music_folders.first_id(db, own)
        await db.commit()
    await owner.post(f"{URL}/scan", headers=CSRF)
    assert (await _scanned(owner))["tracks"] == 6
    mine = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    base = f"/api/libraries/{mine}/files"
    await owner.put(f"{base}/settings", json={"tag_editing": True}, headers=CSRF)
    [(file_id, track, album)] = await _rows(
        "SELECT m.id, m.item_key, t.album_item_key FROM media_files m"
        " JOIN tracks t ON t.library_id = m.library_id AND t.item_key = m.item_key"
        " JOIN music_folders f ON f.id = m.folder_id WHERE f.position = 1"
    )

    # A folder added is read only until its own switch is on: nothing is queued for it.
    listed = (await owner.get(URL)).json()["folders"]
    assert [f["tag_editing"] for f in listed] == [True, False]
    title = {"changes": [{"file_id": file_id, "field": "title", "value": "Not yet"}]}
    shut = await owner.post(f"{base}/edits", json=title, headers=CSRF)
    assert shut.status_code == 403 and str(more) in shut.json()["detail"], shut.text
    assert await _rows("SELECT count(*) FROM tag_change_sets") == [(0,)]
    # (The album's page is told, so it offers no editing.)
    assert (await owner.get(f"{base}/albums/{album}")).json()["read_only"] is True
    assert (
        await owner.put(f"{URL}/folders/0", json={"tag_editing": True}, headers=CSRF)
    ).status_code == 404
    allowed = await owner.put(f"{URL}/folders/{second}", json={"tag_editing": True}, headers=CSRF)
    assert [f["tag_editing"] for f in allowed.json()["folders"]] == [True, True]
    assert (await owner.get(f"{base}/albums/{album}")).json()["read_only"] is False
    # (Shut after an edit was queued: the edit fails, and the file is as it was.)
    waiting = await owner.post(f"{base}/edits", json=title, headers=CSRF)
    await owner.put(f"{URL}/folders/{second}", json={"tag_editing": False}, headers=CSRF)
    await apply_tag_changes.func(set_id=waiting.json()["id"])
    assert FLAC(more / same)["title"] == ["Karma Police"]
    assert await _rows("SELECT status, error FROM tag_changes") == [
        ("failed", "This music folder is read only (Settings → Library → Folders).")
    ]
    async with get_sessionmaker()() as db:
        await db.execute(text("DELETE FROM tag_change_sets"))
        await db.commit()
    await owner.put(f"{URL}/folders/{second}", json={"tag_editing": True}, headers=CSRF)

    # The library's own row says whether any folder's files may be changed at all.
    summary = f"{base}/summary"
    for folder_id in (first, second):
        await owner.put(f"{URL}/folders/{folder_id}", json={"tag_editing": False}, headers=CSRF)
    assert (await owner.get(summary)).json()["tag_editing"] is False
    assert (await owner.post(f"{base}/edits", json=title, headers=CSRF)).status_code == 403
    await owner.put(f"{URL}/folders/{second}", json={"tag_editing": True}, headers=CSRF)
    assert (await owner.get(summary)).json()["tag_editing"] is True

    # A tag: written to the second folder's file, and undone there.
    edit = await owner.post(
        f"{base}/edits",
        json={"changes": [{"file_id": file_id, "field": "title", "value": "Karma Police (again)"}]},
        headers=CSRF,
    )
    assert edit.status_code == 201, edit.text
    await apply_tag_changes.func(set_id=edit.json()["id"])
    assert FLAC(more / same)["title"] == ["Karma Police (again)"]
    assert FLAC(folder / same)["title"] == ["Karma Police"]
    assert await _rows("SELECT DISTINCT folder_id, status FROM tag_changes") == [
        (second, "applied")
    ]
    undo = await owner.post(f"{base}/undo", json={"set_id": edit.json()["id"]}, headers=CSRF)
    await apply_tag_changes.func(set_id=undo.json()["id"])
    assert FLAC(more / same)["title"] == ["Karma Police"]

    # Renamed: it and its lyrics file move within the second folder.
    job = (
        await owner.post(
            f"{base}/renames",
            json={"scope": "album", "key": album, "template": "{albumartist}/{album}/{title}"},
            headers=CSRF,
        )
    ).json()
    await plan_renames.func(job_id=job["id"])
    plan = (await owner.get(f"{base}/renames/{job['id']}")).json()
    assert plan["job"]["status"] == "succeeded", plan
    assert {(m["kind"], m["target"]) for m in plan["moves"]} == {
        ("song", "Radiohead/OK Computer/Karma Police.flac"),
        ("sidecar", "Radiohead/OK Computer/Karma Police.lrc"),
    }
    moved = await owner.post(f"{base}/renames/{job['id']}/apply", headers=CSRF)
    assert moved.status_code == 201, moved.text
    await apply_tag_changes.func(set_id=moved.json()["id"])
    there = more / "Radiohead" / "OK Computer"
    assert sorted(p.name for p in there.iterdir()) == ["Karma Police.flac", "Karma Police.lrc"]
    assert (folder / same).exists()  # the first folder's file with that path stays
    paths = dict(await _rows("SELECT item_key, file_path FROM tracks"))
    assert paths[track] == str(there / "Karma Police.flac")
    assert await _rows("SELECT DISTINCT folder_id, status FROM tag_changes") == [
        (second, "applied")
    ]

    # A folder taken out of the library: a change left for one of its files changes nothing.
    late = await owner.post(
        f"{base}/edits",
        json={"changes": [{"file_id": file_id, "field": "title", "value": "Too late"}]},
        headers=CSRF,
    )
    async with get_sessionmaker()() as db:
        await db.execute(text("DELETE FROM music_folders WHERE id = :f"), {"f": second})
        await db.commit()
    await apply_tag_changes.func(set_id=late.json()["id"])
    assert FLAC(there / "Karma Police.flac")["title"] == ["Karma Police"]
    assert FLAC(folder / same)["title"] == ["Karma Police"]


@pytest.mark.db
async def test_artists_current_pictures_are_written_as_artist_jpg(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """Every artist's current picture goes into their folder as artist.jpg: not where it's
    that picture already, and not into a read-only music folder."""
    from humpback.tags.pictures import sha1
    from humpback.worker import write_artist_pictures
    from tests.test_files import picture_bytes

    green = picture_bytes(120, 120, "JPEG", "green")
    (folder / "Portishead" / "artist.jpg").write_bytes(green)
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    assert (await owner.get(URL)).json()["artist_jpg"] == {}
    # Radiohead is shown with a picture that isn't in its folder (one brought over, say).
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        await db.execute(
            text("UPDATE artists SET thumb = :t WHERE library_id = :s AND title = 'Radiohead'"),
            {"t": f"/own/{sha1(green)}", "s": own.id},
        )
        await db.commit()
        library_id, first = own.id, (await _rows("SELECT id FROM music_folders"))[0][0]
    target = folder / "Radiohead" / "artist.jpg"

    asked = await owner.post(f"{URL}/artist-pictures", headers=CSRF)
    assert asked.status_code == 202 and "requested_at" in asked.json()["artist_jpg"]
    await write_artist_pictures.func(library_id=library_id)
    # (The folder is read only: nothing is written.)
    assert not target.exists()
    last = (await owner.get(URL)).json()["artist_jpg"]
    assert (last["written"], last["same"], last["skipped"]) == (0, 1, 1)

    await owner.put(f"{URL}/folders/{first}", json={"tag_editing": True}, headers=CSRF)
    await write_artist_pictures.func(library_id=library_id)
    assert target.is_file() and target.read_bytes()[:2] == b"\xff\xd8"
    last = (await owner.get(URL)).json()["artist_jpg"]
    assert (last["written"], last["same"], last["skipped"]) == (1, 1, 0)
    assert (folder / "Portishead" / "artist.jpg").read_bytes() == green


@pytest.mark.db
async def test_folders_are_scanned_on_a_schedule(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """The scheduled scan reads the folders scanned automatically, as often as is set; a
    folder with that off is only read when asked."""
    from humpback.worker import schedule_due_folder_scans

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    first = await _scanned(owner)
    assert first["scan_every"] == 168  # (weekly)
    assert [(f["scan_auto"], f["scanned_at"] is not None) for f in first["folders"]] == [
        (True, True)
    ]
    more = tmp_path / "more"
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(more / "Portishead" / "Third" / "01 Silence.flac", title="Silence", **DUMMY)
    added = await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    one, two = (f["id"] for f in added.json()["folders"])
    assert (await _scanned(owner))["tracks"] == 6

    async def scans() -> list[Any]:
        return await _rows(
            "SELECT folder_id, params->>'by' FROM file_scans WHERE kind = 'scan' ORDER BY id"
        )

    before = await scans()
    now = dt.datetime.now(dt.UTC)
    # Nothing is due yet; a week on, every folder is: one scan of them all.
    assert await schedule_due_folder_scans(now + dt.timedelta(hours=167)) is None
    assert await schedule_due_folder_scans(now + dt.timedelta(hours=169)) is not None
    assert (await scans())[len(before) :] == [(None, "schedule")]
    # (None is queued beside one that's waiting.)
    assert await schedule_due_folder_scans(now + dt.timedelta(hours=169)) is None
    await _scanned(owner)

    # Daily, with the first folder left out: only the second is read. (Never more often.)
    often = await owner.put(f"{URL}/schedule", json={"scan_every": 24}, headers=CSRF)
    assert often.status_code == 200 and often.json()["scan_every"] == 24
    for hours in (1, 6, 5):
        assert (
            await owner.put(f"{URL}/schedule", json={"scan_every": hours}, headers=CSRF)
        ).status_code == 422
    off = await owner.put(f"{URL}/folders/{one}", json={"scan_auto": False}, headers=CSRF)
    assert [(f["scan_auto"], f["tag_editing"]) for f in off.json()["folders"]] == [
        (False, first["folders"][0]["tag_editing"]),
        (True, False),
    ]
    make_audio(more / "Portishead" / "Third" / "02 Hunter.flac")
    tag_flac(more / "Portishead" / "Third" / "02 Hunter.flac", title="Hunter", **DUMMY)
    make_audio(folder / "Radiohead" / "OK Computer" / "01 Airbag.flac")
    tag_flac(folder / "Radiohead" / "OK Computer" / "01 Airbag.flac", title="Airbag", **OK_COMPUTER)
    assert await schedule_due_folder_scans(now + dt.timedelta(hours=23)) is None
    assert await schedule_due_folder_scans(now + dt.timedelta(hours=25)) is not None
    assert (await scans())[-1] == (two, "schedule")
    assert (await _scanned(owner))["tracks"] == 7  # (Hunter, not Airbag)
    # With none scanned automatically, nothing ever is.
    await owner.put(f"{URL}/folders/{two}", json={"scan_auto": False}, headers=CSRF)
    assert await schedule_due_folder_scans(now + dt.timedelta(days=30)) is None


@pytest.mark.db
async def test_new_albums_in_a_folder_get_the_actions_on_import(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """After a scan, what came into the library since the last look gets the actions, when
    it has a file in a folder that allows them; a file's own date doesn't matter."""
    from humpback import new_music
    from humpback.db.models import ArtworkJob, Notification

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert (await _scanned(owner))["tracks"] == 5
    more = tmp_path / "more"
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(more / "Portishead" / "Third" / "01 Silence.flac", title="Silence", **DUMMY)
    added = await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    _, two = (f["id"] for f in added.json()["folders"])
    assert [f["new_music"] for f in added.json()["folders"]] == [True, True]
    await _scanned(owner)
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        sid = own.id
    mine = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    on = await owner.put(
        f"/api/libraries/{mine}/new-music",
        json={"logos": False, "covers": True, "lyrics": False},
        headers=CSRF,
    )
    assert on.status_code == 200, on.text
    # What was there when it was turned on isn't new.
    async with get_sessionmaker()() as db:
        assert await new_music.act(db, get_settings(), sid) == {}

    # An album arrives in each folder (old files: their dates are years back); the second
    # folder's actions are off.
    off = await owner.put(f"{URL}/folders/{two}", json={"new_music": False}, headers=CSRF)
    assert [f["new_music"] for f in off.json()["folders"]] == [True, False]
    bends = {
        "artist": "Radiohead",
        "album": "The Bends",
        "date": "1995",
        "musicbrainz_albumartistid": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
    }
    for root, tags, name in (
        (folder, bends, "Radiohead/The Bends/01 Planet Telex.flac"),
        (more, DUMMY | {"album": "Roseland NYC Live"}, "Portishead/Roseland/01 Humming.flac"),
    ):
        make_audio(root / name)
        tag_flac(root / name, title=name.split(" ", 1)[1][:-5], **tags)
        os.utime(root / name, (1_000_000_000, 1_000_000_000))
    await owner.post(f"{URL}/scan", headers=CSRF)
    assert (await _scanned(owner))["tracks"] == 8
    async with get_sessionmaker()() as db:
        done = await new_music.act(db, get_settings(), sid)
        assert done == {"artists": 0, "albums": 1, "covers": 1}
        job = await db.scalar(select(ArtworkJob).where(ArtworkJob.library_id == sid))
        assert job is not None
        titles = await _rows(
            "SELECT title FROM albums WHERE library_id = :s AND item_key = ANY(:k)",
            s=sid,
            k=job.params["item_keys"],
        )
        assert titles == [("The Bends",)]
        note = await db.scalar(select(Notification).where(Notification.key.like("new-music:%")))
        assert note is not None and note.title == "New in your library: 1 album"
        # Done once; and the other folder's album isn't picked up later, once it's allowed.
        assert await new_music.act(db, get_settings(), sid) == {}
    await owner.put(f"{URL}/folders/{two}", json={"new_music": True}, headers=CSRF)
    async with get_sessionmaker()() as db:
        assert await new_music.act(db, get_settings(), sid) == {}


@pytest.mark.db
async def test_the_analyser_is_told_the_other_folders(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    """The sound analyser reads the first folder by how it's started; the library's others
    are written beside its results, for it to read too."""
    import json

    from humpback import sonic_settings

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    sonic = tmp_path / "sonic"
    sonic.mkdir()
    async with get_sessionmaker()() as db:
        await sonic_settings.write(db, sonic / "sonic.db")
    assert not (sonic / "settings.json").exists()  # (one folder, nothing chosen: nothing to say)
    more = tmp_path / "more"
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(more / "Portishead" / "Third" / "01 Silence.flac", title="Silence", **DUMMY)
    await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    await _scanned(owner)
    async with get_sessionmaker()() as db:
        await sonic_settings.write(db, sonic / "sonic.db")
        # (What's played in the second folder is wanted first as the file it is there.)
        played = await db.scalar(select(Track).where(Track.title == "Silence"))
        assert played is not None
        await db.execute(
            update(UserItemState)
            .where(
                UserItemState.library_id == played.library_id,
                UserItemState.item_key == played.item_key,
            )
            .values(view_count=3)
        )
        await db.commit()
        wanted = await sonic_settings.first(db)
        # (Then the artist's other tracks, in the first folder.)
        assert wanted[0] == str(more / "Portishead/Third/01 Silence.flac") and len(wanted) == 3
    assert json.loads((sonic / "settings.json").read_text()) == {"folders": [str(more)]}


@pytest.mark.db
async def test_a_folder_is_renamed_and_put_first(
    app: FastAPI, plex: FakePlex, folder: Path, tmp_path: Path
) -> None:
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    more = tmp_path / "more"
    make_audio(more / "Portishead" / "Third" / "01 Silence.flac")
    tag_flac(more / "Portishead" / "Third" / "01 Silence.flac", title="Silence", **DUMMY)
    added = await owner.post(f"{URL}/folders", json={"path": str(more)}, headers=CSRF)
    one, two = (f["id"] for f in added.json()["folders"])
    # (Not while it's being read.)
    busy = await owner.put(f"{URL}/folders/{two}", json={"first": True}, headers=CSRF)
    assert busy.status_code == 409
    await _scanned(owner)
    named = await owner.put(f"{URL}/folders/{two}", json={"name": " Vinyl rips "}, headers=CSRF)
    assert [f["name"] for f in named.json()["folders"]] == ["music", "Vinyl rips"]
    first = await owner.put(f"{URL}/folders/{two}", json={"first": True}, headers=CSRF)
    assert first.status_code == 200, first.text
    assert [f["id"] for f in first.json()["folders"]] == [two, one]
    assert first.json()["folder"] == str(more) and first.json()["scan_status"] == "queued"
    assert (await _scanned(owner))["tracks"] == 6
    # (Already the first: nothing to read again.)
    again = await owner.put(f"{URL}/folders/{two}", json={"first": True}, headers=CSRF)
    assert again.json()["scan_status"] == "succeeded"


@pytest.mark.db
async def test_a_chosen_cover_and_picture_are_kept_here(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """Choosing an album's cover or an artist's picture in a library of our own sends
    nothing to Plex: the picture is kept with Humpback's data, shown at once, and still
    the one shown after the folder is read again."""
    from tests.test_files import picture_bytes

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    sid = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    library = f"/api/libraries/{sid}/library"
    album = next(
        a for a in (await owner.get(f"{library}/albums")).json()["items"] if a["title"] == "Dummy"
    )
    artist = next(
        a
        for a in (await owner.get(f"{library}/artists")).json()["items"]
        if a["title"] == "Portishead"
    )
    assert album["thumb"] is None and artist["thumb"] is None

    async def upload(data: bytes) -> str:
        resp = await owner.post(
            f"/api/libraries/{sid}/artwork/uploads",
            content=data,
            headers={**CSRF, "content-type": "application/octet-stream"},
        )
        return str(resp.json()["upload_id"])

    base = f"/api/libraries/{sid}/artwork"
    cover = await owner.post(
        f"{base}/albums/{album['item_key']}/apply",
        json={"source": {"kind": "upload", "upload_id": await upload(picture_bytes(800, 800))}},
        headers=CSRF,
    )
    assert cover.status_code == 200, cover.text
    picture = await owner.post(
        f"{base}/artists/{artist['item_key']}/apply",
        json={
            "source": {
                "kind": "upload",
                "upload_id": await upload(picture_bytes(600, 600, colour="green")),
            },
            "transform": {},
        },
        headers=CSRF,
    )
    assert picture.status_code == 200, picture.text

    async def shown() -> tuple[str | None, str | None, set[str | None]]:
        one = (await owner.get(f"{library}/albums/{album['item_key']}")).json()
        who = (await owner.get(f"{library}/artists/{artist['item_key']}")).json()
        tracks = await _rows(
            "select thumb from tracks where library_id = :sid and album_item_key = :key",
            sid=sid,
            key=album["item_key"],
        )
        return one["thumb"], who["thumb"], {t[0] for t in tracks}

    cover_now, picture_now, on_tracks = await shown()
    assert cover_now and cover_now.startswith("/own/") and on_tracks == {cover_now}
    assert picture_now and picture_now.startswith("/own/") and picture_now != cover_now
    got = await owner.get(f"/api/libraries/{sid}/image", params={"path": cover_now, "size": 1000})
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"

    # Plex's posters aren't a source of pictures any more.
    none = await owner.get(f"{base}/albums/{album['item_key']}/candidates?source=plex")
    assert none.status_code == 422, none.text

    # The folder read again (a file changed): the chosen ones stay.
    tag_flac(folder / "Portishead" / "Dummy" / "11 Glory Box.flac", title="Glory Box!")
    await owner.post(f"/api/libraries/{sid}/files/scans", headers=CSRF)
    await _scanned(owner)
    assert await shown() == (cover_now, picture_now, {cover_now})


def test_an_album_whose_files_name_no_album_artist_is_one_album() -> None:
    """Going by the track's artist, an album with a guest on every track was as many artists,
    with an album each. Its files and folder say whose it is."""
    orgone, various = (
        "11111111-1111-4111-8111-111111111111",
        "89ad4ac3-39f7-470e-963a-56509c546377",
    )

    def album(folder: str, *artists: str, start: int = 1, **more: Any) -> list[Any]:
        return [
            (
                hash((folder, n)),
                f"{folder}/{n:02}.flac",
                1,
                100.0 + n,
                1000,
                {"artist": artist, "album": "Album", "title": f"{folder} {n}", "track": n} | more,
            )
            for n, artist in enumerate(artists, start)
        ]

    def shown(files: list[Any], **more: Any) -> list[tuple[str, int]]:
        found = own_library.read(files, "/music", **more)
        return sorted((found.artists[a.artist].title, a.tracks) for a in found.albums.values())

    # Guests on every track: the artist without them. The tracks still say who's on them.
    guests = album("A", "Orgone", "Orgone Feat. X, Y", "Orgone (ft. Z)", "Orgone featuring X & Z")
    assert shown(guests) == [("Orgone", 4)]
    found = own_library.read(guests, "/music")
    assert [a.title for a in found.artists.values()] == ["Orgone"]
    assert [t.row["original_title"] for t in found.tracks.values()] == [
        None,
        "Orgone Feat. X, Y",
        "Orgone (ft. Z)",
        "Orgone featuring X & Z",
    ]
    # (Also with no track without one, and by the id the tracks have for the artist.)
    found = own_library.read(
        album("A", "Orgone feat. X", "Orgone feat. Y", musicbrainz_artistid=f"{orgone}/{various}"),
        "/music",
    )
    assert [(a.title, a.mbid) for a in found.artists.values()] == [("Orgone", orgone)]
    # Names that only look like it.
    for name in ("Little Feat", "Defeat The Low", "Feature", "Left Foot", "Little Feat Live"):
        assert shown(album("A", name, name)) == [(name, 2)]
    assert shown(album("A", "Little Feat feat. X")) == [("Little Feat", 1)]

    # A track by someone else: whose most of it is. By nobody most of all: a compilation.
    assert shown(album("A", "Band", "Band", "Its Singer")) == [("Band", 3)]
    found = own_library.read(album("A", "One", "Two", "Three feat. X"), "/music")
    assert [(a.title, a.mbid) for a in found.artists.values()] == [("Various Artists", various)]
    assert [t.row["original_title"] for t in found.tracks.values()] == [
        "One",
        "Two",
        "Three feat. X",
    ]
    # Some of its files name the album's artist: it's that one.
    named = album("A", "One", albumartist="The Band") + album("A", "Two", "Three", start=2)
    assert shown(named) == [("The Band", 3)]
    # An album artist the files do name is left as it is.
    assert shown(album("A", "X", "Y", albumartist="X feat. Y")) == [("X feat. Y", 2)]

    # Loose files that only share a title aren't one album: a number twice, no numbers, or
    # two years. (The same track twice, an MP3 beside a FLAC, is no such thing.)
    apart = [("One", 1), ("Two", 1)]
    assert shown([*album("A", "One"), (9, "A/x.flac", *album("B", "Two")[0][2:])]) == apart
    assert shown(album("A", "One", "Two", track=None)) == apart
    dated = album("A", "One", date="1990") + album("A", "Two", start=2, date="2001")
    assert shown(dated) == apart
    copy = album("A", "Band", "Band", "Guest")
    copy.append((9, "A/03.mp3", *copy[2][2:]))
    assert shown(copy) == [("Band", 3)]
    # Nor are those in two folders.
    assert shown(album("A", "One") + album("B", "Two", start=2)) == apart


def test_an_artist_goes_by_their_own_name() -> None:
    """Not by a joint credit, as a split release has it, nor by one odd album of theirs."""
    ruin, pan, other = (f"{n}{'1' * 7}-1111-4111-8111-111111111111" for n in (1, 2, 3))

    def album(folder: str, by: str, mbid: str, *tracks: tuple[str, str]) -> list[Any]:
        return [
            (
                hash((folder, n)),
                f"{folder}/{n:02}.flac",
                1,
                100.0 + n,
                1000,
                {
                    "albumartist": by,
                    "albumartistsort": by,
                    "musicbrainz_albumartistid": mbid,
                    "artist": artist,
                    "artistsort": artist,
                    "musicbrainz_artistid": artist_id,
                    "album": folder,
                    "title": f"{folder} {n}",
                    "track": n,
                },
            )
            for n, (artist, artist_id) in enumerate(tracks, 1)
        ]

    def names(files: list[Any], **more: Any) -> dict[str, tuple[str, str | None]]:
        found = own_library.read(files, "/music", **more)
        return {str(a.mbid): (a.title, a.sort) for a in found.artists.values()}

    split = album("A", "Aerial Ruin / Panopticon", ruin, ("Aerial Ruin", ruin), ("Panopticon", pan))
    second = album("B", "Panopticon / Nechochwen", pan, ("Nechochwen", other), ("Panopticon", pan))
    alone = album("C", "Panopticon", pan, *[("Panopticon", pan)] * 3)
    # A split is all there is of Aerial Ruin; Panopticon's first files are one too.
    assert names(split + second + alone) == {
        ruin: ("Aerial Ruin", "Aerial Ruin"),
        pan: ("Panopticon", "Panopticon"),
        other: ("Nechochwen", "Nechochwen"),
    }
    found = own_library.read(split + second, "/music")
    # The tracks say who they're by where that's someone else.
    assert [t.row["original_title"] for t in found.tracks.values()] == [
        None,
        "Panopticon",
        "Nechochwen",
        None,
    ]

    # Two names in one that is the artist's name stays, though a track says less.
    band = "The Singer & The Band"
    whole = album("A", band, ruin, (band, ruin), (band, ruin), ("The Singer", ruin))
    assert names(whole) == {ruin: (band, band)}
    # So does a joint credit nothing else is known about.
    duo = album("A", "One & Two", ruin, ("One & Two", ruin))
    assert names(duo) == {ruin: ("One & Two", "One & Two")}

    # One odd album first in the folder doesn't name the rest.
    odd = album("A", "A Film", ruin, ("X", other))
    most = album("B", "Various Artists", ruin, ("Y", other), ("Z", other))
    assert names(odd + most) == {ruin: ("Various Artists", "Various Artists")}

    # Merged by hand: the one kept names both, by its own files.
    merged = {"artist": {f"mb:{ruin}": f"mb:{pan}"}, "album": {}}
    assert names(split + alone, merged=merged) == {pan: ("Panopticon", "Panopticon")}


def test_a_split_release_is_by_each_of_its_artists() -> None:
    """An album two artists share, each with tracks of their own; not one they made together."""

    def album(folder: str, by: str, *artists: str, ids: bool = False) -> list[Any]:
        def tags(n: int, artist: str) -> dict[str, Any]:
            said = {"albumartist": by, "artist": artist, "album": folder, "title": f"{n}"}
            if ids:
                lead = artist.split(" feat. ")[0]
                known = {"One": 1, "Two": 2, "Three": 3}
                said["musicbrainz_artistid"] = (
                    f"{known[lead] * 11111111}-1111-4111-8111-111111111111"
                )
                first = by.split(" / ")[0]
                said["musicbrainz_albumartistid"] = (
                    f"{known[first] * 11111111}-1111-4111-8111-111111111111"
                )
            return {**said, "track": n}

        return [
            (hash((folder, n)), f"{folder}/{n:02}.flac", 1, 100.0, 1000, tags(n, artist))
            for n, artist in enumerate(artists, 1)
        ]

    def shown(files: list[Any], **more: Any) -> Any:
        """The one album's artists, and who its tracks are listed under and say they're by."""
        found = own_library.read(files, "/music", **more)
        [a] = [a for a in found.albums.values() if a.title == "A"]
        name = {k: v.title for k, v in found.artists.items()}
        return (
            [name[a.artist], *(name[o] for o in a.others)],
            [
                (name[t.artist], t.row["original_title"])
                for t in found.tracks.values()
                if t.album == a.identity
            ],
        )

    for ids in (False, True):
        assert shown(album("A", "One / Two", "Two", "One", "Two feat. X", ids=ids)) == (
            ["One", "Two"],
            [("Two", "Two"), ("One", None), ("Two", "Two feat. X")],
        )
        assert shown(album("A", "One / Two / Three", "One", "Two", "Three", ids=ids))[0] == [
            "One",
            "Two",
            "Three",
        ]
    # A name with a separator of its own is one artist.
    assert shown(album("A", "Me & You / Two", "Me & You", "Two"))[0] == ["Me & You", "Two"]

    # Made together, or by one of them with a guest: one artist, as it says.
    for tracks in (("One & Two", "One & Two"), ("One", "One"), ("One", "One & Two")):
        assert shown(album("A", "One & Two", *tracks))[0] == ["One & Two"]
    assert shown(album("A", "Various Artists", "One", "Two"))[0] == ["Various Artists"]

    # An artist merged into another is that one here too, and two merged into one are one.
    files = album("A", "One / Two", "One", "Two") + album("B", "Three", "Three")
    into = {"artist": {"name:two": "name:three"}, "album": {}}
    assert shown(files, merged=into)[0] == ["One", "Three"]
    into = {"artist": {"name:two": "name:one"}, "album": {}}
    assert len(shown(files, merged=into)[0]) == 1


def test_artists_merged_by_hand_have_one_of_each_album() -> None:
    """Two artists merged into one: their halves of an album in one folder are one too."""
    files: list[Any] = [
        (
            n,
            f"A/{n}.flac",
            1,
            100.0,
            1000,
            {"albumartist": by, "album": "Album", "title": f"Song {n}", "track": n},
        )
        for n, by in enumerate(["Band", "Band & X", "Band & Y"], 1)
    ]
    assert len(own_library.read(files, "/music").albums) == 3
    merged = {"artist": {"name:band and x": "name:band", "name:band and y": "name:band"}}
    found = own_library.read(files, "/music", merged=merged)
    assert [a.title for a in found.artists.values()] == ["Band"]
    assert [(a.title, a.tracks) for a in found.albums.values()] == [("Album", 3)]


@pytest.mark.db
async def test_a_library_split_by_guests_is_put_together_with_its_keys(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One read before album artists were worked out: at the next scan the album is one, and
    its tracks are the ones they were, with their ratings."""
    root = tmp_path / "music"
    for n, artist in enumerate(["Orgone feat. X", "Orgone feat. Y", "Orgone feat. Z"], 1):
        file = root / "Orgone" / "Mixtape" / f"{n:02}.flac"
        make_audio(file)
        tag_flac(file, artist=artist, album="Mixtape", title=f"Song {n}", tracknumber=str(n))
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(root)}, headers=CSRF)
    with monkeypatch.context() as before:
        before.setattr(own_library, "_credited", lambda files: files)
        found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (3, 3, 3)
    of = " WHERE library_id = (SELECT id FROM libraries WHERE kind = 'own')"
    tracks = dict(await _rows(f"SELECT title, item_key FROM tracks{of}"))  # noqa: S608
    albums = {key for (key,) in await _rows(f"SELECT item_key FROM albums{of}")}  # noqa: S608

    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (1, 1, 3)
    assert await _rows(f"SELECT title FROM artists{of}") == [("Orgone",)]  # noqa: S608
    assert dict(await _rows(f"SELECT title, item_key FROM tracks{of}")) == tracks  # noqa: S608
    [(kept,)] = await _rows(f"SELECT item_key FROM albums{of}")  # noqa: S608
    assert kept in albums


@pytest.mark.db
async def test_a_split_release_is_on_each_artists_page(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    root = tmp_path / "music"
    for album, by, artists in (
        ("Shared", "One / Two", ("One", "Two")),
        ("Alone", "Two", ("Two",)),
    ):
        for n, artist in enumerate(artists, 1):
            file = root / by.replace(" / ", " + ") / album / f"{n:02}.flac"
            make_audio(file)
            tags = {"artist": artist, "albumartist": by, "album": album, "tracknumber": str(n)}
            tag_flac(file, title=f"{album} {n}", genre="Folk", **tags)
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(root)}, headers=CSRF)
    found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (2, 2, 3)
    [(library,)] = await _rows("SELECT id FROM libraries WHERE kind = 'own'")
    of = " WHERE library_id = :library"
    artists = dict(await _rows(f"SELECT title, item_key FROM artists{of}", library=library))  # noqa: S608
    assert set(artists) == {"One", "Two"}

    base = f"/api/libraries/{library}/library"
    listed = (await owner.get(f"{base}/artists")).json()["items"]
    assert {a["title"]: a["album_count"] for a in listed} == {"One": 1, "Two": 2}
    for name, titles in (("One", {"Shared"}), ("Two", {"Shared", "Alone"})):
        page = await owner.get(f"{base}/artists/{artists[name]}")
        assert page.status_code == 200, page.text
        assert {a["title"] for a in page.json()["albums"]} == titles
    albums = (await owner.get(f"{base}/albums")).json()["items"]
    by = {a["title"]: (a["artist_title"], [x["title"] for x in a["artists"]]) for a in albums}
    assert by == {"Shared": ("One", ["One", "Two"]), "Alone": ("Two", [])}
    # Found by either artist's name.
    got = (await owner.get(f"{base}/albums", params={"q": "two"})).json()["items"]
    assert {a["title"] for a in got} == {"Shared", "Alone"}


@pytest.mark.db
async def test_two_artists_and_two_albums_are_merged_by_hand(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """An admin says two are one: the one kept keeps its name and key, the other's files are
    part of it at every read, tracks keep their keys, and taking it back makes them two."""
    from humpback.worker import retake_metadata

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (3, 3, 5)
    artists_now = (
        "SELECT title, item_key FROM artists"
        " WHERE library_id = (SELECT id FROM libraries WHERE kind = 'own')"
    )
    albums_now = (
        "SELECT title, item_key FROM albums"
        " WHERE library_id = (SELECT id FROM libraries WHERE kind = 'own')"
    )
    artists = dict(await _rows(artists_now))
    albums = dict(await _rows(albums_now))
    tracks = (
        "SELECT title, item_key FROM tracks"
        " WHERE library_id = (SELECT id FROM libraries WHERE kind = 'own')"
    )
    before = dict(await _rows(tracks))

    # Who it could be: by name without a search, by the search with one.
    asked = await owner.get(
        "/api/merges/candidates", params={"kind": "artist", "key": artists["Portishead"]}
    )
    assert asked.status_code == 200, asked.text
    assert (asked.json()["item"]["title"], asked.json()["candidates"]) == ("Portishead", [])
    asked = await owner.get(
        "/api/merges/candidates",
        params={"kind": "artist", "key": artists["Portishead"], "q": "radio"},
    )
    assert [(c["title"], c["albums"]) for c in asked.json()["candidates"]] == [("Radiohead", 1)]
    asked = await owner.get(
        "/api/merges/candidates", params={"kind": "album", "key": albums["Dummy"], "q": "comp"}
    )
    assert [(c["title"], c["tracks"]) for c in asked.json()["candidates"]] == [("OK Computer", 2)]

    # Portishead has pictures (one chosen, a large one brought over), Radiohead none.
    async with get_sessionmaker()() as db:
        pictures = {"key": artists["Portishead"]}
        await db.execute(
            text(
                "INSERT INTO own_chosen_pictures (library_id, kind, item_key, thumb)"
                " SELECT id, 'artist', :key, '/own/aaaa' FROM libraries WHERE kind = 'own'"
            ),
            pictures,
        )
        await db.execute(
            text(
                "INSERT INTO own_artist_pictures (library_id, item_key, art)"
                " SELECT id, :key, '/own/bbbb' FROM libraries WHERE kind = 'own'"
            ),
            pictures,
        )
        await db.commit()

    same = {"kind": "artist", "away": artists["Portishead"], "keep": artists["Portishead"]}
    assert (await owner.post("/api/merges", json=same, headers=CSRF)).status_code == 422
    made = await owner.post(
        "/api/merges",
        json={"kind": "artist", "away": artists["Portishead"], "keep": artists["Radiohead"]},
        headers=CSRF,
    )
    assert made.status_code == 201, made.text
    assert (made.json()["title"], made.json()["into_title"]) == ("Portishead", "Radiohead")
    await retake_metadata.func()
    by = (
        "SELECT b.title, a.title FROM albums b JOIN artists a"
        " ON a.library_id = b.library_id AND a.item_key = b.artist_item_key"
        " WHERE b.library_id = (SELECT id FROM libraries WHERE kind = 'own')"
    )
    assert dict(await _rows(by))["Dummy"] == "Radiohead"
    now = dict(await _rows(artists_now))
    assert "Portishead" not in now and now["Radiohead"] == artists["Radiohead"]
    # The artist kept had no picture: it has the other one's.
    shown = "SELECT thumb, art FROM artists WHERE item_key = :key"
    assert await _rows(shown, key=artists["Radiohead"]) == [("/own/aaaa", "/own/bbbb")]

    album = await owner.post(
        "/api/merges",
        json={"kind": "album", "away": albums["Dummy"], "keep": albums["OK Computer"]},
        headers=CSRF,
    )
    assert album.status_code == 201, album.text
    await retake_metadata.func()
    kept = (
        "SELECT title, track_count FROM albums"
        " WHERE library_id = (SELECT id FROM libraries WHERE kind = 'own') AND item_key = :key"
    )
    assert await _rows(kept, key=albums["OK Computer"]) == [("OK Computer", 4)]
    assert len(await _rows(albums_now)) == 2
    assert dict(await _rows(tracks)) == before  # (every track with the key it had)

    listed = (await owner.get("/api/merges")).json()["merges"]
    assert [(m["kind"], m["title"], m["into_title"]) for m in listed] == [
        ("album", "Dummy", "OK Computer"),
        ("artist", "Portishead", "Radiohead"),
    ]
    for one in listed:
        gone = await owner.delete(f"/api/merges/{one['id']}", headers=CSRF)
        assert gone.status_code == 204, gone.text
    await retake_metadata.func()
    assert dict(await _rows(artists_now)) == artists
    assert dict(await _rows(albums_now)) == albums


def _named(folder: Path, name: str) -> list[Path]:
    return sorted(folder.rglob(name))


@pytest.mark.db
async def test_chosen_covers_are_written_as_cover_jpg(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """A cover chosen here goes into its album's folder as cover.jpg when asked for: not
    into a read-only music folder, and not twice."""
    from humpback.worker import write_album_covers
    from tests.test_files import picture_bytes

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)
    sid = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    albums = (await owner.get(f"/api/libraries/{sid}/library/albums")).json()["items"]
    album = next(a for a in albums if a["title"] == "OK Computer")
    upload = await owner.post(
        f"/api/libraries/{sid}/artwork/uploads",
        content=picture_bytes(800, 800),
        headers={**CSRF, "content-type": "application/octet-stream"},
    )
    chosen = await owner.post(
        f"/api/libraries/{sid}/artwork/albums/{album['item_key']}/apply",
        json={"source": {"kind": "upload", "upload_id": upload.json()["upload_id"]}},
        headers=CSRF,
    )
    assert chosen.status_code == 200, chosen.text
    assert (await owner.get(URL)).json()["cover_jpg"] == {}
    first = (await _rows("SELECT id FROM music_folders"))[0][0]
    targets = _named(folder, "cover.jpg")

    asked = await owner.post(f"{URL}/album-covers", headers=CSRF)
    assert asked.status_code == 202 and "requested_at" in asked.json()["cover_jpg"]
    await write_album_covers.func(library_id=sid)
    # (The folder is read only: nothing is written.)
    assert _named(folder, "cover.jpg") == targets
    last = (await owner.get(URL)).json()["cover_jpg"]
    assert (last["written"], last["same"], last["skipped"]) == (0, 0, 1)

    await owner.put(f"{URL}/folders/{first}", json={"tag_editing": True}, headers=CSRF)
    await write_album_covers.func(library_id=sid)
    new = [p for p in _named(folder, "cover.jpg") if p not in targets]
    assert len(new) == 1 and new[0].read_bytes()[:2] == b"\xff\xd8"
    last = (await owner.get(URL)).json()["cover_jpg"]
    assert (last["written"], last["same"], last["skipped"]) == (1, 0, 0)
    # Again: it's that picture already.
    await write_album_covers.func(library_id=sid)
    last = (await owner.get(URL)).json()["cover_jpg"]
    assert (last["written"], last["same"], last["skipped"]) == (0, 1, 0)


@pytest.mark.db
async def test_a_first_read_cut_short_is_followed_by_a_quick_one(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """Stopped, or the worker restarted, after some files were read: the scan after it is still
    the first to build the library, so it's quick too."""
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner, whole=False)
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE file_scans SET status = 'failed'"))
        await db.commit()
    assert (await _rows("SELECT count(*) FROM media_files"))[0][0] > 0
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    assert (await _rows("SELECT params FROM file_scans ORDER BY id DESC LIMIT 1"))[0][0] == {
        "quick": True
    }


@pytest.mark.db
async def test_a_track_album_and_artist_keep_their_keys_through_new_tags(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """A new title, a MusicBrainz ID added, an album or an artist renamed: the same files
    are the same track, album and artist, so ratings, plays and playlists stay with them."""
    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    await _scanned(owner)

    async def keys(table: str) -> dict[str, int]:
        return dict(
            await _rows(
                f"SELECT i.title, i.item_key FROM {table} i JOIN libraries s"  # noqa: S608
                " ON s.id = i.library_id WHERE s.kind = 'own'"
            )
        )

    tracks, albums, artists = await keys("tracks"), await keys("albums"), await keys("artists")
    async with get_sessionmaker()() as db:
        sid = await db.scalar(select(Library.id).where(Library.kind == "own"))
        await db.execute(
            update(UserItemState)
            .where(UserItemState.item_key == tracks["Mysterons"])
            .values(user_rating=8.0, view_count=3)
        )
        await db.commit()

    # A track retitled and given its MusicBrainz ID; its album renamed (every file of it).
    dummy = folder / "Portishead" / "Dummy"
    tag_flac(
        dummy / "01 Mysterons.flac",
        title="Mysterons (Live)",
        musicbrainz_releasetrackid="44444444-4444-4444-8444-444444444444",
    )
    for name in ("01 Mysterons.flac", "11 Glory Box.flac", "11 Glory Box (copy).flac"):
        tag_flac(dummy / name, album="Dummy (Deluxe)")
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    found = await _scanned(owner)
    assert (found["artists"], found["albums"], found["tracks"]) == (3, 3, 5)
    now = await keys("tracks")
    assert now["Mysterons (Live)"] == tracks["Mysterons"]
    assert now["Glory Box"] == tracks["Glory Box"]
    assert (await keys("albums"))["Dummy (Deluxe)"] == albums["Dummy"]
    rated = await _rows(
        "SELECT user_rating, view_count FROM user_item_state WHERE library_id = :sid"
        " AND item_key = :key AND user_rating IS NOT NULL",
        sid=sid,
        key=tracks["Mysterons"],
    )
    assert rated == [(8.0, 3)]

    # The artist renamed: the artist, and the album named by it, are the ones they were.
    tag_flac(dummy / "01 Mysterons.flac", albumartist="Portishead (UK)")
    for name in ("11 Glory Box.flac", "11 Glory Box (copy).flac"):
        tag_flac(dummy / name, artist="Portishead (UK)")
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    await _scanned(owner)
    assert (await keys("artists"))["Portishead (UK)"] == artists["Portishead"]
    assert (await keys("albums"))["Dummy (Deluxe)"] == albums["Dummy"]
    assert (await keys("tracks"))["Glory Box"] == tracks["Glory Box"]
    assert (await keys("tracks"))["Mysterons (Live)"] == tracks["Mysterons"]
    # (Every tag in the files is kept for the tag editor, read with the rest.)
    (every,) = await _rows("SELECT all_tags FROM media_files WHERE path LIKE '%Mysterons%'")
    assert every[0]["family"] == "vorbis"
    assert every[0]["known"]["title"] == ["Mysterons (Live)"]
    assert every[0]["known"]["albumartist"] == ["Portishead (UK)"]


@pytest.mark.db
async def test_the_first_read_is_quick_and_the_rest_follows(
    app: FastAPI, plex: FakePlex, folder: Path
) -> None:
    """The first read is the tags alone, enough to build the library from; the rest (covers,
    lyrics, pictures) is read by the next scan: asked for when Get started is closed, else
    the scheduled one's a while later."""
    from humpback.tags.read import READER
    from humpback.worker import schedule_due_folder_scans

    owner, _ = await owner_with_library(app, plex)
    (folder / "Radiohead" / "OK Computer" / "cover.jpg").write_bytes(b"\xff\xd8not much")
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    quick = await _scanned(owner, whole=False)
    assert quick["scan_status"] == "succeeded" and quick["tracks"] > 0
    assert quick["tags_only"] is True
    assert {r for (r,) in await _rows("SELECT DISTINCT reader FROM media_files")} == {-READER}
    assert await _rows("SELECT id FROM folder_images") == []
    stats = (await _rows("SELECT stats FROM file_scans ORDER BY id"))[0][0]
    assert "lyrics" not in stats and "images" not in stats and "covers_kept" not in stats
    # (The quick look has the folders to look at already.)
    assert (await _rows("SELECT count(*) FROM music_dirs"))[0][0] > 0

    # Not closed: the scheduled scan reads the rest, a while after.
    now = dt.datetime.now(dt.UTC)
    assert await schedule_due_folder_scans(now + dt.timedelta(minutes=5)) is None
    assert await schedule_due_folder_scans(now + own_library.QUICK_WAIT) is not None
    whole = await _scanned(owner, whole=False)
    assert whole["tags_only"] is False and whole["tracks"] == quick["tracks"]
    assert {r for (r,) in await _rows("SELECT DISTINCT reader FROM media_files")} == {READER}
    assert await _rows("SELECT path FROM folder_images") == [("Radiohead/OK Computer/cover.jpg",)]
    # And a scan after that is a full one again, not quick.
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    assert (await _rows("SELECT params FROM file_scans ORDER BY id DESC LIMIT 1"))[0][0] == {}


@pytest.mark.db
async def test_the_rest_of_a_first_read_that_fails_waits_for_the_schedule(
    app: FastAPI, plex: FakePlex, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No loop: when reading the rest after a quick first read fails, it isn't asked for
    again every few minutes. The scheduled scan tries again, and the admins are told."""
    from humpback.tags import scan as scan_
    from humpback.worker import schedule_due_folder_scans

    owner, _ = await owner_with_library(app, plex)
    await owner.put(URL, json={"folder": str(folder)}, headers=CSRF)
    assert (await _scanned(owner, whole=False))["tags_only"] is True

    async def broken(*args: object, **kwargs: object) -> dict[str, int]:
        raise RuntimeError("a file the reader can't take")

    monkeypatch.setattr(scan_, "_scan", broken)
    now = dt.datetime.now(dt.UTC)
    assert await schedule_due_folder_scans(now + own_library.QUICK_WAIT) is not None
    assert (await _scanned(owner, whole=False))["scan_status"] == "failed"
    for minutes in (5, 10, 60, 24 * 60):
        later = now + own_library.QUICK_WAIT + dt.timedelta(minutes=minutes)
        assert await schedule_due_folder_scans(later) is None
    told = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["instance"]]
    assert [(n["level"], n["title"]) for n in told] == [
        ("error", "Scanning the music folders failed")
    ]
    assert told[0]["detail"] == (
        "Unexpected error; see the worker log. Humpback tries again at the next scheduled "
        "scan, or when you scan it."
    )
    # The schedule's turn: tried again, and fixed.
    monkeypatch.undo()
    week = dt.timedelta(hours=own_library.SCAN_EVERY_DEFAULT + 1)
    assert await schedule_due_folder_scans(now + week) is not None
    assert (await _scanned(owner, whole=False))["tags_only"] is False
    # (Fixed: cleared from the bell.)
    told = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["instance"]]
    assert told == []
