"""Our own sonic analysis, read from humpback-sonic's results file: matched to Plex's tracks by
where the files are, and asked what sounds like what."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from sqlalchemy import text

from humpback import sonic_file
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_sync import connect, owner_with_library, run_queued_syncs, sign_in

# The file's layout, as analyser/FORMAT.md has it.
SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tracks (audio_id TEXT PRIMARY KEY, duration_s REAL NOT NULL,
    sample_rate INTEGER NOT NULL, channels INTEGER NOT NULL, codec TEXT NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0, recording_mbid TEXT, track_mbid TEXT,
    release_mbid TEXT, acoustid TEXT, analysis_version INTEGER NOT NULL,
    analysed_at TEXT NOT NULL);
CREATE TABLE files (path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
    audio_id TEXT NOT NULL);
CREATE TABLE measures (audio_id TEXT NOT NULL, name TEXT NOT NULL, value REAL, text TEXT,
    PRIMARY KEY (audio_id, name));
CREATE TABLE styles (audio_id TEXT NOT NULL, style TEXT NOT NULL, score REAL NOT NULL,
    PRIMARY KEY (audio_id, style));
CREATE TABLE vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL, model TEXT NOT NULL,
    dims INTEGER NOT NULL, rows INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (audio_id, kind));
CREATE TABLE failures (path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
    error TEXT NOT NULL, at TEXT NOT NULL);
INSERT INTO meta VALUES ('format', '1'), ('made_by', 'humpback-sonic');
"""

# Each track's numbers: Paranoid Android and Glory Box point the same way, Lucky another.
SOUNDS = {300: [1, 0, 0, 0], 301: [0.6, 0.8, 0, 0], 303: [0, 0, 1, 0], 304: [0.9, 0.1, 0, 0]}


def results_file(path: Path, sounds: dict[int, list[float]], *, version: int = 1) -> None:
    """A results file with these tracks (by Plex's key), as if analysed in /music."""
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for key, numbers in sounds.items():
        audio = f"flac-md5:{key:032x}"
        db.execute(
            "INSERT INTO tracks (audio_id, duration_s, sample_rate, channels, codec,"
            " analysis_version, analysed_at) VALUES (?, 240, 44100, 2, 'flac', ?, '')",
            (audio, version),
        )
        db.execute("INSERT INTO files VALUES (?, 1, 1, ?)", (f"/music/{key}.flac", audio))
        db.execute("INSERT INTO measures VALUES (?, 'loudness_lufs', ?, NULL)", (audio, -9.5))
        db.execute("INSERT INTO measures VALUES (?, 'key', NULL, 'A minor')", (audio,))
        db.execute("INSERT INTO measures VALUES (?, 'aggressive', ?, NULL)", (audio, version / 10))
        for i in range(7):
            db.execute("INSERT INTO styles VALUES (?, ?, ?)", (audio, f"Rock---Style {i}", i / 10))
        for kind in ("effnet_track", "clap"):
            data = np.asarray(numbers, dtype="<f2").tobytes()
            db.execute("INSERT INTO vectors VALUES (?, ?, 'm', 4, 1, ?)", (audio, kind, data))
        # (Every ten seconds' numbers are there too, and aren't for comparing tracks.)
        db.execute(
            "INSERT INTO vectors VALUES (?, 'clap_windows', 'm', 4, 3, ?)",
            (audio, np.zeros((3, 4), dtype="<f2").tobytes()),
        )
    db.execute("INSERT INTO failures VALUES ('/music/broken.mp3', 1, 1, 'no audio', '')")
    db.commit()
    db.close()


async def _folder(prefix: str | None = "/m") -> int:
    """The music folder is where the analyser read the files: /music. (A Plex server's
    folder is mapped there; a library of our own has its folder there.)"""
    async with get_sessionmaker()() as db:
        own = await db.scalar(text("SELECT id FROM libraries WHERE kind = 'own'"))
        if own is not None:
            for statement in (
                "UPDATE libraries SET library_path_prefix = '/music', local_path_prefix = '/music'",
                "UPDATE music_folders SET path = '/music'",
                "UPDATE tracks SET file_path = replace(file_path, '/m/', '/music/'),"
                " part_key = replace(part_key, '/m/', '/music/')",
            ):
                await db.execute(text(statement))
            await db.commit()
            assert isinstance(own, int)
            return own
        await db.execute(
            text("UPDATE libraries SET library_path_prefix = :p, local_path_prefix = '/music'"),
            {"p": prefix},
        )
        await db.commit()
        library_id = await db.scalar(text("SELECT id FROM libraries LIMIT 1"))
    assert isinstance(library_id, int)
    return library_id


async def _read(path: Path) -> dict[int, int]:
    async with get_sessionmaker()() as db:
        return await sonic_file.read(db, path, get_settings().data_dir)


async def test_the_file_is_matched_to_the_library(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, sid = await owner_with_library(app, plex)
    path = tmp_path / "sonic.db"
    url = f"/api/libraries/{sid}/sonic"

    # No results file: nothing happens, and the status says there's nothing.
    assert await _read(path) == {}
    assert (await owner.get(url)).json()["available"] is False

    # A file, but the music folder isn't set up: it says why.
    results_file(path, SOUNDS)
    assert await _read(path) == {}
    status = (await owner.get(url)).json()
    assert (status["available"], status["problem"]) == (False, "no-folder")

    library_id = await _folder()
    assert await _read(path) == {library_id: 4}
    status = (await owner.get(url)).json()
    assert status["available"] is True
    assert (status["tracks"], status["matched"], status["in_file"], status["unreadable"]) == (
        6,
        4,
        4,
        1,
    )

    sound = (await owner.get(f"{url}/tracks/300")).json()
    assert sound["audio_id"] == f"flac-md5:{300:032x}"
    assert sound["measures"] == {"loudness_lufs": -9.5, "key": "A minor", "aggressive": 0.1}
    # The likeliest styles, the best first.
    assert [s["style"] for s in sound["styles"]] == [f"Rock---Style {i}" for i in (6, 5, 4, 3, 2)]
    assert (await owner.get(f"{url}/tracks/302")).status_code == 404  # not analysed

    # Nearest first: Glory Box, then Karma Police; Lucky has nothing in common.
    near = (await owner.get(f"{url}/tracks/300/sounds-like")).json()
    assert [(n["item_key"], n["title"]) for n in near] == [
        (304, "Glory Box"),
        (301, "Karma Police"),
        (303, "Lucky"),
    ]
    assert near[0]["artist"] == "Portishead" and near[0]["album"] == "Dummy"
    assert near[0]["score"] > 0.99 and near[2]["score"] == 0
    assert len((await owner.get(f"{url}/tracks/300/sounds-like", params={"limit": 1})).json()) == 1
    by_clap = (await owner.get(f"{url}/tracks/300/sounds-like", params={"by": "clap"})).json()
    assert [n["item_key"] for n in by_clap] == [304, 301, 303]
    # A set of numbers the file doesn't have, a track that isn't analysed: nothing.
    assert (await owner.get(f"{url}/tracks/300/sounds-like", params={"by": "effnet"})).json() == []
    assert (await owner.get(f"{url}/tracks/302/sounds-like")).json() == []
    assert (await owner.get(f"{url}/tracks/999/sounds-like")).status_code == 404


async def test_changes_in_the_file_follow(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, sid = await owner_with_own_library(app)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    url = f"/api/libraries/{sid}/sonic"
    results_file(path, SOUNDS)
    assert await _read(path) == {library_id: 4}
    assert await _read(path) == {library_id: 4}  # (again, with nothing changed)

    # Lucky's file is gone, Karma Police's remaster is analysed, and everything was analysed
    # again by a newer version: the numbers are read again.
    sounds = {k: v for k, v in SOUNDS.items() if k != 303} | {302: [0, 0, 0, 1]}
    results_file(path, sounds, version=2)
    os.utime(path, (2_000_000_000, 2_000_000_000))
    assert await _read(path) == {library_id: 4}
    assert (await owner.get(f"{url}/tracks/303")).status_code == 404
    assert (await owner.get(f"{url}/tracks/300")).json()["measures"]["aggressive"] == 0.2
    near = (await owner.get(f"{url}/tracks/300/sounds-like")).json()
    assert [n["item_key"] for n in near] == [304, 301, 302]
    # The old numbers' files are cleared away.
    kept = sorted(p.name for p in (get_settings().data_dir / "sonic").iterdir())
    assert len(kept) == 5 and "current.json" in kept

    # A file from a newer humpback-sonic than this can read: left alone, and the status says so.
    db = sqlite3.connect(path)
    db.execute("UPDATE meta SET value = '99' WHERE key = 'format'")
    db.commit()
    db.close()
    assert await _read(path) == {}
    assert (await owner.get(url)).json()["problem"] == "newer-format"


async def test_results_put_right_in_the_file_are_read_again(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, sid = await owner_with_own_library(app)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    url = f"/api/libraries/{sid}/sonic"
    results_file(path, SOUNDS)
    assert await _read(path) == {library_id: 4}

    def put_right(revision: int | None) -> None:
        db = sqlite3.connect(path)
        db.execute("UPDATE styles SET style = 'Pop---Modern Pop' WHERE style = 'Rock---Style 6'")
        db.execute("DELETE FROM measures WHERE name = 'aggressive'")
        # (A video cover: no sound in it, so not a file that couldn't be read.)
        db.execute(
            "INSERT OR REPLACE INTO failures VALUES ('/music/cover.mp4', 1, 1, 'not audio', '')"
        )
        if revision is not None:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('revision', ?)", (str(revision),))
        db.commit()
        db.close()

    # The analyser put results right where they stood, and raised the file's revision: every
    # track's are read again, though nothing was analysed again.
    put_right(1)
    os.utime(path, (2_000_000_000, 2_000_000_000))
    assert await _read(path) == {library_id: 4}
    sound = (await owner.get(f"{url}/tracks/300")).json()
    assert sound["styles"][0]["style"] == "Pop---Modern Pop"
    assert "aggressive" not in sound["measures"]
    assert (await owner.get(url)).json()["unreadable"] == 1

    # The analyser tries a file it couldn't read again only once it changes: the admins are
    # told which, to fix. Fixed (or gone), so is the notification.
    items = (await owner.get("/api/notifications")).json()["items"]
    [told] = [n for n in items if n["instance"] and "analysed" in n["title"]]
    assert (told["level"], told["title"]) == ("warning", "Some files couldn't be analysed")
    assert told["detail"].startswith("1 file couldn't be read by the analyser.")
    assert told["detail"].endswith("The first: /music/broken.mp3 (no audio).")
    db = sqlite3.connect(path)
    db.execute("DELETE FROM failures WHERE path = '/music/broken.mp3'")
    db.commit()
    db.close()
    os.utime(path, (2_000_000_100, 2_000_000_100))
    await _read(path)
    items = (await owner.get("/api/notifications")).json()["items"]
    [told] = [n for n in items if n["instance"] and "analysed" in n["title"]]
    assert told["resolved_at"] is not None


async def test_only_what_you_can_see(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """Someone the library is shared with doesn't get tracks Plex hides from them."""
    owner, owner_sid = await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    friend_sid = await connect(friend)
    await run_queued_syncs()
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    # Secret Song (hidden from the friend) sounds exactly like Paranoid Android.
    results_file(path, SOUNDS | {305: [1, 0, 0, 0]})
    assert await _read(path) == {library_id: 5}

    near = (await owner.get(f"/api/libraries/{owner_sid}/sonic/tracks/300/sounds-like")).json()
    assert near[0]["item_key"] == 305
    url = f"/api/libraries/{friend_sid}/sonic"
    near = (await friend.get(f"{url}/tracks/300/sounds-like")).json()
    assert [n["item_key"] for n in near] == [304, 301, 303]
    assert (await friend.get(f"{url}/tracks/305")).status_code == 404
    assert (await friend.get(f"{url}/tracks/305/sounds-like")).status_code == 404


async def test_compared_with_plex(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """Of Plex's nearest tracks, how many are ours too."""
    import httpx

    from humpback import sonic, sonic_compare, sonic_tracks

    owner, sid = await owner_with_library(app, plex)
    library_id = await _folder()
    url = f"/api/libraries/{sid}/sonic/compare"
    assert (await owner.get(url)).json()["tracks"] == 0  # nothing to compare yet

    path = tmp_path / "sonic.db"
    results_file(path, SOUNDS)
    assert await _read(path) == {library_id: 4}
    # Plex: Paranoid Android's nearest is Glory Box (ours too), then a track that isn't
    # analysed (left out); Glory Box's nearest is Lucky (ours says Paranoid Android).
    plex.library.nearest = {101: [102], 300: [304, 302], 304: [303]}
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await sonic.scan(db, http, get_settings(), library_id)
        await sonic_tracks.harvest(db, http, get_settings(), library_id)
        found = await sonic_compare.compare(
            db, get_settings().data_dir, library_id, "effnet_track", depth=1, genre_least=1
        )
    assert (found.tracks, found.overlap) == (2, 0.5)
    # (Neither names a track by the same artist here.)
    assert (found.plex_same_artist, found.ours_same_artist) == (0, 0)
    assert ("Trip Hop", 1, 0.0) in found.genres and ("Rock", 1, 1.0) in found.genres
    # Every two of them (CLAP's numbers are the same as EffNet's here).
    assert sorted(found.pairs) == [
        ("effnet_track", "clap", 1.0),
        ("plex", "clap", 0.5),
        ("plex", "effnet_track", 0.5),
    ]
    # Two each: Plex knows only one analysed track for either, so there's nothing to compare.
    async with get_sessionmaker()() as db:
        few = await sonic_compare.compare(db, get_settings().data_dir, library_id, "clap", depth=2)
    assert few.tracks == 0

    out = (await owner.get(url, params={"depth": 1})).json()
    assert (out["by"], out["tracks"], out["overlap"]) == ("effnet_track", 2, 0.5)
    assert (await owner.get(url, params={"by": "effnet"})).json()["tracks"] == 0


# Two far apart (300 and 303), two on the way between them (301 nearer the first, 304 nearer
# the second), and two that sound like neither.
ON_THE_WAY = {
    300: [1, 0, 0, 0],
    301: [0.8, 0.3, 0, 0],
    304: [0.3, 0.8, 0, 0],
    303: [0, 1, 0, 0],
    302: [0, 0, 1, 0],
    305: [0, 0, 0, 1],
}


async def test_the_way_between_two(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """Our own sonic path: the tracks between two, in order, without what's like neither."""
    await owner_with_own_library(app)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    results_file(path, ON_THE_WAY)
    assert await _read(path) == {library_id: 6}
    data = get_settings().data_dir

    def audio(key: int) -> str:
        return f"flac-md5:{key:032x}"

    assert sonic_file.between(data, "effnet_track", audio(300), audio(303)) == [
        audio(301),
        audio(304),
    ]
    assert sonic_file.between(data, "effnet_track", audio(303), audio(300)) == [
        audio(304),
        audio(301),
    ]
    # Two that sound alike have nothing between them; a track that isn't there has no path.
    assert sonic_file.between(data, "effnet_track", audio(300), audio(301)) == []
    assert sonic_file.between(data, "effnet_track", audio(300), audio(999)) is None
    assert sonic_file.between(data, "nothing", audio(300), audio(303)) is None


async def test_one_model_is_gone_by_and_the_others_are_kept(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    """A track may have several models' numbers of a kind (the results file's format 2). The
    app goes by one: the commonest, or the one an admin chose; the rest stay in the file."""
    owner, sid = await owner_with_own_library(app)
    await _folder()
    path = tmp_path / "sonic.db"
    results_file(path, SOUNDS)
    db = sqlite3.connect(path)
    db.executescript(
        """
        ALTER TABLE vectors RENAME TO was;
        CREATE TABLE vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL, model TEXT NOT NULL,
            dims INTEGER NOT NULL, rows INTEGER NOT NULL, data BLOB NOT NULL,
            PRIMARY KEY (audio_id, kind, model));
        INSERT INTO vectors SELECT * FROM was;
        DROP TABLE was;
        UPDATE meta SET value = '2' WHERE key = 'format';
        """
    )
    # A newer model has analysed two of the tracks so far, and hears them the other way
    # round: by it, Paranoid Android (300) is like Lucky (303) and nothing else.
    for key, numbers in ((300, [0, 0, 0, 1]), (303, [0, 0, 0.1, 1])):
        db.execute(
            "INSERT INTO vectors VALUES (?, 'effnet_track', 'newer', 4, 1, ?)",
            (f"flac-md5:{key:032x}", np.asarray(numbers, dtype="<f2").tobytes()),
        )
    db.commit()
    db.close()
    await _read(path)
    url = f"/api/libraries/{sid}/sonic/tracks/300/sounds-like"
    before = [n["item_key"] for n in (await owner.get(url)).json()]
    assert len(before) == 3

    models = (await owner.get("/api/sonic/analyser/models")).json()
    track = next(m for m in models if m["kind"] == "effnet_track")
    assert (track["going_by"], track["chosen"]) == ("m", None)
    assert track["models"] == [{"model": "m", "tracks": 4}, {"model": "newer", "tracks": 2}]

    # Choosing the newer one: its numbers are gone by, for the tracks that have them.
    put = await owner.put(
        "/api/sonic/analyser/models",
        json={"kind": "effnet_track", "model": "newer"},
        headers=CSRF,
    )
    assert put.status_code == 200, put.text
    await _read(path)
    assert [n["item_key"] for n in (await owner.get(url)).json()] == [303]
    models = (await owner.get("/api/sonic/analyser/models")).json()
    track = next(m for m in models if m["kind"] == "effnet_track")
    assert (track["going_by"], track["chosen"]) == ("newer", "newer")
    # One nobody has numbers by can't be chosen.
    none = await owner.put(
        "/api/sonic/analyser/models", json={"kind": "clap", "model": "nope"}, headers=CSRF
    )
    assert none.status_code == 404

    # And back: nothing was thrown away.
    back = await owner.put(
        "/api/sonic/analyser/models", json={"kind": "effnet_track", "model": None}, headers=CSRF
    )
    assert back.status_code == 200
    await _read(path)
    assert [n["item_key"] for n in (await owner.get(url)).json()] == before
