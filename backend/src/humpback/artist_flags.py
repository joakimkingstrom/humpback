"""An easter egg: a few artists fly a flag of their own in place of their country's. The apps
draw it (the web: `assets/flags`, the iPhone: its own pictures) wherever they'd show where the
artist is from; the country itself stays as it is."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Artist

ArtistFlag = Literal["hif"]

# By MusicBrainz ID.
FLAGS: dict[str, ArtistFlag] = {
    "4c5011be-2d91-477e-b0ae-a1403e75b6b0": "hif",
    "0d65eba4-f52a-424a-a5ab-3470022f16c0": "hif",
    "557d74b4-11ca-4ec2-b167-e4e327eea1b0": "hif",
    "798d2454-7c77-47b9-8891-ccc140b82796": "hif",
    "6cf06dba-4026-457c-9918-e91fcbb5f411": "hif",
}


def flag_of(mbid: str | None) -> ArtistFlag | None:
    """The artist's own flag, if they have one."""
    return FLAGS.get(mbid) if mbid else None


async def flags_of(
    db: AsyncSession, library_id: int, item_keys: Iterable[int]
) -> dict[int, ArtistFlag]:
    """Those of some artists with a flag of their own, by item key: for a page of tracks."""
    keys = set(item_keys)
    if not keys:
        return {}
    rows = await db.execute(
        select(Artist.item_key, Artist.mbid).where(
            Artist.library_id == library_id, Artist.item_key.in_(keys), Artist.mbid.in_(FLAGS)
        )
    )
    return {key: flag for key, mbid in rows.all() if (flag := flag_of(mbid))}
