"""Writing the covers chosen here into the music folder as cover.jpg (a library of
Humpback's own): a cover picked for an album is kept with Humpback's data, so the folder
and other players don't have it until it's written there. Only the worker does this: it has
the music folder.

Only albums whose cover was chosen here (humpback.own_pictures) are touched. One whose
cover.jpg is that picture already is left alone; one whose tracks aren't all in one folder
is skipped (there's no one place for its cover), and so is one in a read-only music folder.
A cover.jpg that's there and is another picture is replaced: the chosen one is the one shown.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, own_pictures
from humpback.artwork.folders import FolderError, _within, map_path
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import Album, Library, Track
from humpback.library_client import FULL, PICTURE
from humpback.tags.pictures import cover_path, sha1

log = logging.getLogger(__name__)
SETTINGS = "own_library"
KEY = "cover_jpg"
FILE_NAME = "cover.jpg"


async def last(db: AsyncSession) -> dict[str, Any]:
    """How the last writing went ({} before the first): at, written, same, skipped; or
    requested_at alone while one waits or runs."""
    found = (await get_instance_value(db, SETTINGS) or {}).get(KEY)
    return found if isinstance(found, dict) else {}


async def _note(db: AsyncSession, value: dict[str, Any]) -> None:
    await put_instance_value(
        db, SETTINGS, (await get_instance_value(db, SETTINGS) or {}) | {KEY: value}
    )


async def asked(db: AsyncSession) -> None:
    await _note(db, {"requested_at": dt.datetime.now(dt.UTC).isoformat()})


async def album_folder(db: AsyncSession, server: Library, album_key: int) -> Path:
    """The one folder an album's files are in, as the worker sees it (FolderError when
    there isn't one, or it's outside the music folders or read only)."""
    paths = await db.scalars(
        select(Track.file_path).where(
            Track.library_id == server.id,
            Track.album_item_key == album_key,
            Track.file_path.is_not(None),
        )
    )
    folders = {PurePosixPath(p).parent for p in paths if p}
    if len(folders) != 1:
        raise FolderError("The album's files aren't in one folder.")
    folder = folders.pop()
    for shown, here in await music_folders.prefixes(db, server):
        local = map_path(str(folder), shown, here)
        if local is not None:
            resolved = await asyncio.to_thread(_within, local, Path(here))
            roots = await music_folders.resolved(db, server)
            if any(resolved.is_relative_to(roots.of(shut)) for shut in roots.locked):
                raise FolderError(music_folders.READ_ONLY)
            return resolved
    raise FolderError(f"{folder} isn't in a music folder.")


def _is(target: Path, digest: str, kept: Path) -> bool:
    """Whether the file is that picture already: the picture itself, or the copy of it
    Humpback keeps (which is what gets written)."""
    try:
        there = target.read_bytes()
        return sha1(there) == digest or there == kept.read_bytes()
    except OSError:
        return False


def _write(folder: Path, data: bytes) -> None:
    if not folder.is_dir():
        raise FolderError(f"{folder} doesn't exist in Humpback's container (is it mounted?).")
    target = folder / FILE_NAME
    tmp = folder / f".{FILE_NAME}.humpback"
    try:
        tmp.write_bytes(data)
        tmp.replace(target)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise FolderError(f"Couldn't write {target}: {exc.strerror}.") from exc


async def write_all(db: AsyncSession, server: Library, data_dir: Path) -> dict[str, int]:
    counts = {"written": 0, "same": 0, "skipped": 0}
    chosen = await own_pictures.chosen(db, server.id, "album")
    here = set(
        await db.scalars(
            select(Album.item_key).where(Album.library_id == server.id, Album.item_key.in_(chosen))
        )
        if chosen
        else []
    )
    for key in sorted(here):
        found = PICTURE.match(chosen[key] or "")
        kept = cover_path(data_dir, found[1], FULL) if found else None
        if not found or kept is None:
            counts["skipped"] += 1
            continue
        try:
            folder = await album_folder(db, server, key)
            if await asyncio.to_thread(_is, folder / FILE_NAME, found[1], kept):
                counts["same"] += 1
                continue
            await asyncio.to_thread(_write, folder, await asyncio.to_thread(kept.read_bytes))
            counts["written"] += 1
        except (FolderError, OSError) as exc:
            log.info("cover.jpg not written for album %s: %s", key, exc)
            counts["skipped"] += 1
    await _note(db, {"at": dt.datetime.now(dt.UTC).isoformat(), **counts})
    await db.commit()
    return counts
