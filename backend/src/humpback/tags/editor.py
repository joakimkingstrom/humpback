"""The tag editor's worker side: every tag of the files someone has chosen to edit, read when
the scan read them before it kept every tag (tags/native.py). Reading only: nothing is
written here."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders
from humpback.db.models import Library, MediaFile
from humpback.tags import native
from humpback.tags.apply import _inside

log = logging.getLogger(__name__)

BATCH = 200


async def read_every_tag(db: AsyncSession, library_id: int, file_ids: list[int]) -> int:
    """Read every tag of these files (those not read so yet) and keep it with them. Returns
    how many were read."""
    server = await db.get(Library, library_id)
    if server is None:
        return 0
    roots = await music_folders.resolved(db, server)
    read = 0
    for start in range(0, len(file_ids), BATCH):
        files = list(
            await db.scalars(
                select(MediaFile).where(
                    MediaFile.library_id == library_id,
                    MediaFile.id.in_(file_ids[start : start + BATCH]),
                    MediaFile.all_tags.is_(None),
                )
            )
        )
        for media in files:
            path = await asyncio.to_thread(_inside, roots.of(media.folder_id), media.path)
            if path is None:
                continue
            every = await asyncio.to_thread(native.read_all, path)
            if every is not None:
                media.all_tags = every
                read += 1
        await db.commit()
    log.info("read every tag of %s files for the tag editor", read)
    return read
