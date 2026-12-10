"""The music folders of the library of Humpback's own: it can have several, each a row
(MusicFolder) with what's allowed in it. They make one library: an artist with albums in two
folders is one artist. A file's row says which folder it's in, and its path is under that
folder, so a folder can be mounted somewhere else without anything being lost.

A Plex server has no rows here. Its one folder is the mapping on its own row (Plex's path
and the worker's), and its files' rows have no folder.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import MusicFolder, PlexServer


class NotAFolder(ValueError):
    pass


def checked(folder: str) -> str:
    """A music folder's path as it's kept: absolute, as the worker sees it."""
    path = PurePosixPath(folder.strip())
    if not path.is_absolute() or ".." in path.parts or str(path) == "/":
        raise NotAFolder("The music folder is an absolute path, such as /music.")
    return str(path)


async def of(db: AsyncSession, server_id: int) -> list[MusicFolder]:
    """A library's folders, the first first (the one whose file is kept when two folders
    have the same track)."""
    return list(
        await db.scalars(
            select(MusicFolder)
            .where(MusicFolder.server_id == server_id)
            .order_by(MusicFolder.position, MusicFolder.id)
        )
    )


def within(model: Any, server_id: int, folder_id: int | None) -> ColumnElement[bool]:
    """The rows of a files' table that are one folder's (None: a Plex server's one)."""
    return and_(model.server_id == server_id, model.folder_id.is_not_distinct_from(folder_id))


async def roots(db: AsyncSession, server: PlexServer) -> dict[int | None, str]:
    """Where each folder of a server's is, as the worker sees it, by the folder its files'
    rows name: a library of our own's folders, or a Plex server's one mapped folder (None)."""
    if server.kind != "own":
        return {None: server.local_path_prefix} if server.local_path_prefix else {}
    return {folder.id: folder.path for folder in await of(db, server.id)}


async def first_id(db: AsyncSession, server: PlexServer) -> int | None:
    """The folder of a server's first music folder's files (None: a Plex server's one)."""
    if server.kind != "own":
        return None
    folders = await of(db, server.id)
    return folders[0].id if folders else None


def name_of(path: str) -> str:
    return PurePosixPath(path).name or "Music"


async def add(
    db: AsyncSession, server: PlexServer, folder: str, name: str | None = None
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
        select(func.max(MusicFolder.position)).where(MusicFolder.server_id == server.id)
    )
    row = MusicFolder(
        server_id=server.id,
        path=path,
        name=(name or "").strip() or name_of(path),
        position=0 if last is None else last + 1,
        scan_auto=True,
    )
    db.add(row)
    await db.flush()
    return row
