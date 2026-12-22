"""Saving artist images into the artist folders (artist.jpg), next to the music.

Only the worker touches music files (the music folder is mounted on the worker alone): the
web app hands a finished image over through DATA_DIR/folder-queue and queues a job.

Plex reports file paths as Plex sees them; the owner maps Plex's prefix to where the
same files are mounted in Humpback's containers. An artist's folder is the common
parent of its albums' folders, and is only written to when it lies inside the mapped
folder and its name matches the artist, so a mapping mistake can't scatter files.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
from pathlib import Path, PurePosixPath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders
from humpback.db.models import Artist, Library, Track
from humpback.sync.parse import normalise_artist

FILE_NAME = "artist.jpg"


class FolderError(Exception):
    pass


def map_path(plex_path: str, plex_prefix: str, local_prefix: str) -> Path | None:
    plex = PurePosixPath(plex_path)
    prefix = PurePosixPath(plex_prefix)
    if not plex.is_relative_to(prefix):
        return None
    return Path(local_prefix) / plex.relative_to(prefix)


def artist_plex_folder(paths: list[str]) -> PurePosixPath | None:
    """The artist folder for its track files: Artist/Album/track -> Artist."""
    album_dirs = {PurePosixPath(p).parent for p in paths if p}
    if not album_dirs:
        return None
    common = PurePosixPath(os.path.commonpath([str(d) for d in album_dirs]))
    # One album: tracks sit in Artist/Album, so the artist is one level up.
    return common.parent if len(album_dirs) == 1 else common


async def artist_folder(db: AsyncSession, server: Library, artist: Artist) -> Path:
    """Where artist.jpg goes for this artist (raises FolderError when unsure)."""
    prefixes = await music_folders.prefixes(db, server)
    if not prefixes:
        raise FolderError("Folder saving isn't set up for this server.")
    paths = list(
        await db.scalars(
            select(Track.file_path).where(
                Track.library_id == artist.library_id,
                Track.artist_item_key == artist.item_key,
                Track.file_path.is_not(None),
            )
        )
    )
    folder = artist_plex_folder([p for p in paths if p])
    if folder is None:
        raise FolderError("There are no file paths for this artist's tracks.")
    if normalise_artist(folder.name) != normalise_artist(artist.title):
        raise FolderError(f"The artist's folder ({folder.name}) doesn't match the artist's name.")
    for shown, here in prefixes:
        local = map_path(str(folder), shown, here)
        if local is not None:
            return await asyncio.to_thread(_within, local, Path(here))
    raise FolderError(f"{folder} isn't under {' or '.join(shown for shown, _ in prefixes)}.")


def _within(local: Path, root: Path) -> Path:
    """`local` with symlinks resolved, refusing anything outside `root`."""
    resolved = local.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise FolderError("The artist's folder is outside the mapped folder.")
    return resolved


def is_dir(path: Path) -> bool:
    return path.is_dir()


def is_empty(path: Path) -> bool:
    """A folder with nothing in it: the music folder isn't mounted (compose.yaml mounts an
    empty volume when MUSIC_MOUNT isn't set)."""
    return next(path.iterdir(), None) is None


# What to do when the worker can't see the music folder.
MOUNT_HINT = "Set MUSIC_MOUNT in .env to your music folder (compose.yaml mounts it at /music)."


def _write(folder: Path, data: bytes) -> Path:
    if not folder.is_dir():
        raise FolderError(f"{folder} doesn't exist in Humpback's container (is it mounted?).")
    target = folder / FILE_NAME
    # (The same picture again is left as it is: writing it would change the folder's date, and
    # the quick look would read the folder again for nothing.)
    try:
        if target.read_bytes() == data:
            return target
    except OSError:
        pass
    tmp = folder / f".{FILE_NAME}.humpback"
    try:
        tmp.write_bytes(data)
        tmp.replace(target)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise FolderError(f"Couldn't write {target}: {exc.strerror}.") from exc
    return target


async def save_to_folder(db: AsyncSession, server: Library, artist: Artist, jpeg: bytes) -> Path:
    folder = await artist_folder(db, server, artist)
    roots = await music_folders.resolved(db, server)
    if any(folder.is_relative_to(roots.of(shut)) for shut in roots.locked):
        raise FolderError(music_folders.READ_ONLY)
    return await asyncio.to_thread(_write, folder, jpeg)


# --- handing images to the worker ------------------------------------------------------------


def queue_dir(data_dir: Path) -> Path:
    return data_dir / "folder-queue"


def queued_image(data_dir: Path, library_id: int, item_key: int) -> Path:
    return queue_dir(data_dir) / f"{library_id}-{item_key}.jpg"


def queue_image(data_dir: Path, library_id: int, item_key: int, jpeg: bytes) -> None:
    """Leave an image for the worker to write as artist.jpg (the latest one wins)."""
    target = queued_image(data_dir, library_id, item_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(jpeg)
    tmp.replace(target)


async def check_mapping(
    db: AsyncSession, server: Library, artist: Artist | None
) -> dict[str, object]:
    """Worker side: does the mapped folder exist here, and does an example artist's folder?"""
    root = Path(server.local_path_prefix or "")
    result: dict[str, object] = {"root_ok": False, "problem": None, "example": None}
    if not server.local_path_prefix or not await asyncio.to_thread(is_dir, root):
        result["problem"] = (
            f"{server.local_path_prefix} doesn't exist in the worker container. {MOUNT_HINT}"
        )
        return result
    if await asyncio.to_thread(is_empty, root):
        result["problem"] = (
            f"{server.local_path_prefix} is empty in the worker container. {MOUNT_HINT}"
        )
        return result
    result["root_ok"] = True
    if artist is not None:
        try:
            local = await artist_folder(db, server, artist)
            exists = await asyncio.to_thread(is_dir, local)
            result["example"] = {
                "artist": artist.title,
                "local_folder": str(local),
                "exists": exists,
                "problem": None if exists else "Not found in the worker container.",
            }
        except FolderError as exc:
            result["example"] = {
                "artist": artist.title,
                "local_folder": None,
                "exists": False,
                "problem": str(exc),
            }
    return result


async def write_queued(db: AsyncSession, data_dir: Path, library_id: int, item_key: int) -> None:
    """Worker side: write a queued image as the artist's artist.jpg, and record the outcome
    on the artist's artwork row."""
    from humpback.db.models import ArtistArtwork

    image = queued_image(data_dir, library_id, item_key)
    if not await asyncio.to_thread(image.exists):
        return
    jpeg = await asyncio.to_thread(image.read_bytes)
    server = await db.get(Library, library_id)
    artist = await db.get(Artist, (library_id, item_key))
    if server is None or artist is None or not server.folder_save:
        await asyncio.to_thread(image.unlink, missing_ok=True)
        return
    path: str | None = None
    error: str | None = None
    try:
        path = str(await save_to_folder(db, server, artist, jpeg))
    except FolderError as exc:
        error = str(exc)
    row = await db.get(ArtistArtwork, (library_id, item_key))
    if row is not None:
        row.folder_path = path
        row.folder_error = error
        row.folder_saved_at = dt.datetime.now(dt.UTC)
    await db.commit()
    await asyncio.to_thread(image.unlink, missing_ok=True)


async def check_server(db: AsyncSession, server: Library) -> None:
    """Worker side: check the folder mapping on the server's most popular artist (a likely,
    well-filed one) and keep the result on the server for the settings page."""
    artist = await db.scalar(
        select(Artist)
        .where(Artist.library_id == server.id, Artist.title.not_ilike("various%"))
        .order_by(Artist.popularity.desc().nulls_last(), Artist.item_key)
        .limit(1)
    )
    result = await check_mapping(db, server, artist)
    server.folder_check = {
        **(server.folder_check or {}),
        **result,
        "checked_at": dt.datetime.now(dt.UTC).isoformat(),
    }
    await db.commit()
