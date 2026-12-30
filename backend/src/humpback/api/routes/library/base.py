"""The library routes' router (one, for every module here: see the package), and what the
lists share."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Literal

from fastapi import APIRouter
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.schemas import ArtistSummary
from humpback.db.models import Album, ItemTag, Tag

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["library"])
photos_router = APIRouter(prefix="/api/band-member-photos", tags=["library"])

ArtistSort = Literal["title", "popularity", "plays", "rating", "added", "country"]
AlbumSort = Literal["artist", "title", "newest", "oldest", "added", "rating", "plays", "popularity"]
# (composite: a Plex mix's picture, its covers together)
IMAGE_PATH = re.compile(
    r"^/(?:library/metadata/\d+/(?:thumb|art|composite)|playlists/\d+/composite)"
    r"(?:/\d+)?$"
    # (a picture of a library of Humpback's own: humpback.library_client)
    # (p<n>/: one a paired server has, for what it shares: humpback.federation.shared)
    # (covered/: a cover with its words hidden: humpback.cover_words)
    r"|^/own/(?:p\d+/|covered/)?[0-9a-f]{40}$"
)
IMAGE_SIZES = (64, 128, 256, 400, 600, 1000)


async def main_genres(db: AsyncSession, artists: list[Any]) -> dict[tuple[int, int], str]:
    """Each artist's main genre, by (library, item key): of their own genres, the one most of
    their albums have too (then A to Z); with none of their own, the one most of their albums
    have. None for an artist with no genre anywhere."""
    if not artists:
        return {}
    wanted = {(a.library_id, a.item_key) for a in artists}
    libraries = {library for library, _ in wanted}
    keys = {key for _, key in wanted}
    genre = and_(Tag.kind == "genre", ItemTag.library_id.in_(libraries))
    own: dict[tuple[int, int], set[str]] = {}
    for library, key, name in await db.execute(
        select(ItemTag.library_id, ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(genre, ItemTag.item_key.in_(keys))
    ):
        own.setdefault((library, key), set()).add(name)
    albums: dict[tuple[int, int], Counter[str]] = {}
    for library, artist_key, name in await db.execute(
        select(Album.library_id, Album.artist_item_key, Tag.name)
        .join(
            ItemTag,
            and_(ItemTag.library_id == Album.library_id, ItemTag.item_key == Album.item_key),
        )
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(genre, Album.library_id.in_(libraries), Album.artist_item_key.in_(keys))
    ):
        if artist_key is not None:
            albums.setdefault((library, artist_key), Counter())[name] += 1
    found: dict[tuple[int, int], str] = {}
    for artist in wanted:
        counts = albums.get(artist, Counter())
        choices = own.get(artist) or set(counts)
        if choices:
            found[artist] = min(choices, key=lambda name: (-counts[name], name.lower()))
    return found


def artist_summary(row: Any) -> ArtistSummary:
    artist, user_rating, plays, album_count = row
    return ArtistSummary(
        item_key=artist.item_key,
        title=artist.title,
        thumb=artist.thumb,
        popularity=artist.popularity,
        popularity_score=artist.score,
        user_rating=user_rating,
        plays=plays,
        album_count=album_count,
    )
