"""Collections: albums, artists or tracks of a library picked by hand, in an order.

Plex had its own; a library of Humpback's own has these, made in the app. A collection is
of one kind (what it was made with), has a title and a few words about it, and is seen by
everyone using the library. Its maker and the library's owner can change it: rename it,
add to it, take out, put in another order, or remove it.

It plays as a playlist does: its items in order, an album's tracks by disc and number, an
artist's album by album (humpback.own_queues, from the items' keys).
"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from humpback.db.models import Album, Artist, Collection, LibraryConnection, Track
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError

Kind = Literal["album", "artist", "track"]
KINDS: tuple[Kind, ...] = ("album", "artist", "track")
MOST = 5000  # items in one collection
MODELS: dict[str, type[Album] | type[Artist] | type[Track]] = {
    "album": Album,
    "artist": Artist,
    "track": Track,
}


def may_change(found: Collection, conn: LibraryConnection, user_id: int) -> bool:
    return conn.is_owner or found.created_by == user_id


async def one(db: AsyncSession, library_id: int, collection_id: int) -> Collection:
    found = await db.scalar(
        select(Collection).where(
            Collection.id == collection_id, Collection.library_id == library_id
        )
    )
    if found is None:
        raise LibraryError("No such collection", 404)
    return found


async def _changeable(
    db: AsyncSession, conn: LibraryConnection, user_id: int, collection_id: int
) -> Collection:
    found = await one(db, conn.library_id, collection_id)
    if not may_change(found, conn, user_id):
        raise LibraryError("Only whoever made it, or the library's owner, can change it", 403)
    return found


async def _real(db: AsyncSession, conn: LibraryConnection, kind: str, keys: list[int]) -> list[int]:
    """Those of `keys` that are items of that kind this person can see, in the order
    given, each once."""
    model = MODELS[kind]
    known = set(
        await db.scalars(
            select(model.item_key).where(
                model.library_id == conn.library_id,
                model.section_key.in_(conn.music_section_keys),
                model.item_key.in_(keys),
            )
        )
    )
    return [k for k in dict.fromkeys(keys) if k in known]


async def create(
    db: AsyncSession,
    conn: LibraryConnection,
    user_id: int,
    title: str,
    kind: str,
    keys: list[int],
    summary: str | None = None,
) -> Collection:
    if kind not in KINDS:
        raise LibraryError("A collection is of albums, artists, or tracks", 400)
    title = title.strip()[:200]
    if not title:
        raise LibraryError("A collection needs a name", 400)
    found = Collection(
        library_id=conn.library_id,
        title=title,
        summary=(summary or "").strip() or None,
        kind=kind,
        item_keys=(await _real(db, conn, kind, keys))[:MOST],
        created_by=user_id,
    )
    db.add(found)
    await db.flush()
    return found


async def change(
    db: AsyncSession,
    conn: LibraryConnection,
    user_id: int,
    collection_id: int,
    *,
    title: str | None = None,
    summary: str | None = None,
    keys: list[int] | None = None,
) -> Collection:
    """A new name, words, or what's in it and in what order (the whole list: what's left
    out is taken out)."""
    found = await _changeable(db, conn, user_id, collection_id)
    if title is not None:
        if not title.strip():
            raise LibraryError("A collection needs a name", 400)
        found.title = title.strip()[:200]
    if summary is not None:
        found.summary = summary.strip() or None
    if keys is not None:
        # (Items this person can't see stay where they are, at the end.)
        mine = await _real(db, conn, found.kind, keys)
        seen = set(await _real(db, conn, found.kind, [int(k) for k in found.item_keys]))
        unseen = [int(k) for k in found.item_keys if int(k) not in seen]
        found.item_keys = (mine + [k for k in unseen if k not in mine])[:MOST]
    found.updated_at = utcnow()
    await db.flush()
    return found


async def add(
    db: AsyncSession, conn: LibraryConnection, user_id: int, collection_id: int, keys: list[int]
) -> tuple[Collection, int]:
    """Put items at the end (those in it already stay where they are). Returns how many
    were added."""
    found = await _changeable(db, conn, user_id, collection_id)
    had = [int(k) for k in found.item_keys]
    new = [k for k in await _real(db, conn, found.kind, keys) if k not in set(had)]
    found.item_keys = (had + new)[:MOST]
    found.updated_at = utcnow()
    await db.flush()
    return found, len(found.item_keys) - len(had)


async def delete(
    db: AsyncSession, conn: LibraryConnection, user_id: int, collection_id: int
) -> None:
    found = await _changeable(db, conn, user_id, collection_id)
    await db.delete(found)
    await db.flush()


async def play_keys(db: AsyncSession, conn: LibraryConnection, collection_id: int) -> list[int]:
    """What plays of a collection: its items this person can see, in its order (the
    queue makes an album or an artist its tracks)."""
    found = await one(db, conn.library_id, collection_id)
    return await _real(db, conn, found.kind, [int(k) for k in found.item_keys])


async def listed(db: AsyncSession, conn: LibraryConnection) -> list[Collection]:
    return list(
        await db.scalars(
            select(Collection)
            .where(Collection.library_id == conn.library_id)
            .order_by(Collection.title, Collection.id)
        )
    )


async def items(
    db: AsyncSession, conn: LibraryConnection, found: Collection
) -> list[dict[str, Any]]:
    """What's in it that this person can see, in its order: each with a title, a picture,
    and (albums and tracks) its artist."""
    keys = [int(k) for k in found.item_keys]
    if not keys:
        return []
    model = MODELS[found.kind]
    artist = aliased(Artist)
    by: dict[int, dict[str, Any]] = {}
    where = (
        model.library_id == conn.library_id,
        model.section_key.in_(conn.music_section_keys),
        model.item_key.in_(keys),
    )
    if found.kind == "artist":
        for one_ in await db.scalars(select(Artist).where(*where)):
            by[one_.item_key] = {
                "item_key": one_.item_key,
                "title": one_.title,
                "thumb": one_.thumb,
            }
    elif found.kind == "album":
        for record, name in await db.execute(
            select(Album, artist.title)
            .outerjoin(
                artist,
                and_(
                    artist.library_id == Album.library_id, artist.item_key == Album.artist_item_key
                ),
            )
            .where(*where)
        ):
            by[record.item_key] = {
                "item_key": record.item_key, "title": record.title, "thumb": record.thumb,
                "subtitle": name, "artist_item_key": record.artist_item_key, "year": record.year,
            }  # fmt: skip
    else:
        album = aliased(Album)
        for track, name, cover in await db.execute(
            select(Track, artist.title, album.thumb)
            .outerjoin(
                artist,
                and_(
                    artist.library_id == Track.library_id, artist.item_key == Track.artist_item_key
                ),
            )
            .outerjoin(
                album,
                and_(album.library_id == Track.library_id, album.item_key == Track.album_item_key),
            )
            .where(*where)
        ):
            by[track.item_key] = {
                "item_key": track.item_key, "title": track.title, "thumb": track.thumb or cover,
                "subtitle": name, "artist_item_key": track.artist_item_key,
                "album_item_key": track.album_item_key,
            }  # fmt: skip
    return [by[k] for k in keys if k in by]
