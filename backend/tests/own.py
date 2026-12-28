"""A library of Humpback's own for the tests, and accounts of Humpback's own to use it.

The same small library `FakePlex` has, under the same keys (artists 100-102, albums 200-203,
tracks 300-305), so a test reads the same either way: made as a scan would make it, from
files' tags (`own_library.build`), with no files behind it. What a scan doesn't give (how
popular something is, a release's kind, moods and styles) is put on afterwards, as it was
when the library came from Plex. Accounts are made by the setup code and by invite links.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import own_library
from humpback.db import get_sessionmaker
from humpback.db.models import MediaFile, OwnItem, User
from tests.fakes import CSRF, NOW, SETUP_CODE, client_for, sample_image

PASSWORD = "correct horse battery"
FOLDER = "/m"
RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"

ARTISTS = {100: "Radiohead", 101: "Portishead", 102: "Secret Band"}
# key: (title, artist, date, genres)
ALBUMS: dict[int, tuple[str, int, str, list[str]]] = {
    200: ("OK Computer", 100, "1997-05-21", ["Rock"]),
    201: ("OK Computer OKNOTOK", 100, "2017", ["Alternative"]),
    202: ("Dummy", 101, "1994", ["Trip Hop"]),
    203: ("Secret Album", 102, "2020", ["Rock"]),
}
# key: (title, album, number, popularity)
TRACKS: dict[int, tuple[str, int, int, int]] = {
    300: ("Paranoid Android", 200, 2, 1000),
    301: ("Karma Police", 200, 6, 2000),
    302: ("Karma Police (Remastered)", 201, 6, 2000),
    303: ("Lucky", 201, 11, 500),
    304: ("Glory Box", 202, 11, 800),
    305: ("Secret Song", 203, 1, 10),
}
# What isn't in the tags: put on the rows once they're made.
EXTRAS = """
UPDATE tracks SET mbid = 'track-' || item_key WHERE library_id = :sid;
UPDATE albums SET release_type = 'Compilation' WHERE library_id = :sid AND item_key = 201;
UPDATE albums SET release_type = 'EP' WHERE library_id = :sid AND item_key = 202;
UPDATE albums SET critic_rating = 9.0 WHERE library_id = :sid AND item_key = 200;
UPDATE artists SET added_at = to_timestamp(:then + item_key) WHERE library_id = :sid;
UPDATE albums SET added_at = to_timestamp(:then + item_key) WHERE library_id = :sid;
UPDATE tracks SET added_at = to_timestamp(:then + item_key) WHERE library_id = :sid;
INSERT INTO similar_artists (library_id, artist_item_key, position, name) VALUES
  (:sid, 100, 0, 'Portishead'), (:sid, 100, 1, 'Muse'), (:sid, 101, 0, 'Massive Attack');
"""
POPULARITY = {100: 3500, 101: 800, 102: 10, 200: 3000, 201: 2500, 202: 800, 203: 10}
# (Genres are in the tags: an album's and an artist's are their tracks'.)
TAGS = {
    100: [("mood", "Melancholy"), ("style", "Art Rock"), ("country", "United Kingdom")],
    200: [("mood", "Paranoid"), ("format", "Album")],
    201: [("format", "Album"), ("subformat", "Compilation")],
    202: [("format", "EP")],
}


def _sha1(album: int) -> str:
    return hashlib.sha1(f"cover-{album}".encode(), usedforsecurity=False).hexdigest()


# Each album's cover, as its files have it embedded: the album's (and its tracks') thumb.
COVERS = {album: f"/own/{_sha1(album)}" for album in ALBUMS}


def tags_of(key: int) -> dict[str, Any]:
    """The tags the file of track `key` would have."""
    title, album, number, _ = TRACKS[key]
    album_title, artist, date, genres = ALBUMS[album]
    return {
        "title": title,
        "artist": ARTISTS[artist],
        "albumartist": ARTISTS[artist],
        "album": album_title,
        "date": date,
        "track": number,
        "disc": 1,
        "genre": genres,
    } | ({"musicbrainz_albumartistid": RADIOHEAD} if artist == 100 else {})


async def signed_in(
    app: FastAPI, name: str = "owner", *, admin: httpx.AsyncClient | None = None
) -> httpx.AsyncClient:
    """Someone signed in with an account of Humpback's own: the first by the setup code (an
    admin), anyone after by an invite link the `admin` makes."""
    client = client_for(app)
    account = {"username": name, "password": PASSWORD}
    if admin is None:
        made = await client.post(
            "/api/auth/setup/account", json={**account, "setup_code": SETUP_CODE}, headers=CSRF
        )
    else:
        invite = await admin.post("/api/admin/invites", json={"note": name}, headers=CSRF)
        assert invite.status_code == 200, invite.text
        made = await client.post(
            f"/api/auth/invite/{invite.json()['token']}/account", json=account, headers=CSRF
        )
    assert made.status_code == 200, made.text
    if admin is not None:
        await _joined(name)
    return client


async def _joined(name: str) -> None:
    """Someone new is connected to the library, if there is one. "friend" has what
    `FakePlex`'s friend had on it: Glory Box rated 6 and played once."""
    async with get_sessionmaker()() as db:
        server = await own_library.find(db)
        user = await db.scalar(select(User).where(User.username == name))
        if server is None or user is None:
            return
        await own_library.connect(db, server, user)
        if name == "friend":
            await db.execute(
                text(
                    "UPDATE user_item_state SET user_rating = 6, view_count = 1"
                    " WHERE user_id = :uid AND library_id = :sid AND item_key = 304"
                ),
                {"uid": user.id, "sid": server.id},
            )
        await db.commit()


async def connection(client: httpx.AsyncClient) -> int:
    """The id of the person's connection to the library (what the API calls the server)."""
    servers = (await client.get("/api/libraries")).json()
    assert len(servers) == 1, servers
    found: int = servers[0]["id"]
    return found


def more_tags(on: int, title: str, number: int, **tags: Any) -> dict[str, Any]:
    """The tags of one more track on one of the albums above, for `more`: with whatever else
    the test wants its file to say (`artist="Portishead feat. Radiohead"`, or another
    `album` and `albumartist` for a new one)."""
    album_title, artist, date, genres = ALBUMS[on]
    return (
        {
            "title": title,
            "artist": ARTISTS[artist],
            "albumartist": ARTISTS[artist],
            "album": album_title,
            "date": date,
            "track": number,
            "disc": 1,
            "genre": genres,
        }
        | ({"musicbrainz_albumartistid": RADIOHEAD} if artist == 100 else {})
        | tags
    )


async def make_library(
    more: dict[int, dict[str, Any]] | None = None, names: dict[str, int] | None = None
) -> int:
    """The library, for everyone with an account: its rows from the tags, under the keys
    above. `more`: other files' tags, by the key their track gets; `names`: the keys new
    artists and albums of theirs get, by title (any other gets the next free one, from 1000).
    Returns the library's id."""
    more, names = more or {}, names or {}
    async with get_sessionmaker()() as db:
        server = await own_library.ensure(db, FOLDER)
        sid = server.id
        folder = await db.scalar(
            text("SELECT id FROM music_folders WHERE library_id = :sid"), {"sid": sid}
        )
        assert folder is not None
        files = [
            (key, f"{key}.flac", key * 1000, float(NOW - 10_000 + key), 240_000, tags_of(key))
            for key in TRACKS
        ] + [
            (key, f"{key}.flac", key * 1000, float(NOW - 10_000 + key % 1000), 240_000, tags)
            for key, tags in more.items()
        ]
        # The keys: each identity given the number the tests know it by.
        found = own_library.read(files, FOLDER)
        wanted: list[tuple[str, str, int]] = []
        for identity, artist in found.artists.items():
            known = [k for k, title in ARTISTS.items() if title == artist.title]
            if known or artist.title in names:
                wanted.append(("artist", identity, known[0] if known else names[artist.title]))
        for identity, album in found.albums.items():
            known = [k for k, a in ALBUMS.items() if a[0] == album.title]
            if known or album.title in names:
                wanted.append(("album", identity, known[0] if known else names[album.title]))
        for identity, track in found.tracks.items():
            wanted.append(("track", identity, track.file_id))
        db.add_all(
            OwnItem(id=key, library_id=sid, kind=kind, identity=identity)
            for kind, identity, key in wanted
        )
        await db.execute(text("SELECT setval(pg_get_serial_sequence('own_items', 'id'), 1000)"))
        db.add_all(
            MediaFile(
                library_id=sid,
                folder_id=folder,
                path=path,
                size=size,
                mtime=mtime,
                format="flac",
                duration_ms=duration,
                tags=tags,
                has_cover=True,
                cover={
                    "sha1": _sha1(TRACKS[key][1] if key in TRACKS else key),
                    "mime": "image/jpeg",
                    "bytes": 50_000,
                    "width": 1000,
                    "height": 1000,
                },
            )
            for key, path, size, mtime, duration, tags in files
        )
        await db.flush()
        await own_library.build(db, server)
        for statement in EXTRAS.strip().rstrip(";").split(";\n"):
            values = {"sid": sid, "then": NOW - 10_000}
            await db.execute(
                text(statement), {k: v for k, v in values.items() if f":{k}" in statement}
            )
        popular = (
            POPULARITY | {key: track[3] for key, track in TRACKS.items()} | dict.fromkeys(more, 100)
        )
        for table in ("artists", "albums", "tracks"):
            for key, popularity in popular.items():
                await db.execute(
                    text(
                        f"UPDATE {table} SET popularity = :p"  # noqa: S608
                        " WHERE library_id = :sid AND item_key = :k"
                    ),
                    {"p": popularity, "sid": sid, "k": key},
                )
            await db.execute(  # (as humpback.sync.places has it with one source)
                text(
                    f"UPDATE {table} i SET score = 100 * r.share FROM ("  # noqa: S608
                    " SELECT item_key, percent_rank() OVER (ORDER BY popularity) AS share"
                    f" FROM {table} WHERE library_id = :sid AND popularity > 0"
                    ") r WHERE i.library_id = :sid AND i.item_key = r.item_key"
                ),
                {"sid": sid},
            )
        for key, tags in TAGS.items():
            for kind, name in tags:
                tag = await db.scalar(
                    text(
                        "INSERT INTO tags (library_id, kind, name) VALUES (:sid, :kind, :name)"
                        " ON CONFLICT (library_id, kind, name) DO UPDATE SET name = EXCLUDED.name"
                        " RETURNING id"
                    ),
                    {"sid": sid, "kind": kind, "name": name},
                )
                await db.execute(
                    text(
                        "INSERT INTO item_tags (library_id, item_key, tag_id)"
                        " VALUES (:sid, :key, :tag)"
                    ),
                    {"sid": sid, "key": key, "tag": tag},
                )
        await db.commit()
        return sid


def keep_covers() -> None:
    """The albums' covers as kept pictures (a small JPEG each), for a test that shows one:
    the library above only says they're there."""
    from humpback.config import get_settings
    from humpback.library_client import _keep

    for album in ALBUMS:
        _keep(get_settings().data_dir, sample_image("JPEG"), _sha1(album))


async def kept_playlists() -> dict[int, dict[str, Any]]:
    """The playlists the library keeps, by key: each one's title and its tracks' keys, in
    order (`items`), and whether it has been given a picture."""
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            text("SELECT id, title, track_keys, pictured_at FROM own_playlists")
        )
        return {
            key: {"title": title, "items": list(items), "pictured": pictured is not None}
            for key, title, items, pictured in rows
        }


async def chosen_pictures(kind: str) -> dict[int, str]:
    """The pictures chosen for the library's artists ("artist") or albums ("album"), by key:
    each one's address (`/own/<sha1>`)."""
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            text("SELECT item_key, thumb FROM own_chosen_pictures WHERE kind = :kind"),
            {"kind": kind},
        )
        return {key: thumb for key, thumb in rows}


async def change(table: str, key: int, **values: Any) -> None:
    """Something about one of the library's artists, albums or tracks, set as a test needs
    it (its MusicBrainz id, say): `await change("albums", 200, mbid=...)`."""
    assert table in ("artists", "albums", "tracks") and all(c.isidentifier() for c in values)
    sets = ", ".join(f"{column} = :{column}" for column in values)
    async with get_sessionmaker()() as db:
        await db.execute(
            text(f"UPDATE {table} SET {sets} WHERE item_key = :key"),  # noqa: S608
            {**values, "key": key},
        )
        await db.commit()


async def owner_with_own_library(
    app: FastAPI,
    more: dict[int, dict[str, Any]] | None = None,
    names: dict[str, int] | None = None,
) -> tuple[httpx.AsyncClient, int]:
    """The first account (an admin, "owner") with the library, and what `FakePlex`'s owner
    had on it: Radiohead rated 8, Paranoid Android rated 10 and played five times. (`more`
    and `names`: see `make_library`.)"""
    owner = await signed_in(app)
    sid = await make_library(more, names)
    await _owners_marks(sid)
    return owner, await connection(owner)


async def _owners_marks(sid: int) -> None:
    when = dt.datetime.fromtimestamp(NOW - 500, dt.UTC)
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "UPDATE user_item_state SET user_rating = 8, last_rated_at = :at"
                " WHERE library_id = :sid AND item_key = 100"
            ),
            {"sid": sid, "at": when},
        )
        await db.execute(
            text(
                "UPDATE user_item_state SET user_rating = 10, last_rated_at = :at,"
                " view_count = 5, last_viewed_at = :at"
                " WHERE library_id = :sid AND item_key = 300"
            ),
            {"sid": sid, "at": when},
        )
        # (What the API calls a server's id is the person's connection to it.)
        await db.commit()


async def owner_with_files(
    app: FastAPI, root: Path, names: dict[str, int] | None = None
) -> tuple[httpx.AsyncClient, int]:
    """The first account with a library read from the real files under `root` (scanned as
    the worker scans it). The keys the tests know: a file named `<number>.flac` is the track
    with that key, Radiohead is 100 and OK Computer 200 (`names`: others, by title);
    anything else gets the next free one, from 1000."""
    from humpback.db.models import FileScan
    from humpback.tags.read import TagReadError, read_file
    from humpback.worker import scan_music_files

    names = {"Radiohead": 100, "OK Computer": 200} | (names or {})
    owner = await signed_in(app)
    files, stems = [], {}
    found_files = sorted(p for p in root.rglob("*") if p.is_file())  # noqa: ASYNC240
    for n, path in enumerate(found_files):
        try:
            info = read_file(path)
        except TagReadError:
            continue
        files.append((n, str(path), 1, 1.0, info.get("duration_ms"), info["tags"]))
        stems[n] = path.stem
    found = own_library.read(files, str(root))
    wanted = [
        (kind, identity, names[item.title])
        for kind, items in (("artist", found.artists), ("album", found.albums))
        for identity, item in items.items()
        if item.title in names
    ] + [
        ("track", identity, int(stems[track.file_id]))
        for identity, track in found.tracks.items()
        if stems[track.file_id].isdigit()
    ]
    async with get_sessionmaker()() as db:
        sid = (await own_library.ensure(db, str(root))).id
        db.add_all(
            OwnItem(id=key, library_id=sid, kind=kind, identity=identity)
            for kind, identity, key in wanted
        )
        await db.execute(text("SELECT setval(pg_get_serial_sequence('own_items', 'id'), 1000)"))
        await db.commit()
    asked = await owner.post("/api/own-library/scan", headers=CSRF)
    assert asked.status_code in (200, 201, 202), asked.text
    async with get_sessionmaker()() as db:
        queued = list(await db.scalars(select(FileScan.id).where(FileScan.status == "queued")))
    for scan_id in queued:
        await scan_music_files.func(scan_id=scan_id)
    state = (await owner.get("/api/own-library")).json()
    assert state["scan_status"] == "succeeded", state
    # What `FakePlex`'s owner had: Radiohead rated 8, Paranoid Android 10 and played 5 times.
    await _owners_marks(sid)
    return owner, await connection(owner)
