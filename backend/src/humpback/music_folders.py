"""The music folders of the library of Humpback's own: it can have several, each a row
(MusicFolder) with what's allowed in it. They make one library: an artist with albums in two
folders is one artist. A file's row says which folder it's in, and its path is under that
folder, so a folder can be mounted somewhere else without anything being lost.

A Plex server has no rows here. Its one folder is the mapping on its own row (Plex's path
and the worker's), and its files' rows have no folder.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import FileScan, Library, MediaFile, MusicFolder, TagChange


class NotAFolder(ValueError):
    pass


def checked(folder: str) -> str:
    """A music folder's path as it's kept: absolute, as the worker sees it."""
    path = PurePosixPath(folder.strip())
    if not path.is_absolute() or ".." in path.parts or str(path) == "/":
        raise NotAFolder("The music folder is an absolute path, such as /music.")
    return str(path)


async def of(db: AsyncSession, library_id: int) -> list[MusicFolder]:
    """A library's folders, the first first (the one whose file is kept when two folders
    have the same track)."""
    return list(
        await db.scalars(
            select(MusicFolder)
            .where(MusicFolder.library_id == library_id)
            .order_by(MusicFolder.position, MusicFolder.id)
        )
    )


# The tracks with a file in one of the folders and none anywhere else.
_ONLY_IN = """
    SELECT DISTINCT m.item_key FROM media_files m
    WHERE m.library_id = :library_id AND m.folder_id = ANY(:folders) AND m.item_key IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM media_files o
          WHERE o.library_id = m.library_id AND o.item_key = m.item_key
            AND (o.folder_id IS NULL OR o.folder_id <> ALL(:folders))
      )
"""


async def tracks_only_in(db: AsyncSession, library_id: int, folders: list[int]) -> set[int]:
    """The tracks whose files are all in these folders, to leave out (a track with a file in
    another folder too stays: it's in that one as well)."""
    if not folders:
        return set()
    rows = await db.scalars(text(_ONLY_IN), {"library_id": library_id, "folders": folders})
    return {int(key) for key in rows}


def within(model: Any, library_id: int, folder_id: int | None) -> ColumnElement[bool]:
    """The rows of a files' table that are one folder's (None: a Plex server's one)."""
    return and_(model.library_id == library_id, model.folder_id.is_not_distinct_from(folder_id))


async def roots(db: AsyncSession, server: Library) -> dict[int | None, str]:
    """Where each folder of a server's is, as the worker sees it, by the folder its files'
    rows name: a library of our own's folders, or a Plex server's one mapped folder (None)."""
    if server.kind != "own":
        return {None: server.local_path_prefix} if server.local_path_prefix else {}
    return {folder.id: folder.path for folder in await of(db, server.id)}


async def first_id(db: AsyncSession, server: Library) -> int | None:
    """The folder of a server's first music folder's files (None: a Plex server's one)."""
    if server.kind != "own":
        return None
    folders = await of(db, server.id)
    return folders[0].id if folders else None


# Where a folder that isn't the library's (any more) is looked for: nowhere, so a change
# to a file in it fails, and nothing is ever written somewhere else instead.
GONE = Path("/nonexistent/humpback-music-folder")


@dataclass
class Roots:
    """Where each folder of a server's is, for whoever reads or changes its files: the real
    place (links followed) by the folder its files' rows name, and the path its tracks'
    files are under in the library (Plex's path to it; a folder of our own's own path)."""

    paths: dict[int | None, Path]
    shown: dict[int | None, str]
    # Folders whose files aren't to be changed (their own "Allow changing files" is off).
    locked: frozenset[int | None] = frozenset()

    def of(self, folder_id: int | None) -> Path:
        return self.paths.get(folder_id, GONE)

    def track_path(self, folder_id: int | None, relative: str) -> str | None:
        prefix = self.shown.get(folder_id)
        return str(PurePosixPath(prefix) / relative) if prefix else None

    def __bool__(self) -> bool:
        return bool(self.paths)


async def resolved(db: AsyncSession, server: Library) -> Roots:
    """A server's folders, as they are on disk now (empty: no music folder set up)."""
    places = await roots(db, server)

    def resolve() -> dict[int | None, Path]:
        return {folder_id: Path(path).resolve() for folder_id, path in places.items()}

    shown: dict[int | None, str] = {}
    if server.kind == "own":
        shown = dict(places)
    elif places and server.library_path_prefix:
        shown = {None: server.library_path_prefix}
    return Roots(await asyncio.to_thread(resolve), shown, await locked(db, server))


READ_ONLY = "This music folder is read only (Settings → Library → Folders)."


async def locked(db: AsyncSession, server: Library) -> frozenset[int | None]:
    """The folders of a library of our own whose files aren't to be changed. (A Plex
    server's one folder goes by the server's switch alone.)"""
    if server.kind != "own":
        return frozenset()
    return frozenset(f.id for f in await of(db, server.id) if not f.tag_editing)


async def refuse_locked(db: AsyncSession, set_id: int, shut: frozenset[int | None]) -> int:
    """Fail an edit's waiting changes to files in read-only folders, before anything is
    written: by the folder the file is in now, or the one the change names."""
    ids = [f for f in shut if f is not None]
    if not ids:
        return 0
    now = (
        select(MediaFile.folder_id).where(MediaFile.id == TagChange.media_file_id).scalar_subquery()
    )
    done = await db.execute(
        update(TagChange)
        .where(
            TagChange.change_set_id == set_id,
            TagChange.status == "pending",
            func.coalesce(now, TagChange.folder_id).in_(ids),
        )
        .values(status="failed", error=READ_ONLY)
        .execution_options(synchronize_session=False)
    )
    return int(getattr(done, "rowcount", 0) or 0)


async def allow_changes(db: AsyncSession, server: Library, folder_id: int, on: bool) -> None:
    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.tag_editing = on
    await db.flush()
    await _any_allowed(db, server)


async def tag_arrivals(db: AsyncSession, server: Library, folder_id: int, on: bool) -> None:
    """Whether files that arrive in it get their release's tags (humpback.tags.arrivals).
    Switched off, what's waiting is forgotten."""
    from humpback.db.models import TagArrival

    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.tag_arrivals = on
    if not on:
        await db.execute(
            delete(TagArrival).where(
                TagArrival.folder_id == folder_id, TagArrival.state == "waiting"
            )
        )
    await db.flush()


async def scan_automatically(db: AsyncSession, server: Library, folder_id: int, on: bool) -> None:
    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.scan_auto = on
    await db.flush()


async def quick_scans(db: AsyncSession, server: Library, folder_id: int, on: bool) -> None:
    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.quick_auto = on
    await db.flush()


async def act_on_new(db: AsyncSession, server: Library, folder_id: int, on: bool) -> None:
    """Whether the actions on import (humpback.new_music) run for what's new in a folder."""
    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.new_music = on
    await db.flush()


async def last_scans(db: AsyncSession, library_id: int) -> dict[int, dt.datetime]:
    """When each folder was last scanned through (by a scan of it, or of them all)."""
    rows = (
        await db.execute(
            select(FileScan.folder_id, func.max(FileScan.finished_at))
            .where(
                FileScan.library_id == library_id,
                FileScan.kind == "scan",
                FileScan.status == "succeeded",
            )
            .group_by(FileScan.folder_id)
        )
    ).all()
    whole = next((at for folder_id, at in rows if folder_id is None), None)
    out: dict[int, dt.datetime] = {}
    for folder in await of(db, library_id):
        own = next((at for folder_id, at in rows if folder_id == folder.id), None)
        # (A folder added after the last scan of them all wasn't in it.)
        if whole is not None and whole < folder.created_at:
            whole_for = None
        else:
            whole_for = whole
        latest = max((at for at in (own, whole_for) if at is not None), default=None)
        if latest is not None:
            out[folder.id] = latest
    return out


async def due(
    db: AsyncSession, server: Library, every: dt.timedelta, now: dt.datetime
) -> tuple[list[int], bool]:
    """The folders the scheduled scan should read now: those scanned automatically whose
    last scan was asked for longer ago than `every` (so one that fails isn't tried again at
    once). And whether that's every folder the library has."""
    folders = await of(db, server.id)
    rows = (
        await db.execute(
            select(FileScan.folder_id, func.max(FileScan.created_at))
            .where(FileScan.library_id == server.id, FileScan.kind == "scan")
            .group_by(FileScan.folder_id)
        )
    ).all()
    asked = dict(rows)
    whole = asked.get(None)
    out = []
    for folder in folders:
        if not folder.scan_auto:
            continue
        times = [asked.get(folder.id)]
        if whole is not None and whole >= folder.created_at:
            times.append(whole)
        latest = max((at for at in times if at is not None), default=None)
        if latest is None or now - latest >= every:
            out.append(folder.id)
    return out, bool(out) and len(out) == len(folders)


async def _any_allowed(db: AsyncSession, server: Library) -> None:
    """The library's own row says whether any of its folders' files may be changed (what
    asks "can anything be edited here at all" goes by it)."""
    server.tag_editing = any(f.tag_editing for f in await of(db, server.id))
    await db.flush()


async def allow_all(db: AsyncSession, server: Library, on: bool) -> None:
    """The library's switch as it was before folders had their own: on allows the first
    folder (the one there was), off shuts every folder."""
    folders = await of(db, server.id)
    for i, folder in enumerate(folders):
        if not on:
            folder.tag_editing = False
        elif i == 0:
            folder.tag_editing = True
    server.tag_editing = on and bool(folders)
    await db.flush()


def folder_of(change: Any, media: Any = None) -> int | None:
    """The folder a change to a file is made in: the file's own, as it is now, or the one
    the change names (a change with no file of its own)."""
    found: int | None = media.folder_id if media is not None else change.folder_id
    return found


async def prefixes(db: AsyncSession, server: Library) -> list[tuple[str, str]]:
    """How a track's file path leads to the file here: (the path it's under in the library,
    the folder that is for the worker), for each folder. A Plex server's one mapping, or a
    library of our own's folders (each under its own path)."""
    if server.kind != "own":
        if server.library_path_prefix and server.local_path_prefix:
            return [(server.library_path_prefix, server.local_path_prefix)]
        return []
    return [(folder.path, folder.path) for folder in await of(db, server.id)]


async def remove(db: AsyncSession, server: Library, folder_id: int) -> None:
    """Take a folder out of the library: its files' rows go with it (the files stay where
    they are), and the next scan takes its tracks out. Never the only one."""
    folders = await of(db, server.id)
    gone = next((f for f in folders if f.id == folder_id), None)
    if gone is None:
        raise NotAFolder("No such folder.")
    left = [f for f in folders if f.id != folder_id]
    if not left:
        raise NotAFolder("The library's only folder can't be taken out.")
    await db.delete(gone)
    # (The server's own row names the first folder.)
    server.library_path_prefix = server.local_path_prefix = left[0].path
    await db.flush()
    await _any_allowed(db, server)


async def rename(db: AsyncSession, server: Library, folder_id: int, name: str) -> None:
    folder = next((f for f in await of(db, server.id) if f.id == folder_id), None)
    if folder is None:
        raise NotAFolder("No such folder.")
    folder.name = name.strip()[:255] or name_of(folder.path)
    await db.flush()


async def make_first(db: AsyncSession, server: Library, folder_id: int) -> bool:
    """Put a folder before the others: when two have the same track of the same release, the
    first folder's file is the one kept (so the library is built again after this). Returns
    whether anything changed."""
    folders = await of(db, server.id)
    chosen = next((f for f in folders if f.id == folder_id), None)
    if chosen is None:
        raise NotAFolder("No such folder.")
    if folders[0].id == folder_id:
        return False
    for position, folder in enumerate([chosen, *(f for f in folders if f.id != folder_id)]):
        folder.position = position
    # (The server's own row names the first folder.)
    server.library_path_prefix = server.local_path_prefix = chosen.path
    await db.flush()
    return True


def name_of(path: str) -> str:
    return PurePosixPath(path).name or "Music"


async def add(
    db: AsyncSession, server: Library, folder: str, name: str | None = None
) -> MusicFolder:
    """Another folder for the library, after the ones it has. It can't be inside one of them,
    nor hold one: a file would be read twice."""
    path = checked(folder)
    mine = PurePosixPath(path)
    for other in await of(db, server.id):
        theirs = PurePosixPath(other.path)
        if mine == theirs:
            raise NotAFolder("That folder is one of the library's already.")
        if mine.is_relative_to(theirs) or theirs.is_relative_to(mine):
            raise NotAFolder(f"That folder and {other.path} are inside one another.")
    last = await db.scalar(
        select(func.max(MusicFolder.position)).where(MusicFolder.library_id == server.id)
    )
    row = MusicFolder(
        library_id=server.id,
        path=path,
        name=(name or "").strip() or name_of(path),
        position=0 if last is None else last + 1,
        scan_auto=True,
        quick_auto=True,
    )
    db.add(row)
    await db.flush()
    return row
