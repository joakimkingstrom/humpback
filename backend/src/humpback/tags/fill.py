"""What the library knows about files that their tags don't say: the tag editor's "Fill in
from the library".

The library is what the files' tags say, with what's been taken in on top (genres, dates,
labels and release types from lookups, whose song a cover is, MusicBrainz IDs, merges and
accepted titles), and each person's ratings. For each file this works out, field by field,
the value the library has where the file's tag differs from it in a way that matters: "2/12"
already is track 2, "1997-05-21" already is 1997, and genres in another order (or case) are
the same genres. Ratings are the owner's, as 0-100.

Nothing here writes: the editor shows these as changes to review, filling empty tags only
unless the person chooses to overwrite a field.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from humpback.db.models import Album, Artist, ItemTag, MediaFile, Tag, Track, UserItemState
from humpback.tags.write import clean

# The fields filled in, in the order the editor lists them.
FIELDS = (
    "title",
    "artist",
    "album",
    "albumartist",
    "date",
    "genre",
    "tracknumber",
    "discnumber",
    "label",
    "musicbrainz_albumtype",
    "originalartist",
    "musicbrainz_originalartistid",
    "musicbrainz_albumid",
    "musicbrainz_artistid",
    "musicbrainz_albumartistid",
    "musicbrainz_trackid",
    "rating",
)
# What says which track, album and artist a file is: only written over when the person says
# so for that field.
IDENTITY = frozenset(
    {"title", "artist", "album", "albumartist", "tracknumber", "discnumber"}
    | {f for f in FIELDS if f.startswith("musicbrainz_") and f != "musicbrainz_albumtype"}
)


def _number(value: Any) -> tuple[int | None, str | None]:
    """ "2/12" -> (2, "12")."""
    if not value:
        return None, None
    head, _, total = str(value).partition("/")
    try:
        return int(head), (total or None)
    except ValueError:
        return None, None


def _offer(field: str, have: Any, known: Any) -> Any:
    """The value to offer for one field (None: nothing, or what the file says already)."""
    old = clean(field, have)
    if known is None or known == [] or known == "":
        return None
    if field in ("tracknumber", "discnumber"):
        mine, total = _number(old)
        if mine == known or (field == "discnumber" and old is None and known == 1):
            return None  # (a one-disc album needs no disc number)
        return f"{known}/{total}" if total else str(known)
    if field == "date":
        return None if old and str(old).startswith(str(known)) else str(known)
    if field == "genre":
        new = clean(field, known)
        if new is None or sorted(g.casefold() for g in old or []) == sorted(
            g.casefold() for g in new
        ):
            return None
        return new
    if field == "musicbrainz_albumtype":
        new = clean(field, str(known).lower())
        return None if old and str(old).casefold() == str(new).casefold() else new
    if field == "rating":
        new = str(min(100, max(10, round(float(known) * 10))))
        return None if old == new else new
    new = clean(field, known)
    return None if new == old else new


def _current(media: MediaFile) -> dict[str, Any]:
    """A file's tags by field, from every tag read (else the scan's)."""
    if media.all_tags:
        return {f: v for f, v in (media.all_tags.get("known") or {}).items()}
    return dict(media.tags or {})


async def offers(
    db: AsyncSession, library_id: int, files: Sequence[MediaFile], owner_id: int | None
) -> dict[int, dict[str, Any]]:
    """For each file (by id), what the library would put in its tags, field by field."""
    keys = {f.item_key for f in files if f.item_key is not None}
    if not keys:
        return {}
    track_artist = aliased(Artist)
    album_artist = aliased(Artist)
    rows = (
        await db.execute(
            select(
                Track.item_key,
                Track.title,
                Track.original_title,
                Track.number,
                Track.disc,
                Track.mbid,
                Track.cover_of,
                Track.cover_of_mbid,
                track_artist.title.label("artist"),
                track_artist.mbid.label("artist_mbid"),
                Album.item_key.label("album_key"),
                Album.title.label("album"),
                Album.year,
                Album.released,
                Album.studio,
                Album.release_type,
                Album.mbid.label("album_mbid"),
                album_artist.title.label("albumartist"),
                album_artist.mbid.label("albumartist_mbid"),
                UserItemState.user_rating,
            )
            .outerjoin(
                track_artist,
                (track_artist.library_id == Track.library_id)
                & (track_artist.item_key == Track.artist_item_key),
            )
            .outerjoin(
                Album,
                (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key),
            )
            .outerjoin(
                album_artist,
                (album_artist.library_id == Album.library_id)
                & (album_artist.item_key == Album.artist_item_key),
            )
            .outerjoin(
                UserItemState,
                (UserItemState.user_id == (owner_id if owner_id is not None else -1))
                & (UserItemState.library_id == Track.library_id)
                & (UserItemState.item_key == Track.item_key),
            )
            .where(Track.library_id == library_id, Track.item_key.in_(keys))
        )
    ).all()
    tracks = {row.item_key: row for row in rows}
    genres: dict[int, list[str]] = {}
    album_keys = {row.album_key for row in rows if row.album_key is not None}
    if album_keys:
        for album_key, name in await db.execute(
            select(ItemTag.item_key, Tag.name)
            .join(Tag, Tag.id == ItemTag.tag_id)
            .where(
                ItemTag.library_id == library_id,
                ItemTag.item_key.in_(album_keys),
                Tag.kind == "genre",
            )
            .order_by(Tag.name)
        ):
            genres.setdefault(album_key, []).append(name)

    out: dict[int, dict[str, Any]] = {}
    for media in files:
        row = tracks.get(media.item_key) if media.item_key is not None else None
        if row is None or media.error:
            continue
        # (A track by someone other than the album's artist: its artist's name is its own,
        # and the album artist's ID isn't its artist's.)
        own_artist = row.original_title is None
        known: dict[str, Any] = {
            "title": row.title,
            "artist": row.original_title or row.artist,
            "album": row.album,
            "albumartist": row.albumartist,
            "date": row.released.isoformat() if row.released else row.year,
            "genre": genres.get(row.album_key) or None,
            "tracknumber": row.number,
            "discnumber": row.disc,
            "label": row.studio,
            # ("Album" is also what an album is when nothing has said: not a fact to write.)
            "musicbrainz_albumtype": row.release_type if row.release_type != "Album" else None,
            "originalartist": row.cover_of,
            "musicbrainz_originalartistid": row.cover_of_mbid if row.cover_of else None,
            "musicbrainz_albumid": row.album_mbid,
            "musicbrainz_artistid": row.artist_mbid if own_artist else None,
            "musicbrainz_albumartistid": row.albumartist_mbid,
            "musicbrainz_trackid": row.mbid,
            "rating": row.user_rating or None,
        }
        have = _current(media)
        values = {}
        for field in FIELDS:
            new = _offer(field, have.get(field), known[field])
            if new is not None:
                values[field] = new
        if values:
            out[media.id] = values
    return out
