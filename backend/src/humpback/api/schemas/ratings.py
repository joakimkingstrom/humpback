"""Ratings: rating tracks, and your ratings."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

RateKind = Literal["track", "album", "artist"]


class RateQueueIn(BaseModel):
    kind: RateKind
    pool: Literal["listened", "unrated", "all"] = "listened"
    order: Literal["weighted", "plays", "popular", "known", "obscure"] = "weighted"
    exclude: list[int] = Field(default_factory=list, max_length=5000)
    limit: int = Field(default=20, ge=1, le=50)
    tag_id: int | None = Field(default=None, description="Only items with this genre (tag).")


class RateItemOut(BaseModel):
    item_key: int
    kind: RateKind
    title: str
    subtitle: str | None = Field(description="Artist, for songs and albums.")
    artist_key: int | None = Field(
        default=None, description="The artist's rating key (songs and albums; artists: itself)."
    )
    album_title: str | None
    album_item_key: int | None
    thumb: str | None = Field(description="Album cover for songs.")
    year: int | None
    duration_ms: int | None
    popularity: int | None
    popularity_score: float | None = Field(
        default=None,
        description="How popular it is among the library's, 0 to 100 (a rank, by every source that "
        "counts who listens). None: nobody's counted.",
    )
    popularity_place: float | None = Field(
        default=None,
        description="How popular it is among its artist's tracks, 0 to 100 (their biggest), "
        "however well known they are. None: nobody's counted, or it's under 90 seconds.",
    )
    listenbrainz_listeners: int | None = Field(
        default=None, description="How many listen to it on ListenBrainz."
    )
    summary: str | None = Field(description="Album review or artist biography.")
    critic_rating: float | None
    user_rating: float | None = Field(description="0-10; for songs, of any release.")
    plays: int = Field(
        description="The play count or the listens in your history, whichever is more."
    )


class RatingIn(BaseModel):
    item_key: int
    rating: int | None = Field(ge=0, le=10, description="0-10 (half stars = 1); None clears.")


class RatingOut(BaseModel):
    item_key: int
    item_type: RateKind
    user_rating: float | None


class RatedItemOut(BaseModel):
    item_key: int
    kind: Literal["track", "album", "artist"]
    title: str
    subtitle: str | None = Field(description="Songs: artist · album; albums: artist.")
    thumb: str | None
    user_rating: float
    rated_at: dt.datetime | None = Field(description="When it was last rated.")
    link_key: int | None = Field(description="The album (songs, albums) or artist to link to.")
    undo_to: float | None = Field(
        default=None, description="The rating an undo would put back (None: unrated)."
    )
    undoable: bool = Field(
        default=False,
        description="Rated here, and not changed since (ones brought over from Plex have none).",
    )


class RatedPage(BaseModel):
    items: list[RatedItemOut]
    total: int


class LeaderboardRow(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    you: bool
    points: int
    rounds: int
    correct: int
    best_streak: int
    last_score: int | None = Field(
        description="Points in the latest game (rounds without a 30-minute break)."
    )
    last_rounds: int | None = Field(description="Rounds in the latest game.")
    last_played_at: dt.datetime | None
