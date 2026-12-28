"""Backups (Settings → Backup): one file with everything Humpback has made and been told, to
download or kept in a music folder.

**What's in it.** A zip: `backup.json` (when, by which version, what for), `humpback.dump`
(the whole database, pg_dump's own format), and the data folder under `data/`. A zip, because
the dump can go straight into it, without room on the disk for a second copy.

**The sonic analysis.** The analyser's own results file (its volume) goes in when asked for, in
pieces (humpback.sonic_copy): it's large, and could be made again, in days.

**What isn't.** The music files, and `.env`. `backup.json` has a fingerprint of APP_SECRET_KEY,
so a restore can say that the key isn't the one the backup's keys and tokens were encrypted
with. Folders that fill themselves again (`LEFT_OUT`) stay out too, and so do the jobs waiting
in the queue, which would all run at once on the restored server.

**Without the large covers.** They're most of the data folder. Those the music files hold are
made again the next time the folders are read (the small ones, which are always in the
backup, are shown until then). Covers that no file here holds (chosen ones) always go in.

**Where.** The worker makes them: it alone may write to the music folders. One to download is
kept in DATA_DIR/backups for a day. One in a music folder is in `.humpback-backup` there
(scans don't look in hidden folders), readable by Humpback's user only, until it's deleted.
A file has its own name only once it's whole and has been read back.

**What scheduled ones share.** The data folder and the sonic analysis are nearly the same from one
to the next. So their zips have only the database, and a list of the files that belong with it,
which are kept once for all of them, in `files` beside the zips (humpback.backup_store). One made
by hand has everything in it.

**On a schedule** (`Schedule`): every day or week, in a music folder, keeping the last few of
those made by the schedule (never deleting one somebody made). Times the server slept through
are caught up with once. The admins are told when one fails.

`humpback restore FILE` puts one back (humpback.restore)."""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from humpback import __version__, notifications, sonic_copy
from humpback.backup_store import LIST as SHARED
from humpback.backup_store import Adding, Store
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import Backup, MediaFile

log = logging.getLogger(__name__)

FORMAT = 2
WHOLE = 1  # the format of one that has everything in it
MANIFEST = "backup.json"
DUMP = "humpback.dump"
DATA = "data/"
SONIC = "sonic/"  # the analyser's results, in pieces
FOLDER = ".humpback-backup"  # in a music folder
PART = ".part"  # after the name, until it's whole

# Under DATA_DIR: folders that fill themselves again, or only pass things on.
LEFT_OUT = frozenset(
    {"backups", "cache", "exports", "folder-queue", "geoip", "imports", "previews", "transcodes"}
)
# Tables that go in empty: the job queue, and the list of backups.
EMPTY = (
    "procrastinate_jobs",
    "procrastinate_events",
    "procrastinate_periodic_defers",
    "procrastinate_workers",
    "backups",
)
# Compressed already: put in as they are.
AS_IT_IS = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".gif", ".m4a", ".mp4", ".zip", ".gz", ".woff2"}
)

DOWNLOAD_KEPT = dt.timedelta(days=1)
# Its row changes every couple of seconds while it's being made.
STALE_AFTER = dt.timedelta(minutes=5)
TICK_S = 2.0
CHUNK = 1024 * 1024
# Left free on the disk, whatever happens: the database may be on the same one.
KEEP_FREE = 1_000_000_000
# A dump is compressed, and has no indexes: at most about this share of the database's size.
DUMP_SHARE = 0.25

SONIC_KEY = "backup.sonic"
SCHEDULE_KEY = "backup.schedule"
LINK = "/settings/common/backup"
TOLD = "backup"  # what the admins are told under, when a scheduled one fails

INTERRUPTED = "Interrupted (the worker stopped). Make a new one."


class BackupError(Exception):
    """It can't be made; the message is for the admin."""


class Stopped(Exception):
    pass


@dataclass
class Progress:
    """Written by the thread that makes the backup, read by the job."""

    step: str = "database"  # database | files | sonic | check
    done: int = 0
    total: int = 0
    stop: bool = False

    def add(self, size: int) -> None:
        if self.stop:
            raise Stopped
        self.done += size


@dataclass
class Plan:
    """What a backup is made of, looked up before it's made."""

    conninfo: str
    data_dir: Path
    fingerprint: str
    revision: str | None
    covers: bool
    pg_dump: str
    database_size: int = 0
    held: frozenset[str] = field(default_factory=frozenset)  # covers the music files hold
    sonic: Path | None = None  # the analyser's results file, when it's to go in
    shared: bool = False  # files beside the zip, with those of other backups


# --- the tools ----------------------------------------------------------------------------------


def tool(settings: Settings, name: str) -> str:
    """pg_dump or pg_restore: from PG_TOOLS_DIR, or wherever PATH has it (as in the images)."""
    if settings.pg_tools_dir is not None:
        return str(settings.pg_tools_dir / name)
    found = shutil.which(name)
    if found is None:
        raise BackupError(f"{name} isn't installed here. Humpback's own images have it.")
    return found


def connection(conninfo: str) -> tuple[str, dict[str, str]]:
    """The database's address for a tool's command line, and the environment with its
    password: a command line can be read by every process on the machine."""
    parts: dict[str, Any] = conninfo_to_dict(conninfo)
    password = parts.pop("password", None)
    env = dict(os.environ)
    if password:
        env["PGPASSWORD"] = str(password)
    return make_conninfo("", **parts), env


def fingerprint(settings: Settings) -> str:
    """Tells whether two servers have the same APP_SECRET_KEY, and nothing about the key."""
    key = settings.app_secret_key.get_secret_value().encode()
    return hmac.new(key, b"humpback-backup", hashlib.sha256).hexdigest()[:16]


# --- what goes in -------------------------------------------------------------------------------


def _is_held_cover(name: Path, held: frozenset[str]) -> bool:
    """`covers/ab/ab….jpg` (or its `.size`) of a picture that's in the music files."""
    return name.parts[0] == "covers" and name.name.partition(".")[0] in held


def files(data_dir: Path, held: frozenset[str] = frozenset()) -> Iterator[tuple[Path, Path, int]]:
    """Every file of the data folder that goes in: where it is, its name under the folder,
    and its size. `held`: the covers to leave out."""
    for at, folders, names in os.walk(data_dir):
        here = Path(at)
        if here == data_dir:
            folders[:] = [f for f in folders if f not in LEFT_OUT]
        folders.sort()
        for name in sorted(names):
            path = here / name
            relative = path.relative_to(data_dir)
            if name.endswith(PART) or path.is_symlink() or _is_held_cover(relative, held):
                continue
            try:
                yield path, relative, path.stat().st_size
            except OSError:
                continue  # (gone since the folder was listed)


async def held_covers(db: AsyncSession) -> frozenset[str]:
    """The pictures the music files hold: their covers are made again from them."""
    found = await db.scalars(
        select(MediaFile.cover["sha1"].astext).where(MediaFile.cover.is_not(None)).distinct()
    )
    return frozenset(sha1 for sha1 in found if sha1)


async def database_size(db: AsyncSession) -> int:
    return int(await db.scalar(text("SELECT pg_database_size(current_database())")) or 0)


@dataclass(frozen=True)
class Sizes:
    """About how large a backup gets: the database's part, the files', and the part of the
    files that can be left out; and the sonic analysis's results, when there are any."""

    database: int
    files: int
    covers: int
    sonic: int | None


async def sizes(db: AsyncSession, settings: Settings) -> Sizes:
    held = await held_covers(db)
    database = int(await database_size(db) * DUMP_SHARE)

    def look() -> tuple[int, int]:
        total = covers = 0
        for _, name, size in files(settings.data_dir):
            total += size
            if _is_held_cover(name, held):
                covers += size
        return total, covers

    total, covers = await asyncio.to_thread(look)
    sonic = (await get_instance_value(db, SONIC_KEY) or {}).get("size")
    return Sizes(database, total, covers, sonic if isinstance(sonic, int) else None)


async def note_sonic(db: AsyncSession, settings: Settings) -> None:
    """How large the analyser's results are, kept for the page: only the worker sees them."""
    size = await asyncio.to_thread(_size, settings.sonic_db)
    if (await get_instance_value(db, SONIC_KEY) or {}).get("size") != size:
        await put_instance_value(db, SONIC_KEY, {"size": size})
        await db.commit()


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


# --- making one ---------------------------------------------------------------------------------


def _room(folder: Path, wanted: int = 0) -> None:
    if shutil.disk_usage(folder).free < wanted + KEEP_FREE:
        raise BackupError("There isn't enough free space there for the backup.")


def _copy(source: IO[bytes], target: IO[bytes], progress: Progress, folder: Path) -> int:
    size = since = 0
    while chunk := source.read(CHUNK):
        target.write(chunk)
        size += len(chunk)
        since += len(chunk)
        progress.add(len(chunk))
        if since >= 64 * CHUNK:
            _room(folder)
            since = 0
    return size


def _dump(plan: Plan, z: zipfile.ZipFile, progress: Progress, folder: Path) -> int:
    dsn, env = connection(plan.conninfo)
    command = [plan.pg_dump, "--format=custom", "--no-owner", "--no-privileges"]
    command += [f"--exclude-table-data=public.{table}" for table in EMPTY]
    command += ["--no-password", f"--dbname={dsn}"]
    with tempfile.TemporaryFile() as said:
        try:
            process = subprocess.Popen(  # noqa: S603 - our own tool, no shell
                command, stdout=subprocess.PIPE, stderr=said, env=env
            )
        except OSError as exc:
            raise BackupError(f"pg_dump couldn't be started: {exc}") from exc
        assert process.stdout is not None
        try:
            # (Its size isn't known yet, and may be over the 2 GB a plain entry takes.)
            with z.open(zipfile.ZipInfo(DUMP, _zip_time()), "w", force_zip64=True) as entry:
                size = _copy(process.stdout, entry, progress, folder)
            code = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
            process.stdout.close()
            process.wait()
        if code != 0:
            said.seek(0)
            why = said.read().decode(errors="replace").strip()
            log.error("pg_dump failed (%d): %s", code, why)
            raise BackupError(f"The database couldn't be read: {why.splitlines()[0][:300]}"
                              if why else "The database couldn't be read.")  # fmt: skip
    return size


def _zip_time(at: float | None = None) -> tuple[int, int, int, int, int, int]:
    when = time.localtime(at)
    # (A zip's dates start in 1980.)
    return (max(when[0], 1980), when[1], when[2], when[3], when[4], when[5])


def _fill(
    plan: Plan, z: zipfile.ZipFile, progress: Progress, folder: Path, adding: Adding | None = None
) -> None:
    left_out = frozenset() if plan.covers else plan.held
    manifest = {
        "format": WHOLE if adding is None else FORMAT,
        "made_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "version": __version__,
        "revision": plan.revision,
        "key": plan.fingerprint,
        "covers": plan.covers,
        "sonic": plan.sonic is not None,
    }
    z.writestr(zipfile.ZipInfo(MANIFEST, _zip_time()), json.dumps(manifest, indent=2))
    todo = list(files(plan.data_dir, left_out))
    data = sum(size for _, _, size in todo)
    guess = int(plan.database_size * DUMP_SHARE)
    sonic = (_size(plan.sonic) or 0) if plan.sonic is not None else 0
    progress.total = guess + data
    if adding is None:
        _room(folder, guess + data + sonic)
    else:  # (what has changed since the last one, as far as can be told yet)
        _read_again(adding, progress)
        new = sum(size for path, name, size in todo if _changed(adding, path, name))
        _room(folder, guess + new + (0 if adding.last and adding.last.sonic else sonic))
        progress.step, progress.done, progress.total = "database", 0, guess + data

    dumped = _dump(plan, z, progress, folder)
    progress.step, progress.done, progress.total = "files", dumped, dumped + data
    for path, name, _ in todo:
        if progress.stop:
            raise Stopped
        try:
            if adding is not None and (was := adding.unchanged(name.as_posix(), path)):
                adding.list.files.append(was)
                progress.add(was.size)
                continue
            source = path.open("rb")
        except FileNotFoundError:
            continue  # (deleted since: something newer took its place)
        with source:
            if adding is not None:
                pack = path.suffix.lower() not in AS_IT_IS
                adding.file(name.as_posix(), source, pack, progress.add)
                continue
            info = zipfile.ZipInfo(DATA + name.as_posix(), _zip_time(path.stat().st_mtime))
            info.compress_type = (
                zipfile.ZIP_STORED if path.suffix.lower() in AS_IT_IS else zipfile.ZIP_DEFLATED
            )
            with z.open(info, "w", force_zip64=True) as entry:
                _copy(source, entry, progress, folder)
    if plan.sonic is not None:
        progress.step, progress.done, progress.total = "sonic", 0, sonic
        _sonic(plan.sonic, z, progress, folder, adding)
    if adding is not None:
        info = zipfile.ZipInfo(SHARED, _zip_time())
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, adding.list.dumps())


def _changed(adding: Adding, path: Path, name: Path) -> bool:
    try:
        return adding.unchanged(name.as_posix(), path) is None
    except OSError:
        return False  # (deleted since)


def _read_again(adding: Adding, progress: Progress) -> None:
    """A part of the files the backups share, before it's relied on once more."""
    ids = adding.again()
    progress.step = "check"
    progress.total = sum(adding.store.path(i).stat().st_size for i in ids)
    for id_ in ids:
        if not adding.store.right(id_, progress.add):
            adding.damaged(id_)


def _sonic(
    path: Path, z: zipfile.ZipFile, progress: Progress, folder: Path, adding: Adding | None
) -> None:
    try:
        for n, piece in enumerate(sonic_copy.pieces(path)):
            if adding is not None:
                adding.sonic(piece)
                progress.add(len(piece))
                continue
            info = zipfile.ZipInfo(f"{SONIC}{n:06}.db", _zip_time())
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, piece, compresslevel=1)  # (numbers: little to gain from more)
            progress.add(len(piece))
            _room(folder)
    except sqlite3.Error as exc:
        raise BackupError(f"The sonic analysis's results couldn't be read: {exc}.") from exc


def check(z: zipfile.ZipFile, on_read: Callable[[int], None] = lambda _: None) -> None:
    """Read every file in it to the end, which compares it with its checksum. Raises
    BackupError for one that's damaged."""
    for info in z.infolist():
        try:
            with z.open(info) as entry:
                while chunk := entry.read(CHUNK):
                    on_read(len(chunk))
        except (zipfile.BadZipFile, EOFError, OSError, ValueError) as exc:
            raise BackupError(f"The file is damaged ({info.filename}).") from exc


def make(plan: Plan, target: Path, progress: Progress) -> int:
    """Make a backup at `target` (in a thread): its size, with what it adds to the shared files.
    Whatever goes wrong, nothing is left of it."""
    part = target.with_name(target.name + PART)
    adding: Adding | None = None
    try:
        with contextlib.suppress(FileExistsError):
            target.parent.mkdir(mode=0o700)
        if plan.shared:
            adding = Adding(Store(target.parent), _watch_room(target.parent))
        with open(os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            with zipfile.ZipFile(f, "w") as z:
                _fill(plan, z, progress, target.parent, adding)
            f.flush()
            os.fsync(f.fileno())
        size = part.stat().st_size
        with zipfile.ZipFile(part) as z:
            progress.step, progress.done = "check", 0
            progress.total = sum(info.file_size for info in z.infolist())
            if adding is not None:
                progress.total += sum(adding.added.values())
            check(z, progress.add)
        if adding is not None:
            _check_added(adding, progress)
            size += sum(adding.added.values())
        part.rename(target)
    except OSError as exc:
        part.unlink(missing_ok=True)
        if adding is not None:
            adding.undo()
        log.warning("a backup couldn't be written: %s", exc)
        raise BackupError(f"It couldn't be written there: {exc.strerror or exc}.") from exc
    except BaseException:
        part.unlink(missing_ok=True)
        if adding is not None:
            adding.undo()
        raise
    return size


def _watch_room(folder: Path) -> Callable[[int], None]:
    since = 0

    def wrote(size: int) -> None:
        nonlocal since
        since += size
        if since >= 64 * CHUNK:
            _room(folder)
            since = 0

    return wrote


def _check_added(adding: Adding, progress: Progress) -> None:
    os.sync()  # (thousands of small files: all at once, not one by one)
    for id_ in adding.added:
        if not adding.store.right(id_, progress.add):
            raise BackupError("A file that was written there couldn't be read back.")
    if adding.missing():
        raise BackupError("Files the backups share were deleted while it was made.")


def downloads(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def place(backup: Backup, settings: Settings) -> Path:
    """The file it is, or will be."""
    folder = Path(backup.folder) / FOLDER if backup.folder else downloads(settings)
    return folder / filename(backup)


def filename(backup: Backup) -> str:
    # (With its number: two may be made in the same minute.)
    return f"humpback-{backup.created_at.astimezone():%Y-%m-%d-%H%M}-{backup.id}.zip"


async def _plan(db: AsyncSession, settings: Settings, backup: Backup) -> Plan:
    if backup.sonic and _size(settings.sonic_db) is None:
        raise BackupError("There are no results of the sonic analysis here to back up.")
    covers = backup.covers
    return Plan(
        conninfo=settings.libpq_url,
        data_dir=settings.data_dir,
        fingerprint=fingerprint(settings),
        revision=await db.scalar(text("SELECT version_num FROM alembic_version")),
        covers=covers,
        pg_dump=tool(settings, "pg_dump"),
        database_size=await database_size(db),
        held=frozenset() if covers else await held_covers(db),
        sonic=settings.sonic_db if backup.sonic else None,
        shared=backup.scheduled,
    )


async def run(sessions: async_sessionmaker[AsyncSession], settings: Settings, id_: int) -> None:
    """The job: make the backup, saying on its row how far it is. Deleted meanwhile, it
    stops."""
    async with sessions() as db:
        backup = await db.get(Backup, id_)
        if backup is None or backup.status != "queued":
            return
        backup.status, backup.started_at = "running", dt.datetime.now(dt.UTC)
        backup.updated_at = backup.started_at
        await db.commit()
        target = place(backup, settings)
        progress = Progress()
        error: str | None = None
        size: int | None = None
        try:
            plan = await _plan(db, settings, backup)
            await db.commit()  # (no transaction left open meanwhile)
            working = asyncio.create_task(asyncio.to_thread(make, plan, target, progress))
            try:
                while not (await asyncio.wait({working}, timeout=TICK_S))[0]:
                    await db.refresh(backup)
                    if backup.status != "running":
                        progress.stop = True
                    backup.step = progress.step
                    backup.done, backup.total = progress.done, progress.total
                    backup.updated_at = dt.datetime.now(dt.UTC)
                    await db.commit()
                size = working.result()
            finally:
                progress.stop = True  # (the job was stopped: so is its thread)
        except Stopped:
            pass
        except BackupError as exc:
            error = str(exc)
        except Exception:
            log.exception("a backup failed")
            error = "Something went wrong. The worker's log says more."
        await db.refresh(backup)
        if backup.status != "running":  # deleted meanwhile
            await remove(db, settings, backup)
            return
        backup.status = "done" if size is not None else "failed"
        backup.size, backup.error = size, error or (INTERRUPTED if size is None else None)
        backup.finished_at = backup.updated_at = dt.datetime.now(dt.UTC)
        await _after(db, settings, backup)
        await db.commit()
        if backup.folder is not None:
            await clear_shared(backup.folder)


async def clear_shared(folder: str) -> None:
    """Delete the shared files in this music folder that no backup there needs any more. Never
    while one's being made."""
    try:
        await asyncio.to_thread(Store(Path(folder) / FOLDER).clear)
    except OSError as exc:
        log.warning("the backups' shared files couldn't be tidied: %s", exc)


async def _after(db: AsyncSession, settings: Settings, backup: Backup) -> None:
    """A scheduled one ended: the admins are told if it failed, and the oldest go if not."""
    if not backup.scheduled:
        return
    if backup.status == "failed":
        await notifications.stuck(
            db,
            TOLD,
            "The scheduled backup failed",
            f"{backup.error} It's tried again at its next time.",
            LINK,
        )
        return
    await notifications.unstuck(db, TOLD)
    keep = (await schedule(db)).keep
    await db.commit()
    made = select(Backup).where(Backup.scheduled, Backup.status == "done")
    for old in (await db.scalars(made.order_by(Backup.id.desc()).offset(keep))).all():
        await remove(db, settings, old)


async def remove(db: AsyncSession, settings: Settings, backup: Backup) -> None:
    """Delete a backup: its file, and its place on the list. Where the file can't be deleted,
    it stays on the list and says why."""
    target = place(backup, settings)

    def unlink() -> None:
        target.unlink(missing_ok=True)
        target.with_name(target.name + PART).unlink(missing_ok=True)

    try:
        await asyncio.to_thread(unlink)
    except OSError as exc:
        backup.status = "done" if backup.size is not None else "failed"
        backup.error = f"The file couldn't be deleted: {exc.strerror or exc}."
    else:
        await db.delete(backup)
    await db.commit()


async def tidy(db: AsyncSession, settings: Settings) -> None:
    """Every few minutes: downloads older than a day go, and what a stopped worker left
    half made or half deleted is finished with."""
    now = dt.datetime.now(dt.UTC)
    for backup in await db.scalars(select(Backup).order_by(Backup.id)):
        quiet = backup.updated_at < now - STALE_AFTER
        if backup.status == "deleting" and quiet:
            await remove(db, settings, backup)
        elif backup.status == "running" and quiet:
            half = place(backup, settings)
            with contextlib.suppress(OSError):
                half.with_name(half.name + PART).unlink(missing_ok=True)
            backup.status, backup.error, backup.finished_at = "failed", INTERRUPTED, now
            await _after(db, settings, backup)
            await db.commit()
        elif (
            backup.folder is None
            and backup.finished_at is not None
            and backup.finished_at < now - DOWNLOAD_KEPT
        ):
            await remove(db, settings, backup)


# --- on a schedule ------------------------------------------------------------------------------


class Schedule(BaseModel):
    """When backups are made by themselves, and what they're like."""

    on: bool = False
    every: Literal["day", "week"] = "week"
    weekday: int = Field(default=6, ge=0, le=6, description="Every week: the day (0: Monday)")
    hour: int = Field(default=4, ge=0, le=23)
    tz: str = Field(default="UTC", max_length=64, description="The time zone the hour is in")
    folder: str | None = Field(default=None, description="The music folder they're put in")
    covers: bool = Field(default=True, description="With the large covers the music files hold")
    sonic: bool = Field(default=False, description="With the sonic analysis's results")
    keep: int = Field(
        default=4, ge=1, le=60, description="How many scheduled ones are kept: the latest"
    )

    @field_validator("tz")
    @classmethod
    def _a_zone(cls, tz: str) -> str:
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone.") from exc
        return tz

    def latest(self, now: dt.datetime) -> dt.datetime:
        """The last time one was to be made, up to now."""
        local = now.astimezone(ZoneInfo(self.tz))
        at = local.replace(hour=self.hour, minute=0, second=0, microsecond=0)
        if at > local:
            at -= dt.timedelta(days=1)
        if self.every == "week":
            at -= dt.timedelta(days=(at.weekday() - self.weekday) % 7)
        return at


async def schedule(db: AsyncSession) -> Schedule:
    try:
        return Schedule.model_validate(await get_instance_value(db, SCHEDULE_KEY) or {})
    except ValidationError:
        return Schedule()


async def set_schedule(db: AsyncSession, value: Schedule) -> None:
    """The first is made at the next time, not at once for the one just gone. The caller
    commits."""
    now = dt.datetime.now(dt.UTC).isoformat()
    await put_instance_value(db, SCHEDULE_KEY, value.model_dump() | {"since": now})
    if not value.on:
        await notifications.unstuck(db, TOLD)


async def due(db: AsyncSession, now: dt.datetime | None = None) -> Backup | None:
    """The scheduled backup it's time for, put on the list (to be queued); none if it isn't
    time, or while another's being made (it's asked again in a few minutes)."""
    now = now or dt.datetime.now(dt.UTC)
    stored = await get_instance_value(db, SCHEDULE_KEY) or {}
    wanted = await schedule(db)
    if not wanted.on or wanted.folder is None or "since" not in stored:
        return None
    if wanted.latest(now) <= dt.datetime.fromisoformat(stored["since"]):
        return None
    if await db.scalar(select(Backup.id).where(Backup.status.in_(("queued", "running"))).limit(1)):
        return None
    # (One line says that it fails, not one for every time it did.)
    await db.execute(
        delete(Backup).where(Backup.scheduled, Backup.status == "failed", Backup.size.is_(None))
    )
    row = Backup(folder=wanted.folder, covers=wanted.covers, sonic=wanted.sonic, scheduled=True)
    db.add(row)
    await put_instance_value(db, SCHEDULE_KEY, stored | {"since": now.isoformat()})
    await db.commit()
    return row
