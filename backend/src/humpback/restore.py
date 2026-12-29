"""`humpback restore FILE`: put a backup (humpback.backup) back, in place of what's here.

Run with Humpback stopped, from the worker's image (it has the data folder and the music
folders). In this order, so that a restore that fails leaves everything as it was:

1. The file, and what it shares with other backups, is read to its end and compared with this
   server: its APP_SECRET_KEY, and whether this version knows the backup's database (a newer
   one's it doesn't).
2. The database that's here is put aside (its schema renamed), the backup's restored beside
   it, and brought up to date. Only then does the old one go; if anything fails, it comes back.
3. The data folder's files are put back, over those with the same names. Others stay. The
   sonic analysis's results, if they're in it, take the place of those here."""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from typing import IO

import psycopg
from alembic.script import ScriptDirectory
from alembic.util import CommandError

from humpback import backup, backup_store, sonic_copy
from humpback.backup import BackupError
from humpback.backup_store import Listing, Store
from humpback.config import Settings
from humpback.migrate import alembic_config, migrate

log = logging.getLogger(__name__)

ASIDE = "humpback_before_restore"


class OtherKey(BackupError):
    """The backup is from a server with another APP_SECRET_KEY."""


@dataclass(frozen=True)
class Manifest:
    made_at: str
    version: str
    revision: str
    key: str


def read(z: zipfile.ZipFile) -> Manifest:
    try:
        said = json.loads(z.read(backup.MANIFEST))
        z.getinfo(backup.DUMP)
        if int(said["format"]) > backup.FORMAT:
            raise BackupError("A newer version of Humpback made this backup. Update first.")
        return Manifest(
            str(said["made_at"]), str(said["version"]), str(said["revision"]), str(said["key"])
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise BackupError("That file isn't a backup of Humpback's.") from exc


def _known(revision: str) -> bool:
    try:
        return ScriptDirectory.from_config(alembic_config()).get_revision(revision) is not None
    except CommandError:
        return False


def _in_use(conn: psycopg.Connection) -> bool:
    row = conn.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND pid <> pg_backend_pid() AND backend_type = 'client backend'"
    ).fetchone()
    return bool(row and row[0])


def _schema(conn: psycopg.Connection, name: str) -> bool:
    row = conn.execute("SELECT to_regnamespace(%s) IS NOT NULL", (name,)).fetchone()
    return bool(row and row[0])


def _load(z: zipfile.ZipFile, settings: Settings) -> None:
    dsn, env = backup.connection(settings.libpq_url)
    command = [
        backup.tool(settings, "pg_restore"),
        *("--no-owner", "--no-privileges", "--exit-on-error", "--no-password"),
        f"--dbname={dsn}",
    ]
    with tempfile.TemporaryFile() as said:
        process = subprocess.Popen(  # noqa: S603 - our own tool, no shell
            command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=said, env=env
        )
        assert process.stdin is not None
        try:
            with z.open(backup.DUMP) as dump, process.stdin:
                shutil.copyfileobj(dump, process.stdin, backup.CHUNK)
        except BrokenPipeError:
            pass  # (it gave up: it says why itself)
        if process.wait() != 0:
            said.seek(0)
            why = said.read().decode(errors="replace").strip()
            raise BackupError(f"The database couldn't be restored:\n{why}")


def _database(z: zipfile.ZipFile, settings: Settings) -> None:
    with psycopg.connect(settings.libpq_url, autocommit=True) as conn:
        if _in_use(conn):
            raise BackupError(
                "Humpback is still running. Stop it first: "
                "docker compose stop frontend worker echo sonic"
            )
        if _schema(conn, ASIDE):
            # A restore that was cut off: what was here before it is the one to go by.
            conn.execute(
                f"DROP SCHEMA IF EXISTS public CASCADE; ALTER SCHEMA {ASIDE} RENAME TO public"
            )
        conn.execute(f"ALTER SCHEMA public RENAME TO {ASIDE}; CREATE SCHEMA public")
        try:
            _load(z, settings)
            migrate()
        except BaseException:
            conn.execute(f"DROP SCHEMA public CASCADE; ALTER SCHEMA {ASIDE} RENAME TO public")
            log.warning("the restore failed: the database is as it was")
            raise
        conn.execute(f"DROP SCHEMA {ASIDE} CASCADE")


def _shared(z: zipfile.ZipFile) -> tuple[Store, Listing] | None:
    """The files beside this backup that belong to it, for a scheduled one."""
    try:
        found = backup_store.listing(z)
    except ValueError as exc:
        raise BackupError("The file is damaged (its list of files).") from exc
    return (Store(Path(z.filename or "").parent), found) if found else None


def _check_shared(store: Store, found: Listing) -> None:
    ids = found.ids()
    if ids and not store.root.is_dir():
        raise BackupError(
            f"The files that belong to this backup aren't here ({store.root}). Scheduled backups"
            f" share them: copy the whole {backup.FOLDER} folder, not only the one file."
        )
    wrong = sorted(i for i in ids if not store.right(i))
    if wrong:
        raise BackupError(
            f"{len(wrong)} of the backup's {len(ids)} shared files are missing or damaged,"
            f" the first of them {store.path(wrong[0])}. Try another backup."
        )


def _entries(z: zipfile.ZipFile) -> Iterator[tuple[str, Callable[[], IO[bytes]]]]:
    """The data folder's files, each with how to open it."""
    for info in z.infolist():
        if info.filename.startswith(backup.DATA) and not info.is_dir():
            yield info.filename, partial(z.open, info)
    if shared := _shared(z):
        store, found = shared
        for file in found.files:
            yield backup.DATA + file.name, partial(store.open, file.id)


def _files(z: zipfile.ZipFile, data_dir: Path) -> int:
    n = 0
    for named, opening in _entries(z):
        name = PurePosixPath(named)
        inside = name.parts[1:]
        if name.is_absolute() or not inside or ".." in inside:
            raise BackupError(f"The backup has a file outside its folder: {named}")
        target = data_dir.joinpath(*inside)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + backup.PART)
        with opening() as source, part.open("wb") as out:
            shutil.copyfileobj(source, out, backup.CHUNK)
        os.replace(part, target)
        n += 1
    return n


def _sonic(z: zipfile.ZipFile, target: Path) -> bool:
    names = sorted(n for n in z.namelist() if n.startswith(backup.SONIC))
    pieces = (z.read(n) for n in names)
    if shared := _shared(z):
        store, listed = shared
        names, pieces = listed.sonic, (_whole(store, i) for i in listed.sonic)
    if not names:
        return False
    try:
        sonic_copy.rebuild(pieces, target)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(
            "Everything was restored but the sonic analysis's results, which couldn't be written"
            f" to {target}: {exc}."
        ) from exc
    return True


def _whole(store: Store, id_: str) -> bytes:
    with store.open(id_) as source:
        return source.read()


def opened(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise BackupError("That file isn't a backup of Humpback's.") from exc
    except OSError as exc:
        raise BackupError(f"{path} couldn't be opened: {exc.strerror or exc}.") from exc


def look(z: zipfile.ZipFile, settings: Settings, other_key: bool = False) -> Manifest:
    """Read the whole file, and compare it with this server. Changes nothing."""
    found = read(z)
    if not _known(found.revision):
        raise BackupError(
            f"A newer version of Humpback made this backup ({found.version}). Update first."
        )
    if found.key != backup.fingerprint(settings) and not other_key:
        raise OtherKey(
            "This backup is from a server with another APP_SECRET_KEY. Put that server's key in "
            ".env and try again. If you no longer have it, add --other-key: everything is "
            "restored, but everyone has to sign in again, and the keys and tokens for other "
            "services have to be entered again."
        )
    backup.check(z)
    if shared := _shared(z):
        _check_shared(*shared)
    return found


def restore(z: zipfile.ZipFile, settings: Settings) -> tuple[int, bool]:
    """Put it back (look at it first): how many files there were, and whether the sonic
    analysis's results were in it."""
    _database(z, settings)
    return _files(z, settings.data_dir), _sonic(z, settings.sonic_db)
