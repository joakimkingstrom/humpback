"""A picture chosen for an artist or an album in a library of Humpback's own: the cover or
the artist's picture picked on the Artwork pages. Nothing is sent anywhere: the picture is
kept with Humpback's data as the files' pictures are (`/own/<sha1>`), and which item has
which is kept here by the item's key (which stays its own), since the library's rows are
made again from the files at every read of the music folder. A chosen picture comes before
the files' own and before one brought over from Plex. The music files aren't touched: the
album's *Artwork in the files* card writes a cover into them, when that's wanted."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Album, Artist, OwnChosenPicture, Track
from humpback.tags.pictures import PictureError, keep_cover, sha1, thumbnail

Kind = Literal["artist", "album"]
# An artist's round picture the library's setting picked (humpback.round_art): not chosen,
# so it comes after the files' own and goes when one is chosen.
PICKED: Literal["picked"] = "picked"


class NotAPicture(Exception):
    pass


def _keep(data_dir: Path, data: bytes, digest: str, px: int) -> None:
    try:
        thumbnail(data_dir, data, digest)
    except PictureError as exc:
        raise NotAPicture("That image couldn't be read.") from exc
    if not keep_cover(data_dir, data, digest, px):
        raise NotAPicture("That image couldn't be read.")


async def chosen(
    db: AsyncSession, library_id: int, kind: Kind | Literal["picked"]
) -> dict[int, str]:
    """The pictures chosen for a library's artists or albums, by the item's key."""
    rows = await db.execute(
        select(OwnChosenPicture.item_key, OwnChosenPicture.thumb).where(
            OwnChosenPicture.library_id == library_id, OwnChosenPicture.kind == kind
        )
    )
    return {key: thumb for key, thumb in rows}


async def _show(db: AsyncSession, item: Artist | Album, thumb: str | None) -> None:
    """The item shown with this picture from now on, and an album's tracks with it."""
    before = item.thumb
    item.thumb = thumb
    if isinstance(item, Album):
        tracks = update(Track).where(
            Track.library_id == item.library_id, Track.album_item_key == item.item_key
        )
        if thumb is None:  # (put back: only the tracks that had the album's)
            tracks = tracks.where(Track.thumb == before)
        await db.execute(tracks.values(thumb=thumb))


async def choose(db: AsyncSession, data_dir: Path, item: Artist | Album, image: bytes) -> str:
    """Keep the image and make it the item's picture. Returns it as a `thumb`. Caller commits."""
    from humpback import own_library
    from humpback.library_client import thumb as thumb_of

    digest = sha1(image)
    await asyncio.to_thread(_keep, data_dir, image, digest, await own_library.cover_px(db))
    kind: Kind = "album" if isinstance(item, Album) else "artist"
    values = {"library_id": item.library_id, "kind": kind, "item_key": item.item_key}
    await db.execute(
        insert(OwnChosenPicture)
        .values(**values, thumb=thumb_of(digest))
        .on_conflict_do_update(
            index_elements=["library_id", "kind", "item_key"], set_={"thumb": thumb_of(digest)}
        )
    )
    await _show(db, item, thumb_of(digest))
    return thumb_of(digest)


async def pick(db: AsyncSession, data_dir: Path, artist: Artist, image: bytes) -> str:
    """Keep a picture the library's setting picked for an artist with none of its own, and
    show the artist with it. Returns it as a `thumb`. The caller commits."""
    from humpback import own_library
    from humpback.library_client import thumb as thumb_of

    digest = sha1(image)
    await asyncio.to_thread(_keep, data_dir, image, digest, await own_library.cover_px(db))
    values = {"library_id": artist.library_id, "kind": PICKED, "item_key": artist.item_key}
    await db.execute(
        insert(OwnChosenPicture)
        .values(**values, thumb=thumb_of(digest))
        .on_conflict_do_update(
            index_elements=["library_id", "kind", "item_key"], set_={"thumb": thumb_of(digest)}
        )
    )
    artist.thumb = thumb_of(digest)
    return thumb_of(digest)


async def put_back(
    db: AsyncSession, item: Artist | Album, was_chosen: str | None, shown: str | None
) -> None:
    """The item as it was before a picture was chosen for it: the one chosen before that
    (`was_chosen`), or none, and the picture it was shown with (`shown`). Caller commits."""
    kind: Kind = "album" if isinstance(item, Album) else "artist"
    if was_chosen:
        await db.execute(
            update(OwnChosenPicture)
            .where(
                OwnChosenPicture.library_id == item.library_id,
                OwnChosenPicture.kind == kind,
                OwnChosenPicture.item_key == item.item_key,
            )
            .values(thumb=was_chosen)
        )
        await _show(db, item, was_chosen)
        return
    await db.execute(
        delete(OwnChosenPicture).where(
            OwnChosenPicture.library_id == item.library_id,
            OwnChosenPicture.kind == kind,
            OwnChosenPicture.item_key == item.item_key,
        )
    )
    # (An album's tracks get their own files' covers back at the next read of the folder.)
    item.thumb = shown
    if isinstance(item, Album):
        await db.execute(
            update(Track)
            .where(Track.library_id == item.library_id, Track.album_item_key == item.item_key)
            .values(thumb=shown)
        )
