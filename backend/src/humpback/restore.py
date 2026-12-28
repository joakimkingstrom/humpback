"""`humpback restore FILE`: put a backup (humpback.backup) back, in place of what's here.

Run with Humpback stopped, from the worker's image (it has the data folder and the music
folders). In this order, so that a restore that fails leaves everything as it was:

1. The file is read to its end, and compared with this server: its APP_SECRET_KEY, and
   whether this version knows the backup's database (a newer one's it doesn't).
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
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import psycopg
from alembic.script import ScriptDirectory
from alembic.util import CommandError

from humpback import backup, sonic_copy
from humpback.backup import BackupError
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


def _files(z: zipfile.ZipFile, data_dir: Path) -> int:
    n = 0
    for info in z.infolist():
        name = PurePosixPath(info.filename)
        if info.is_dir() or name.parts[0] != backup.DATA.rstrip("/"):
            continue
        inside = name.parts[1:]
        if name.is_absolute() or not inside or ".." in inside:
            raise BackupError(f"The backup has a file outside its folder: {info.filename}")
        target = data_dir.joinpath(*inside)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + backup.PART)
        with z.open(info) as source, part.open("wb") as out:
            shutil.copyfileobj(source, out, backup.CHUNK)
        os.replace(part, target)
        n += 1
    return n


def _sonic(z: zipfile.ZipFile, target: Path) -> bool:
    names = sorted(n for n in z.namelist() if n.startswith(backup.SONIC))
    if not names:
        return False
    try:
        sonic_copy.rebuild((z.read(n) for n in names), target)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(
            "Everything was restored but the sonic analysis's results, which couldn't be written"
            f" to {target}: {exc}."
        ) from exc
    return True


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
    return found


def restore(z: zipfile.ZipFile, settings: Settings) -> tuple[int, bool]:
    """Put it back (look at it first): how many files there were, and whether the sonic
    analysis's results were in it."""
    _database(z, settings)
    return _files(z, settings.data_dir), _sonic(z, settings.sonic_db)
