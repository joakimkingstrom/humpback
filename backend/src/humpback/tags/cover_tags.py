"""Writing whose song a cover is into the music files: the "original artist" tag (ID3's
TOPE frame; ORIGINALARTIST in FLAC, Ogg and MP4) and, beside it, the artist's MusicBrainz ID
when it's known ("MusicBrainz Original Artist Id": a TXXX frame in ID3, a freeform atom in
MP4, MUSICBRAINZ_ORIGINALARTISTID elsewhere), as the library shows it: the cover songs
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
ID_FIELD = "musicbrainz_originalartistid"


async def plan(db: AsyncSession, library_id: int) -> list[Planned]:
    """Every file whose original artist tag should change."""
    rows = await db.execute(
        select(
            MediaFile.id,
            MediaFile.path,
            MediaFile.tags,
            MediaFile.reader,
            Track.rating_key,
            Track.cover_of,
            Track.cover_of_mbid,
        )
        .join(
            Track,
            (Track.library_id == MediaFile.library_id) & (Track.rating_key == MediaFile.rating_key),
        )
        .where(
            MediaFile.library_id == library_id,
            MediaFile.error.is_(None),
            Track.cover_of.is_not(None),
        )
        .order_by(MediaFile.path)
    )
    out: list[Planned] = []
    for file_id, path, tags, reader, rating_key, original_artist, mbid in rows.all():
        new = clean(FIELD, original_artist)
        old = clean(FIELD, (tags or {}).get(FIELD))
        unknown = FIELD in unread_fields(reader)
        renamed = new != old or unknown
        if renamed:
            out.append(Planned(file_id, path, rating_key, FIELD, old, new, unknown))
        # The ID goes with the name: written when it's known, and an ID for another name
        # taken out. With the name as it was and no ID known, the file's own stays.
        new_id = clean(ID_FIELD, mbid)
        old_id = clean(ID_FIELD, (tags or {}).get(ID_FIELD))
        unknown = ID_FIELD in unread_fields(reader)
        if (new_id and (new_id != old_id or unknown)) or (not new_id and old_id and renamed):
            out.append(Planned(file_id, path, rating_key, ID_FIELD, old_id, new_id, unknown))
    return out
