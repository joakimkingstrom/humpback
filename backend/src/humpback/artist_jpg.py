"""Writing every artist's current picture into the music folder as artist.jpg (a library of
Humpback's own): the picture each artist is shown with, whether it came from Plex or was
chosen here, so the folder has it too and other players see the same. Only the worker does
this: it has the music folder.

An artist whose artist.jpg is that picture already is left alone; one whose folder can't be
told for sure (albums in several places, a folder under another name) is skipped, and so is
one in a read-only music folder.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.artwork.folders import FILE_NAME, FolderError, artist_folder, save_to_folder
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import Artist, Library
from humpback.library_client import FULL, PICTURE
from humpback.tags.pictures import cover_path, sha1

log = logging.getLogger(__name__)
SETTINGS = "own_library"
KEY = "artist_jpg"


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


def _is(target: Path, digest: str, kept: Path) -> bool:
    """Whether the file is that picture already: the picture itself, or the copy of it
    Humpback keeps (which is what gets written)."""
    try:
        there = target.read_bytes()
        return sha1(there) == digest or there == kept.read_bytes()
    except OSError:
        return False


async def write_all(db: AsyncSession, server: Library, data_dir: Path) -> dict[str, int]:
    counts = {"written": 0, "same": 0, "skipped": 0}
    artists = list(
        await db.scalars(
            select(Artist)
            .where(Artist.library_id == server.id, Artist.thumb.is_not(None))
            .order_by(Artist.item_key)
        )
    )
    for artist in artists:
        found = PICTURE.match(artist.thumb or "")
        kept = cover_path(data_dir, found[1], FULL) if found else None
        if not found or kept is None:
            counts["skipped"] += 1
            continue
        try:
            folder = await artist_folder(db, server, artist)
            if await asyncio.to_thread(_is, folder / FILE_NAME, found[1], kept):
                counts["same"] += 1
                continue
            await save_to_folder(db, server, artist, await asyncio.to_thread(kept.read_bytes))
            counts["written"] += 1
        except (FolderError, OSError) as exc:
            log.info("artist.jpg not written for %s: %s", artist.title, exc)
            counts["skipped"] += 1
    await _note(db, {"at": dt.datetime.now(dt.UTC).isoformat(), **counts})
    await db.commit()
    return counts
