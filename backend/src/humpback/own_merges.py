"""Two artists, or two albums, that are one: merged by hand in a library of Humpback's own.

The scan joins what it safely can by itself (own_library._joined). What's left is an admin's
to say: an album whose halves are in two folders, two spellings of an artist. A merge is
kept by what the files say (their identities), and applied at every read of the music
folder: the files of the one merged away are part of the one kept, which keeps its name,
its ids, its picture and its key. The files aren't touched, and taking a merge back makes
them two again. Tracks keep their own keys either way, so ratings and plays stay."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Album, Artist, OwnItem, OwnMerge

Kind = Literal["artist", "album"]


class CantMerge(Exception):
    pass


def resolved(pairs: dict[str, str]) -> dict[str, str]:
    """Each merged identity with where it ends up (a merged into b, b later into c)."""
    out: dict[str, str] = {}
    for identity in pairs:
        at, seen = identity, {identity}
        while at in pairs and pairs[at] not in seen:
            at = pairs[at]
            seen.add(at)
        if at != identity:
            out[identity] = at
    return out


async def of(db: AsyncSession, library_id: int) -> dict[str, dict[str, str]]:
    """A library's merges, for the read: by kind, the identity each merged one is now."""
    pairs: dict[str, dict[str, str]] = {"artist": {}, "album": {}}
    for kind, identity, into in await db.execute(
        select(OwnMerge.kind, OwnMerge.identity, OwnMerge.into).where(
            OwnMerge.library_id == library_id
        )
    ):
        pairs.setdefault(kind, {})[identity] = into
    return {kind: resolved(found) for kind, found in pairs.items()}


async def _identity(db: AsyncSession, library_id: int, kind: Kind, key: int) -> str:
    identity = await db.scalar(
        select(OwnItem.identity).where(
            OwnItem.library_id == library_id, OwnItem.kind == kind, OwnItem.id == key
        )
    )
    if identity is None:
        raise CantMerge("That isn't in the library.")
    return identity


async def merge(db: AsyncSession, library_id: int, kind: Kind, away: int, keep: int) -> OwnMerge:
    """`away` is part of `keep` from the next read on (the caller has the library read)."""
    if away == keep:
        raise CantMerge("Choose two different ones.")
    model = Artist if kind == "artist" else Album
    titles = dict(
        (
            await db.execute(
                select(model.rating_key, model.title).where(
                    model.library_id == library_id, model.rating_key.in_([away, keep])
                )
            )
        ).all()
    )
    if len(titles) < 2:
        raise CantMerge("That isn't in the library.")
    identity = await _identity(db, library_id, kind, away)
    into = await _identity(db, library_id, kind, keep)
    # (The other way round before: that one is taken back, so the two don't go in a ring.)
    await db.execute(
        delete(OwnMerge).where(
            OwnMerge.library_id == library_id,
            OwnMerge.kind == kind,
            OwnMerge.identity.in_([identity, into]),
            OwnMerge.into.in_([identity, into]),
        )
    )
    row = OwnMerge(
        library_id=library_id,
        kind=kind,
        identity=identity,
        into=into,
        title=titles[away],
        into_title=titles[keep],
    )
    db.add(row)
    await db.flush()
    return row


async def take_back(db: AsyncSession, library_id: int, merge_id: int) -> bool:
    found = await db.execute(
        delete(OwnMerge)
        .where(OwnMerge.library_id == library_id, OwnMerge.id == merge_id)
        .returning(OwnMerge.id)
    )
    return found.first() is not None
