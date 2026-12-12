"""Playlists of a library of Humpback's own: what Plex keeps for its libraries.

Humpback's playlists are definitions it builds into a plain playlist on the server, where
the players find it. For a Plex library that's a playlist in Plex. Here it's a row: a name, a
description and the tracks in order, each person's own. Its key is from the same run of
numbers as the library's items (`own_items`), so nothing mistakes a playlist for a track.
Its image is a file under DATA_DIR (`own-playlists/<key>.jpg`), at the path Plex would
have it at (`/playlists/<key>/composite/<when it changed>`).

The own library's client (humpback.library_client) answers the playlist calls from these, in
the shapes Plex answers in.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import OwnItem, OwnPlaylist, Track
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError


def poster_path(data_dir: Path, key: int) -> Path:
    return data_dir / "own-playlists" / f"{key}.jpg"


async def _mine(db: AsyncSession, library_id: int, user_id: int, key: int) -> OwnPlaylist:
    found: OwnPlaylist | None = await db.scalar(
        select(OwnPlaylist)
        .where(
            OwnPlaylist.id == key,
            OwnPlaylist.library_id == library_id,
            OwnPlaylist.user_id == user_id,
        )
        .with_for_update()
    )
    if found is None:
        raise LibraryError("No such playlist", 404)
    return found


async def _real(db: AsyncSession, library_id: int, keys: list[int]) -> list[int]:
    """Those of `keys` that are tracks of the library, in the order given."""
    known = set(
        await db.scalars(
            select(Track.rating_key).where(
                Track.library_id == library_id, Track.rating_key.in_(keys)
            )
        )
    )
    return [k for k in keys if k in known]


async def create(
    db: AsyncSession, library_id: int, user_id: int, title: str, keys: list[int]
) -> int:
    item = OwnItem(library_id=library_id, kind="playlist", identity=uuid.uuid4().hex)
    db.add(item)
    await db.flush()
    db.add(
        OwnPlaylist(
            id=item.id,
            library_id=library_id,
            user_id=user_id,
            title=title[:200],
            track_keys=await _real(db, library_id, keys),
        )
    )
    await db.flush()
    return int(item.id)


async def add(db: AsyncSession, library_id: int, user_id: int, key: int, keys: list[int]) -> None:
    playlist = await _mine(db, library_id, user_id, key)
    playlist.track_keys = [*playlist.track_keys, *await _real(db, library_id, keys)]
    playlist.updated_at = utcnow()


async def clear(db: AsyncSession, library_id: int, user_id: int, key: int) -> None:
    playlist = await _mine(db, library_id, user_id, key)
    playlist.track_keys = []
    playlist.updated_at = utcnow()


async def rename(
    db: AsyncSession, library_id: int, user_id: int, key: int, title: str, summary: str | None
) -> None:
    playlist = await _mine(db, library_id, user_id, key)
    playlist.title, playlist.summary = title[:200], summary or None
    playlist.updated_at = utcnow()


async def delete(db: AsyncSession, library_id: int, user_id: int, key: int, data_dir: Path) -> None:
    playlist = await _mine(db, library_id, user_id, key)
    await db.delete(playlist)
    poster_path(data_dir, key).unlink(missing_ok=True)


async def track_keys(db: AsyncSession, library_id: int, user_id: int, key: int) -> list[int]:
    """Its tracks, in order (those still in the library)."""
    playlist = await _mine(db, library_id, user_id, key)
    return await _real(db, library_id, [int(k) for k in playlist.track_keys])


async def pictured(db: AsyncSession, library_id: int, user_id: int, key: int) -> None:
    playlist = await _mine(db, library_id, user_id, key)
    playlist.pictured_at = utcnow()


async def listed(db: AsyncSession, library_id: int, user_id: int) -> list[dict[str, Any]]:
    """The person's playlists, as Plex lists them."""
    rows = await db.scalars(
        select(OwnPlaylist)
        .where(OwnPlaylist.library_id == library_id, OwnPlaylist.user_id == user_id)
        .order_by(func.lower(OwnPlaylist.title))
    )
    out = []
    for playlist in rows:
        keys = [int(k) for k in playlist.track_keys]
        length = await db.scalar(
            select(func.sum(Track.duration_ms)).where(
                Track.library_id == library_id, Track.rating_key.in_(keys)
            )
        )
        stamp = int(playlist.pictured_at.timestamp()) if playlist.pictured_at else None
        out.append(
            {
                "ratingKey": playlist.id,
                "title": playlist.title,
                "summary": playlist.summary or "",
                "smart": False,
                "playlistType": "audio",
                "leafCount": len(keys),
                "duration": int(length or 0),
                "composite": f"/playlists/{playlist.id}/composite/{stamp}" if stamp else None,
            }
        )
    return out
