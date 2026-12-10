"""The library routes' router (one, for every module here: see the package), and what the
lists share."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter

from humpback.api.schemas import ArtistSummary

router = APIRouter(prefix="/api/servers/{server_id}", tags=["library"])
photos_router = APIRouter(prefix="/api/band-member-photos", tags=["library"])

ArtistSort = Literal["title", "popularity", "plays", "rating", "added", "country"]
AlbumSort = Literal["artist", "title", "newest", "oldest", "added", "rating", "plays", "popularity"]
# (composite: a Plex mix's or collection's picture, its covers together)
IMAGE_PATH = re.compile(
    r"^/(?:library/(?:metadata|collections)/\d+/(?:thumb|art|composite)|playlists/\d+/composite)"
    r"(?:/\d+)?$"
    # (a picture of a library of Humpback's own: humpback.own_client)
    # (p<n>/: one a paired server has, for what it shares: humpback.federation.shared)
    r"|^/own/(?:p\d+/)?[0-9a-f]{40}$"
)
IMAGE_SIZES = (64, 128, 256, 400, 600, 1000)


def artist_summary(row: Any) -> ArtistSummary:
    artist, user_rating, plays, album_count = row
    return ArtistSummary(
        rating_key=artist.rating_key,
        title=artist.title,
        thumb=artist.thumb,
        popularity=artist.popularity,
        user_rating=user_rating,
        plays=plays,
        album_count=album_count,
    )
