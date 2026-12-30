"""Smart playlists, and importing playlists."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

from humpback.api.schemas.library import CreditPart
from humpback.playlists.definition import Definition
from humpback.playlists.images import PlaylistArt

Schedule = Literal["manual", "daily", "weekly", "monthly"]


class SeedArtist(BaseModel):
    item_key: int
    title: str
    thumb: str | None


class MusicFolderPick(BaseModel):
    """A music folder of the library, to leave out of a playlist or a station."""

    id: int
    name: str


class SeedTrack(BaseModel):
    item_key: int
    title: str
    artist: str | None
    thumb: str | None
    duration_ms: int | None = None


class PlaylistSearchOut(BaseModel):
    artists: list[SeedArtist]
    tracks: list[SeedTrack]


class PlaylistSuggestionsOut(BaseModel):
    similar: list[SeedArtist] = Field(description="Similar artists, in your library.")
    sonic_artists: list[SeedArtist] = Field(description="Sonically similar (the sonic analysis).")
    sonic_tracks: list[SeedTrack]


class PlaylistSong(BaseModel):
    item_key: int
    title: str
    artist: str | None
    artist_parts: list[CreditPart] = Field(
        default_factory=list,
        description="`artist` in pieces, each artist in the library with their key.",
    )
    artist_key: int | None
    album: str | None
    thumb: str | None
    duration_ms: int | None
    rating: float | None
    album_key: int | None = None


class PlaylistSongsOut(BaseModel):
    """A saved playlist's songs, as last built, in its order."""

    songs: list[PlaylistSong]
    built: bool = Field(description="False until it's been built once.")


class PlaylistPreviewOut(BaseModel):
    matched: int = Field(description="Songs matching, before the limit.")
    count: int
    duration_ms: int
    artists: int
    top_artists: list[str]
    songs: list[PlaylistSong] = Field(description="Up to 100 of the songs, in playlist order.")


class PlaylistIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: Definition
    display: dict[str, Any] = Field(default_factory=dict)
    schedule: Schedule = "manual"
    art: PlaylistArt = Field(
        default_factory=lambda: PlaylistArt(kind="preset"),
        description="Its image: the server's default preset unless said otherwise.",
    )


class PlaylistAddIn(BaseModel):
    item_keys: list[int] = Field(min_length=1, max_length=500, description="Songs, in order.")


class PlaylistTracksIn(BaseModel):
    item_keys: list[int] = Field(
        min_length=1, max_length=2000, description="Every track it should have, in order."
    )


class PlaylistOut(BaseModel):
    id: int
    name: str
    description: str | None
    definition: dict[str, Any]
    display: dict[str, Any]
    schedule: Schedule
    playlist_key: int | None
    status: Literal["new", "queued", "running", "ok", "error"]
    error: str | None
    last_result: dict[str, Any]
    last_built_at: dt.datetime | None
    next_run_at: dt.datetime | None
    created_at: dt.datetime
    exportable: bool = Field(description="Built at least once, so it can be exported as M3U.")
    by_hand: bool = Field(
        default=False,
        description="Made by hand: just the tracks chosen, in their order, so they can be "
        "moved and taken out one by one.",
    )
    art: PlaylistArt = Field(default_factory=PlaylistArt)


class PlaylistDetail(PlaylistOut):
    seed_artists: list[SeedArtist]
    seed_tracks: list[SeedTrack]


class PlaylistImportMatch(BaseModel):
    item_key: int
    title: str
    artist: str | None
    album: str | None
    duration_ms: int | None
    how: Literal["exact", "title"] = Field(
        description="exact: title and artist; title: only a lone same-title song of that length."
    )


class PlaylistImportSong(BaseModel):
    index: int
    title: str
    artist: str
    album: str | None
    duration_ms: int | None
    match: PlaylistImportMatch | None


class PlaylistImportPreviewOut(BaseModel):
    name: str | None
    total: int
    matched: int
    songs: list[PlaylistImportSong]


class PlaylistImportIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    item_keys: list[int] = Field(min_length=1, max_length=5000)


class OtherPlaylistOut(BaseModel):
    """One of your playlists that Humpback doesn't build (made by hand, brought over, or
    imported from a file or a link)."""

    key: int
    title: str
    summary: str | None = None
    smart: bool = Field(description="A smart playlist: it keeps itself up to date.")
    tracks: int
    duration_ms: int | None = None
    picture: str | None = Field(default=None, description="Its image's path.")


class PlaylistImportOut(BaseModel):
    playlist_key: int
    songs: int


class SpotifyAppIn(BaseModel):
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{20,64}$")
    client_secret: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{20,64}$")


class SpotifyAppOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    client_id: str | None = Field(description="Not secret: shown so the app can be recognised.")


class SpotifyImportIn(BaseModel):
    """A playlist's link (Spotify or Tidal)."""

    url: str = Field(min_length=10, max_length=500)
