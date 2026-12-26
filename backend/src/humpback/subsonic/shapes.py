"""The library as Subsonic describes it: artists, albums and songs as the dictionaries its
answers are made of, for one person (their ratings and plays are in them)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Album, Artist, ItemTag, LibraryConnection, Tag, Track, UserItemState
from humpback.library.queries import by_artist, visible, without_article
from humpback.subsonic.respond import Failed

KINDS = {"ar": "artist", "al": "album", "tr": "track", "pl": "playlist"}
# By the file's ending (the ones a music folder has).
TYPES = {
    "flac": "audio/flac",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "wav": "audio/wav",
    "aif": "audio/aiff",
    "aiff": "audio/aiff",
    "wv": "audio/x-wavpack",
    "ape": "audio/x-ape",
    "dsf": "audio/x-dsf",
    "wma": "audio/x-ms-wma",
}


@dataclass(frozen=True)
class Reader:
    db: AsyncSession
    conn: LibraryConnection
    user_id: int
    # A star's rating as this person rates: five stars, or for likes and dislikes, any like
    # (humpback.ratings.scale).
    star: float = 10.0

    @property
    def library_id(self) -> int:
        return self.conn.library_id


def ident(prefix: str, key: int | None) -> str | None:
    return f"{prefix}-{key}" if key is not None else None


def parse(value: str, *kinds: str) -> tuple[str, int]:
    """An id as (what it is, its key); `kinds` are the ones the call takes."""
    prefix, _, number = value.partition("-")
    if prefix not in KINDS or not number.isdigit() or (kinds and KINDS[prefix] not in kinds):
        raise Failed(70, f"Nothing here has the id {value}")
    return KINDS[prefix], int(number)


def stamp(when: dt.datetime | None) -> str | None:
    if when is None:
        return None
    return when.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sort_key(model: Any) -> Any:
    return func.lower(func.coalesce(model.title_sort, model.title))


def _mine(state: UserItemState | None, star: float = 10.0) -> dict[str, Any]:
    """What the person has done with an item: its rating, star (rated `star` or more) and
    plays."""
    if state is None:
        return {}
    rating = state.user_rating
    return {
        "userRating": max(1, round(rating / 2)) if rating else None,
        "starred": stamp(state.last_rated_at or state.seen_at)
        if rating is not None and rating >= star
        else None,
        "playCount": max(state.view_count, state.listens),
        "played": stamp(state.last_viewed_at or state.last_listened_at),
    }


async def genres(db: AsyncSession, library_id: int, keys: set[int]) -> dict[int, list[str]]:
    if not keys:
        return {}
    rows = await db.execute(
        select(ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.library_id == library_id, ItemTag.item_key.in_(keys), Tag.kind == "genre")
        .order_by(Tag.name)
    )
    out: dict[int, list[str]] = {}
    for key, name in rows:
        out.setdefault(key, []).append(name)
    return out


def tagged(library_id: int, genre: str) -> Any:
    """The keys of what has the genre (albums and artists)."""
    return (
        select(ItemTag.item_key)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.library_id == library_id,
            Tag.kind == "genre",
            func.lower(Tag.name) == genre.lower(),
        )
    )


# --- songs --------------------------------------------------------------------------------


def song_select(r: Reader) -> tuple[Select[Any], Any]:
    """Every track the person can see, with its album, its artist and what they've done
    with it; and that last table, to filter and order by."""
    state, cond, where = visible(Track, r.user_id, r.conn)
    query = (
        select(Track, Album, Artist, state)
        .join(state, cond)
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(*where)
    )
    return query, state


def _song(
    track: Track,
    album: Album | None,
    artist: Artist | None,
    state: UserItemState | None,
    genre: list[str],
    star: float = 10.0,
) -> dict[str, Any]:
    by = track.original_title or (artist.title if artist else None)
    suffix = PurePosixPath(track.file_path or track.part_key or "").suffix.lstrip(".").lower()
    seconds = round(track.duration_ms / 1000) if track.duration_ms else None
    artist_id = ident("ar", track.artist_item_key)
    album_artist = (
        [{"id": artist_id, "name": artist.title}] if artist is not None and artist_id else []
    )
    return {
        "id": ident("tr", track.item_key),
        "parent": ident("al", track.album_item_key),
        "isDir": False,
        "isVideo": False,
        "type": "music",
        "mediaType": "song",
        "title": track.title,
        "album": album.title if album else None,
        "artist": by,
        "track": track.number,
        "discNumber": track.disc,
        "year": album.year if album else None,
        "genre": genre[0] if genre else None,
        "genres": [{"name": name} for name in genre],
        "coverArt": ident("al", track.album_item_key)
        if album is not None and album.thumb
        else None,
        "size": track.file_size,
        "contentType": TYPES.get(suffix, "audio/mpeg"),
        "suffix": suffix or None,
        "duration": seconds,
        "bitRate": round(track.file_size * 8 / track.duration_ms)
        if track.file_size and track.duration_ms
        else None,
        "path": track.file_path,
        "albumId": ident("al", track.album_item_key),
        "artistId": artist_id,
        "created": stamp(track.added_at),
        "musicBrainzId": track.mbid,
        "sortName": track.title_sort,
        "displayArtist": by,
        # (A track artist that isn't the album's is a name only: it has no page of its own.)
        "artists": album_artist if not track.original_title else [{"name": by}],
        "displayAlbumArtist": artist.title if artist else None,
        "albumArtists": album_artist,
        **_mine(state, star),
    }


async def songs(r: Reader, query: Select[Any]) -> list[dict[str, Any]]:
    rows = (await r.db.execute(query)).all()
    by_album = await genres(
        r.db, r.library_id, {t.album_item_key for t, *_ in rows if t.album_item_key}
    )
    return [
        _song(track, album, artist, state, by_album.get(track.album_item_key or 0, []), r.star)
        for track, album, artist, state in rows
    ]


async def songs_by_keys(r: Reader, keys: list[int]) -> list[dict[str, Any]]:
    """These tracks, in the order given (those the person can see)."""
    if not keys:
        return []
    query, _ = song_select(r)
    found = {s["id"]: s for s in await songs(r, query.where(Track.item_key.in_(keys)))}
    return [found[i] for k in keys if (i := f"tr-{k}") in found]


# --- albums -------------------------------------------------------------------------------


def album_select(r: Reader) -> tuple[Select[Any], Any]:
    state, cond, where = visible(Album, r.user_id, r.conn)
    query = (
        select(Album, Artist, state)
        .join(state, cond)
        .outerjoin(
            Artist,
            and_(Artist.library_id == Album.library_id, Artist.item_key == Album.artist_item_key),
        )
        .where(*where)
    )
    return query, state


async def albums(r: Reader, query: Select[Any]) -> list[dict[str, Any]]:
    rows = (await r.db.execute(query)).all()
    keys = {album.item_key for album, *_ in rows}
    by_album = await genres(r.db, r.library_id, keys)
    lengths: dict[int, tuple[int, int]] = {}
    if keys:
        counted = await r.db.execute(
            select(Track.album_item_key, func.count(), func.sum(Track.duration_ms))
            .where(Track.library_id == r.library_id, Track.album_item_key.in_(keys))
            .group_by(Track.album_item_key)
        )
        lengths = {int(key or 0): (int(n), int(ms or 0)) for key, n, ms in counted}
    out = []
    for album, artist, state in rows:
        count, ms = lengths.get(album.item_key, (album.track_count or 0, 0))
        genre = by_album.get(album.item_key, [])
        artist_id = ident("ar", album.artist_item_key)
        out.append(
            {
                "id": ident("al", album.item_key),
                "parent": artist_id,
                "isDir": True,
                "name": album.title,
                "title": album.title,
                "album": album.title,
                "artist": artist.title if artist else None,
                "artistId": artist_id,
                "coverArt": ident("al", album.item_key) if album.thumb else None,
                "songCount": count,
                "duration": round(ms / 1000),
                "created": stamp(album.added_at),
                "year": album.year,
                "genre": genre[0] if genre else None,
                "genres": [{"name": name} for name in genre],
                "musicBrainzId": album.mbid,
                "sortName": album.title_sort,
                "displayArtist": artist.title if artist else None,
                "artists": [{"id": artist_id, "name": artist.title}]
                if artist is not None and artist_id
                else [],
                "releaseTypes": [album.release_type] if album.release_type else [],
                "originalReleaseDate": {
                    "year": album.released.year,
                    "month": album.released.month,
                    "day": album.released.day,
                }
                if album.released
                else None,
                **_mine(state, r.star),
            }
        )
    return out


# --- artists ------------------------------------------------------------------------------


def artist_select(r: Reader) -> tuple[Select[Any], Any]:
    state, cond, where = visible(Artist, r.user_id, r.conn)
    return select(Artist, state).join(state, cond).where(*where), state


async def artists(r: Reader, query: Select[Any]) -> list[dict[str, Any]]:
    rows = (await r.db.execute(query)).all()
    keys = {artist.item_key for artist, _ in rows}
    counts: dict[int, int] = {}
    if keys:
        counted = await r.db.execute(
            select(Artist.item_key, func.count())
            .join(Album, and_(Album.library_id == Artist.library_id, by_artist(Artist.item_key)))
            .where(Artist.library_id == r.library_id, Artist.item_key.in_(keys))
            .group_by(Artist.item_key)
        )
        counts = {int(key): int(n) for key, n in counted}
    return [
        {
            "id": ident("ar", artist.item_key),
            "name": artist.title,
            "coverArt": ident("ar", artist.item_key) if artist.thumb else None,
            "albumCount": counts.get(artist.item_key, 0),
            "musicBrainzId": artist.mbid,
            "sortName": artist.title_sort,
            **{k: v for k, v in _mine(state, r.star).items() if k in ("userRating", "starred")},
        }
        for artist, state in rows
    ]


def index(found: list[dict[str, Any]], ignore_articles: bool = False) -> list[dict[str, Any]]:
    """Artists under the letter they're filed at ("#" for the rest), as the A-Z list; with
    `ignore_articles`, "The Beatles" under B."""
    letters: dict[str, list[dict[str, Any]]] = {}
    for artist in found:
        name = (artist.get("sortName") or artist["name"] or "#").strip()
        first = (without_article(name) if ignore_articles else name)[:1].upper()
        letters.setdefault(first if first.isalpha() else "#", []).append(artist)
    return [{"name": letter, "artist": letters[letter]} for letter in sorted(letters)]
