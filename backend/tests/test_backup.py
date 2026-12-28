"""Backups (humpback.backup), and putting one back (humpback.restore)."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi import FastAPI
from psycopg import sql
from sqlalchemy import select, text

from humpback import backup, restore, sonic_copy
from humpback.api.routes import backups as routes
from humpback.backup import BackupError, Progress
from humpback.config import Settings, get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Backup, MediaFile, MusicFolder, Notification
from tests.fakes import CSRF, FakePlex
from tests.own import signed_in
from tests.test_own_library import folder  # noqa: F401
from tests.test_own_playing import _library


def _version(tool: str) -> int:
    said = subprocess.run(  # noqa: S603 - a tool the tests found
        [tool, "--version"], capture_output=True, text=True, check=False
    ).stdout
    found = re.search(r"(\d+)\.", said)
    return int(found[1]) if found else 0


def _tools_fit() -> bool:
    """Whether pg_dump here is new enough for the test database. Always yes where
    PG_TOOLS_DIR names some (CI, with the image's own): then these tests have to pass."""
    if os.environ.get("PG_TOOLS_DIR"):
        return True
    url = os.environ.get("TEST_DATABASE_URL")
    tool = shutil.which("pg_dump")
    if not url or tool is None:
        return False
    with psycopg.connect(url) as conn:
        return _version(tool) >= conn.info.server_version // 10_000


real = pytest.mark.skipif(not _tools_fit(), reason="needs pg_dump, as new as the database")


def _touch(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_what_goes_in(tmp_path: Path) -> None:
    held, chosen = "a" * 40, "b" * 40
    for name in (
        "fonts/one.ttf",
        f"covers/aa/{held}.jpg",
        f"covers/aa/{held}.size",
        f"covers/bb/{chosen}.jpg",
        f"thumbs/aa/{held}.jpg",
        "previews/p.m4a",
        "backups/old.zip",
        "artist-art/half.jpg.part",
        "own-playlists/previews/kept.jpg",
    ):
        _touch(tmp_path / name)
    (tmp_path / "link").symlink_to(tmp_path / "fonts")

    def names(*left_out: str) -> set[str]:
        return {n.as_posix() for _, n, _ in backup.files(tmp_path, frozenset(left_out))}

    everything = {
        "fonts/one.ttf",
        f"covers/aa/{held}.jpg",
        f"covers/aa/{held}.size",
        f"covers/bb/{chosen}.jpg",
        f"thumbs/aa/{held}.jpg",
        "own-playlists/previews/kept.jpg",
    }
    assert names() == everything
    # Without the covers the music files hold: a chosen one and the small ones still go in.
    assert names(held) == {n for n in everything if not n.startswith("covers/aa/")}


def test_password_stays_off_the_command_line() -> None:
    dsn, env = backup.connection("postgresql://me:s%40cret@db:5433/music?sslmode=require")
    assert "cret" not in dsn and env["PGPASSWORD"] == "s@cret"
    assert {"host=db", "port=5433", "user=me", "dbname=music", "sslmode=require"} <= set(
        dsn.split()
    )


def _fake_plan(tmp_path: Path, script: str) -> backup.Plan:
    """A plan whose pg_dump is a script of ours."""
    tool = tmp_path / "pg_dump"
    tool.write_text(f"#!/bin/sh\n{script}\n")
    tool.chmod(0o755)
    data = tmp_path / "data"
    _touch(data / "fonts" / "one.ttf", b"letters")
    return backup.Plan("postgresql://me@db/music", data, "k", "r", True, str(tool))


def test_made_whole_or_not_at_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "music" / backup.FOLDER / "one.zip"
    target.parent.parent.mkdir()
    size = backup.make(_fake_plan(tmp_path, "echo dumped"), target, Progress())
    assert size == target.stat().st_size
    assert (target.stat().st_mode & 0o777, target.parent.stat().st_mode & 0o777) == (0o600, 0o700)
    with zipfile.ZipFile(target) as z:
        assert z.namelist() == ["backup.json", "humpback.dump", "data/fonts/one.ttf"]
        assert z.read("humpback.dump") == b"dumped\n"
    target.unlink()

    def left() -> list[Path]:
        return list(target.parent.iterdir())

    with pytest.raises(BackupError, match="couldn't be read: no such server"):
        backup.make(
            _fake_plan(tmp_path, "echo half; echo no such server >&2; exit 1"), target, Progress()
        )
    assert left() == []
    with pytest.raises(backup.Stopped):
        backup.make(_fake_plan(tmp_path, "echo dumped"), target, Progress(stop=True))
    assert left() == []
    with monkeypatch.context() as m:
        m.setattr(backup, "KEEP_FREE", 10**18)
        with pytest.raises(BackupError, match="free space"):
            backup.make(_fake_plan(tmp_path, "echo dumped"), target, Progress())
    assert left() == []
    nowhere = tmp_path / "nowhere" / backup.FOLDER / "one.zip"
    with pytest.raises(BackupError, match="couldn't be written"):
        backup.make(_fake_plan(tmp_path, "echo dumped"), nowhere, Progress())


def _zip(path: Path, **manifest: Any) -> Path:
    said = {
        "format": 1,
        "made_at": "2026-12-28T12:00:00+00:00",
        "version": "9.9",
        "revision": "7b3e9a5c2d48",
        "key": backup.fingerprint(get_settings()),
    }
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("backup.json", json.dumps(said | manifest))
        z.writestr("humpback.dump", b"dumped" * 100)
    return path


def test_looks_before_it_restores(tmp_path: Path) -> None:
    settings = get_settings()

    def look(path: Path, other_key: bool = False) -> restore.Manifest:
        with restore.opened(path) as z:
            return restore.look(z, settings, other_key)

    assert look(_zip(tmp_path / "a.zip")).version == "9.9"
    with pytest.raises(BackupError, match="newer version"):
        look(_zip(tmp_path / "b.zip", format=backup.FORMAT + 1))
    with pytest.raises(BackupError, match="newer version"):
        look(_zip(tmp_path / "c.zip", revision="ffffffffffff"))
    other = _zip(tmp_path / "d.zip", key="another")
    with pytest.raises(restore.OtherKey):
        look(other)
    assert look(other, other_key=True).key == "another"
    with pytest.raises(BackupError, match="isn't a backup"):
        look(_touch(tmp_path / "e.zip", b"not a zip"))
    with zipfile.ZipFile(tmp_path / "f.zip", "w") as z:
        z.writestr("song.flac", b"")
    with pytest.raises(BackupError, match="isn't a backup"):
        look(tmp_path / "f.zip")
    damaged = _zip(tmp_path / "g.zip")
    data = damaged.read_bytes()
    damaged.write_bytes(data.replace(b"dumpeddumped", b"dumpedDUMPED", 1))
    with pytest.raises(BackupError, match="damaged"):
        look(damaged)


def test_files_stay_in_the_data_folder(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr("data/fonts/one.ttf", b"new")
        z.writestr("elsewhere/x", b"")
    data = tmp_path / "data"
    _touch(data / "fonts" / "one.ttf", b"old")
    _touch(data / "fonts" / "two.ttf", b"two")
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert restore._files(z, data) == 1
    assert (data / "fonts" / "one.ttf").read_bytes() == b"new"
    assert (data / "fonts" / "two.ttf").exists()
    with zipfile.ZipFile(tmp_path / "b.zip", "w") as z:
        z.writestr("data/../../out", b"")
    with zipfile.ZipFile(tmp_path / "b.zip") as z, pytest.raises(BackupError, match="outside"):
        restore._files(z, data)


def _results(path: Path, tracks: int) -> Path:
    """A results file with the analyser's own kinds of tables."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE tracks (audio_id TEXT PRIMARY KEY, duration_s REAL NOT NULL);
            CREATE TABLE files (path TEXT PRIMARY KEY,
                audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE);
            CREATE INDEX files_audio ON files (audio_id);
            CREATE TABLE vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL, data BLOB NOT NULL,
                PRIMARY KEY (audio_id, kind)) WITHOUT ROWID;
            INSERT INTO meta VALUES ('format', '2');
            """
        )
        for n in range(tracks):
            db.execute("INSERT INTO tracks VALUES (?, ?)", (f"id{n:03}", n * 1.5))
            db.execute("INSERT INTO files VALUES (?, ?)", (f"{n}'s song.flac", f"id{n:03}"))
            for kind in ("clap", "effnet"):
                db.execute("INSERT INTO vectors VALUES (?, ?, ?)", (f"id{n:03}", kind, bytes([n])))
        db.commit()
    return path


def _dumped(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as db:
        return sorted(db.iterdump())


def test_sonic_results_in_pieces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sonic_copy, "TRACKS", 3)
    source = _results(tmp_path / "sonic.db", 7)
    before = _dumped(source)
    found = []
    # The analyser can write between any two pieces: the file is let go of each time.
    with closing(sqlite3.connect(source, timeout=0)) as analyser:
        for n, piece in enumerate(sonic_copy.pieces(source)):
            found.append(piece)
            analyser.execute("INSERT INTO tracks VALUES (?, 0)", (f"a{n}",))
            analyser.commit()
            analyser.execute("DELETE FROM tracks WHERE audio_id = ?", (f"a{n}",))
            analyser.commit()
    # What isn't by track, and then the three tables' for 3, 3 and 1.
    assert len(found) == 10

    target = _touch(tmp_path / "new" / "sonic.db", b"old")
    stale = _touch(target.with_name("sonic.db-journal"))
    sonic_copy.rebuild(found, target)
    assert _dumped(target) == before and not stale.exists()
    # Pieces that are no good leave the file that's there.
    with pytest.raises(sqlite3.Error):
        sonic_copy.rebuild([b"nonsense" * 100], target)
    assert _dumped(target) == before
    assert [p.name for p in target.parent.iterdir()] == ["sonic.db"]


def test_when_the_schedule_comes_round() -> None:
    day = backup.Schedule(every="day", hour=4, tz="Europe/London")
    week = backup.Schedule(every="week", weekday=6, hour=4, tz="Europe/London")

    def latest(chosen: backup.Schedule, *at: int) -> str:
        found = chosen.latest(dt.datetime(2026, *at, tzinfo=dt.UTC))  # type: ignore[arg-type]
        return found.astimezone(dt.UTC).strftime("%a %d %b %H:%M")

    assert latest(day, 12, 28, 4, 0) == "Mon 28 Dec 04:00"
    assert latest(day, 12, 28, 3, 59) == "Sun 27 Dec 04:00"
    assert latest(day, 7, 1, 3, 0) == "Wed 01 Jul 03:00"  # (four o'clock in summer)
    assert latest(week, 12, 28, 12, 0) == "Sun 27 Dec 04:00"
    assert latest(week, 12, 27, 3, 0) == "Sun 20 Dec 04:00"


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """What the routes would have queued for the worker."""
    found: list[tuple[str, int]] = []

    async def make(id_: int) -> None:
        found.append(("make", id_))

    async def delete(id_: int) -> None:
        found.append(("delete", id_))

    monkeypatch.setattr(routes, "enqueue_backup", make)
    monkeypatch.setattr(routes, "enqueue_backup_removal", delete)
    return found


@pytest.mark.db
async def test_only_admins(app: FastAPI, plex: FakePlex, folder: Path) -> None:  # noqa: F811
    owner, _, _ = await _library(app, plex, folder)
    other = await signed_in(app, "friend", admin=owner)
    assert (await owner.get("/api/admin/backups")).status_code == 200
    for path in ("", "/sizes", "/1/download"):
        assert (await other.get(f"/api/admin/backups{path}")).status_code == 403
    assert (await other.post("/api/admin/backups", json={}, headers=CSRF)).status_code == 403
    assert (await other.delete("/api/admin/backups/1", headers=CSRF)).status_code == 403


@pytest.mark.db
@real
async def test_there_and_back(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    queued: list[tuple[str, int]],
    tmp_path: Path,
) -> None:
    """One is made in the music folder and one to download; the first is restored on another
    server, over what's there."""
    owner, _, _ = await _library(app, plex, folder)
    results = _results(tmp_path / "sonic" / "sonic.db", 5)
    settings = get_settings().model_copy(update={"sonic_db": results})
    sessions = get_sessionmaker()
    _touch(settings.data_dir / "fonts" / "backup-test.ttf", b"letters")
    url = "/api/admin/backups"

    listed = (await owner.get(url)).json()
    assert listed["backups"] == []
    [music] = [f["path"] for f in listed["folders"]]
    nowhere = await owner.post(url, json={"folder": "/etc"}, headers=CSRF)
    assert nowhere.status_code == 422
    made = await owner.post(url, json={"folder": music, "sonic": True}, headers=CSRF)
    assert made.status_code == 201, made.text
    first = made.json()
    assert queued == [("make", first["id"])]
    again = await owner.post(url, json={}, headers=CSRF)
    assert again.status_code == 409
    await backup.run(sessions, settings, first["id"])
    [now] = (await owner.get(url)).json()["backups"]
    assert (now["status"], now["error"], now["kept_until"]) == ("done", None, None)
    file = Path(now["folder"]) / now["name"]
    assert file.parent == Path(music) / ".humpback-backup"
    assert file.stat().st_size == now["size"]
    # (It isn't handed out by the web app, which has no music folder.)
    assert (await owner.get(f"{url}/{first['id']}/download")).status_code == 404

    second = (await owner.post(url, json={"covers": False}, headers=CSRF)).json()
    await backup.run(sessions, settings, second["id"])
    got = await owner.get(f"{url}/{second['id']}/download")
    assert got.status_code == 200 and got.headers["content-type"] == "application/zip"
    assert second["name"] in got.headers["content-disposition"]
    download = tmp_path / "download.zip"
    download.write_bytes(got.content)
    with zipfile.ZipFile(download) as z:
        assert z.testzip() is None and "data/fonts/backup-test.ttf" in z.namelist()
        assert not any(n.startswith("data/backups") for n in z.namelist())

    async with sessions() as db:
        counts = {
            table: await db.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
            for table in ("users", "tracks", "media_files", "instance_settings")
        }
    assert counts["tracks"]

    # Another server: another database, with something in it, and another data folder.
    name = f"{urlsplit(settings.libpq_url).path.lstrip('/')}_restore"
    theirs = urlsplit(settings.libpq_url)._replace(path=f"/{name}").geturl()
    data = tmp_path / "their-data"
    theirs_sonic = _results(tmp_path / "their-sonic" / "sonic.db", 1)

    async def run(*args: str, **env: str) -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "from humpback.cli import main; main()", *args,
            env=os.environ | env
            | {"DATABASE_URL": theirs, "DATA_DIR": str(data), "SONIC_DB": str(theirs_sonic)},
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        out, _ = await process.communicate()
        assert process.returncode is not None
        return process.returncode, out.decode()

    def drop() -> None:
        with psycopg.connect(settings.libpq_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))

    drop()
    with psycopg.connect(settings.libpq_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        code, out = await run("migrate")
        assert code == 0, out
        with psycopg.connect(theirs, autocommit=True) as conn:
            conn.execute("CREATE TABLE here_before (x int)")
            # Not while Humpback's connected.
            code, out = await run("restore", str(file), "--yes")
            assert code == 1 and "still running" in out
        # Not without being told to.
        code, out = await run("restore", str(file))
        assert code == 1 and "add --yes" in out
        # A dump that can't be loaded leaves the database as it was.
        broken = _zip(tmp_path / "broken.zip")
        code, out = await run("restore", str(broken), "--yes")
        assert code == 1 and "couldn't be restored" in out
        with psycopg.connect(theirs) as conn:
            assert conn.execute("SELECT count(*) FROM here_before").fetchone() == (0,)

        code, out = await run("restore", str(file), "--yes")
        assert code == 0, out
        with psycopg.connect(theirs) as conn:
            for table, n in counts.items():
                assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (n,), table  # type: ignore[call-overload]  # noqa: S608
            for gone in ("here_before", "humpback_before_restore.users"):
                assert conn.execute("SELECT to_regclass(%s)", (gone,)).fetchone() == (None,)
            # Nothing's left waiting to run, and no backups are listed that aren't there.
            for table in backup.EMPTY:
                assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)  # type: ignore[call-overload]  # noqa: S608
        assert (data / "fonts" / "backup-test.ttf").read_bytes() == b"letters"
        assert "sonic analysis" in out and _dumped(theirs_sonic) == _dumped(results)
        # A scheduled one, with its files beside it. Alone, it changes nothing.
        async with sessions() as db:
            row = Backup(folder=music, sonic=True, scheduled=True)
            db.add(row)
            await db.commit()
            await backup.run(sessions, settings, row.id)
            await db.refresh(row)
            assert row.status == "done", row.error
            shared = backup.place(row, settings)
            shutil.copy(shared, tmp_path / "alone.zip")
            shutil.copytree(shared.parent, tmp_path / "copy")
            await backup.remove(db, settings, row)
        (data / "fonts" / "backup-test.ttf").write_bytes(b"other")
        _touch(theirs_sonic, b"other")
        code, out = await run("restore", str(tmp_path / "alone.zip"), "--yes")
        assert code == 1 and "copy the whole .humpback-backup folder" in out
        assert (data / "fonts" / "backup-test.ttf").read_bytes() == b"other"
        code, out = await run("restore", str(tmp_path / "copy" / shared.name), "--yes")
        assert code == 0, out
        assert (data / "fonts" / "backup-test.ttf").read_bytes() == b"letters"
        assert _dumped(theirs_sonic) == _dumped(results)
        # The restored database is one this version can go on with (and back up again).
        code, out = await run("migrate")
        assert code == 0, out
        again_at = tmp_path / "again.zip"
        plan = backup.Plan(theirs, data, "k", "r", True, backup.tool(settings, "pg_dump"))
        await asyncio.to_thread(backup.make, plan, again_at, Progress())
    finally:
        drop()

    # Deleted: the file goes too.
    assert (await owner.delete(f"{url}/{first['id']}", headers=CSRF)).status_code == 204
    assert queued[-1] == ("delete", first["id"])
    async with sessions() as db:
        row = await db.get(Backup, first["id"])
        assert row is not None and row.status == "deleting"
        await backup.remove(db, settings, row)
    assert not file.exists()
    assert [b["id"] for b in (await owner.get(url)).json()["backups"]] == [second["id"]]


@pytest.mark.db
async def test_stopped_failed_and_tidied(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    queued: list[tuple[str, int]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    sessions, url = get_sessionmaker(), "/api/admin/backups"
    tools = tmp_path / "tools"
    tools.mkdir()
    settings: Settings = get_settings().model_copy(update={"pg_tools_dir": tools})
    monkeypatch.setattr(backup, "TICK_S", 0.02)

    async def start() -> int:
        made = await owner.post(url, json={}, headers=CSRF)
        assert made.status_code == 201, made.text
        return int(made.json()["id"])

    async def rows() -> list[tuple[int, str, str | None]]:
        async with sessions() as db:
            found = await db.scalars(select(Backup).order_by(Backup.id))
            return [(b.id, b.status, b.error) for b in found]

    # Without the tool, it fails and says so. Then it can be taken off the list.
    one = await start()
    await backup.run(sessions, settings, one)
    [(_, status, error)] = await rows()
    assert status == "failed" and error is not None and "pg_dump couldn't be started" in error
    assert (await owner.delete(f"{url}/{one}", headers=CSRF)).status_code == 204
    assert await rows() == []

    # Deleted before the worker gets to it: it's never made.
    two = await start()
    assert (await owner.delete(f"{url}/{two}", headers=CSRF)).status_code == 204
    await backup.run(sessions, settings, two)
    assert await rows() == []

    # Deleted while it's being made: it stops, and nothing's left.
    # (Looking up how much there is comes first, and takes a while in a much-used test database.)
    begun = tmp_path / "begun"
    (tools / "pg_dump").write_text(
        f"#!/bin/sh\ntouch '{begun}'\nwhile echo more; do sleep 0.01; done\n"
    )
    (tools / "pg_dump").chmod(0o755)
    monkeypatch.setattr(backup, "CHUNK", 16)
    three = await start()
    making = asyncio.create_task(backup.run(sessions, settings, three))
    async with asyncio.timeout(60):
        while not begun.exists():  # noqa: ASYNC110
            await asyncio.sleep(0.02)
    assert [status for _, status, _ in await rows()] == ["running"]
    assert (await owner.delete(f"{url}/{three}", headers=CSRF)).status_code == 204
    async with asyncio.timeout(10):
        await making
    assert await rows() == []
    assert not [f for f in backup.downloads(settings).iterdir() if f.suffix == ".part"]
    assert all(kind == "make" for kind, _ in queued)

    # What a stopped worker left half made is closed; a day-old download goes.
    now = dt.datetime.now(dt.UTC)
    async with sessions() as db:
        half = Backup(status="running", updated_at=now - dt.timedelta(minutes=10))
        busy = Backup(status="running", updated_at=now)
        old = Backup(status="done", size=1, finished_at=now - dt.timedelta(hours=25))
        new = Backup(status="done", size=1, finished_at=now - dt.timedelta(hours=23))
        kept = Backup(
            status="done", size=1, folder=str(tmp_path), finished_at=now - dt.timedelta(days=99)
        )
        db.add_all([half, busy, old, new, kept])
        await db.commit()
        part = backup.place(half, settings)
        part = _touch(part.with_name(part.name + ".part"))
        gone = _touch(backup.place(old, settings))
        await backup.tidy(db, settings)
        left = {b.id: b.status for b in await db.scalars(select(Backup))}
        assert left == {half.id: "failed", busy.id: "running", new.id: "done", kept.id: "done"}
    assert not part.exists() and not gone.exists()


@pytest.mark.db
async def test_scans_leave_backups_alone(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    from humpback.tags import look

    await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        root = await db.scalar(select(MusicFolder.path).limit(1))
        assert root is not None
        assert await db.scalar(select(MediaFile.id).limit(1)) is not None
    _touch(Path(root) / backup.FOLDER / "one.zip")
    assert not [d for d in look.walk_dirs(Path(root)) if backup.FOLDER in d]


@pytest.mark.db
async def test_on_a_schedule(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    sessions, url = get_sessionmaker(), "/api/admin/backups"
    tools = tmp_path / "tools"
    settings = get_settings().model_copy(
        update={"pg_tools_dir": tools, "sonic_db": tmp_path / "none.db"}
    )
    listed = (await owner.get(url)).json()
    assert listed["schedule"]["on"] is False
    music = listed["folders"][0]["path"]

    chosen = listed["schedule"] | {"on": True, "every": "day", "hour": 4, "keep": 2}
    for wrong in ({}, {"folder": "/etc"}, {"folder": music, "tz": "Mars/Base"}):
        refused = await owner.put(f"{url}/schedule", json=chosen | wrong, headers=CSRF)
        assert refused.status_code == 422, wrong
    chosen["folder"] = music
    set_ = await owner.put(f"{url}/schedule", json=chosen, headers=CSRF)
    assert set_.status_code == 200, set_.text
    assert (await owner.get(url)).json()["schedule"] == chosen

    now = dt.datetime.now(dt.UTC)

    async def made(days: int) -> str | None:
        """What came of the look at the schedule that many days from now."""
        async with sessions() as db:
            row = await backup.due(db, now + dt.timedelta(days=days))
            if row is None:
                return None
            assert row.scheduled and row.folder == music
            # (Not twice, and not while it's being made.)
            assert await backup.due(db, now + dt.timedelta(days=days)) is None
            assert await backup.due(db, now + dt.timedelta(days=days + 1)) is None
            id_ = row.id
        await backup.run(sessions, settings, id_)
        async with sessions() as db:
            row = await db.get(Backup, id_)
            assert row is not None
            return row.status

    async def told() -> list[bool]:
        async with sessions() as db:
            found = await db.scalars(select(Notification).where(Notification.key == "stuck:backup"))
            return [n.resolved_at is None for n in found]

    # Not at once; then it fails (there's no pg_dump), and the admins are told, once.
    assert await made(0) is None
    assert await made(1) == "failed"
    assert await told() == [True]
    assert await made(2) == "failed"
    async with sessions() as db:
        assert len((await db.scalars(select(Backup))).all()) == 1
        # One somebody made is never deleted for being old.
        by_hand = Backup(folder=music, status="done", size=1, finished_at=now)
        db.add(by_hand)
        await db.commit()
        kept = _touch(backup.place(by_hand, settings))

    # It works again: the last two are kept.
    _touch(settings.data_dir / "fonts" / "schedule-test.ttf", b"letters")
    tools.mkdir()
    (tools / "pg_dump").write_text("#!/bin/sh\necho dumped\n")
    (tools / "pg_dump").chmod(0o755)
    assert [await made(day) for day in (3, 4, 5)] == ["done"] * 3
    assert await told() == [False]
    async with sessions() as db:
        rows = (await db.scalars(select(Backup).where(Backup.status == "done"))).all()
        assert len(rows) == 3 and kept.exists()
        assert {p.name for p in (Path(music) / backup.FOLDER).iterdir()} == {
            "files",
            *(backup.filename(r) for r in rows),
        }
        # (Each has only the database and its list.)
        for row in rows:
            if row.scheduled:
                with zipfile.ZipFile(backup.place(row, settings)) as z:
                    assert z.namelist() == ["backup.json", "humpback.dump", "files.json"]

    # The size of the analyser's results is noted for the page, and there have to be some.
    assert (await owner.get(f"{url}/sizes")).json()["sonic"] is None
    async with sessions() as db:
        await backup.note_sonic(
            db, settings.model_copy(update={"sonic_db": _touch(tmp_path / "s.db", b"12345")})
        )
        row = Backup(sonic=True)
        db.add(row)
        await db.commit()
        id_ = row.id
    assert (await owner.get(f"{url}/sizes")).json()["sonic"] == 5
    await backup.run(sessions, settings, id_)
    async with sessions() as db:
        row = await db.get(Backup, id_)
        assert row is not None and row.error is not None and "no results" in row.error
    off = await owner.put(f"{url}/schedule", json=chosen | {"on": False}, headers=CSRF)
    assert off.status_code == 200
    assert await made(9) is None
