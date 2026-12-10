"""Writing whose song a cover is into the music files: the "original artist" tag (ID3's
TOPE frame; ORIGINALARTIST in FLAC, Ogg and MP4), as the library shows it: the cover songs
found (see humpback.cover_songs), by the Ingest rules (humpback.take_in.apply_covers). Only
files matched to a track with a known original artist, and whose tag says something else;
recorded as one edit, so it can be undone.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import MediaFile, Track
from humpback.tags.plexsync import Planned
from humpback.tags.read import unread_fields
from humpback.tags.write import clean

FIELD = "originalartist"


async def plan(db: AsyncSession, server_id: int) -> list[Planned]:
    """Every file whose original artist tag should change."""
    rows = await db.execute(
        select(
            MediaFile.id,
            MediaFile.path,
            MediaFile.tags,
            MediaFile.reader,
            Track.rating_key,
            Track.cover_of,
        )
        .join(
            Track,
            (Track.server_id == MediaFile.server_id) & (Track.rating_key == MediaFile.rating_key),
        )
        .where(
            MediaFile.server_id == server_id,
            MediaFile.error.is_(None),
            Track.cover_of.is_not(None),
        )
        .order_by(MediaFile.path)
    )
    out: list[Planned] = []
    for file_id, path, tags, reader, rating_key, original_artist in rows.all():
        new = clean(FIELD, original_artist)
        old = clean(FIELD, (tags or {}).get(FIELD))
        unknown = FIELD in unread_fields(reader)
        if new != old or unknown:
            out.append(Planned(file_id, path, rating_key, FIELD, old, new, unknown))
    return out
