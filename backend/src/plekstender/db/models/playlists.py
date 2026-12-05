"""Smart playlists and their image looks."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from plekstender.db.models.base import Base


class PlaylistArtPreset(Base):
    """A look for playlist images on a server, made by its owner (Settings → Library → Playlist
    images): the style (see plekstender.playlists.artwork.ArtStyle). One is the default for
    playlists made in one click; one is used for gig playlists."""

    __tablename__ = "playlist_art_presets"
    __table_args__ = (Index("ix_playlist_art_presets_server", "server_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("plex_servers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    style: Mapped[dict[str, Any]] = mapped_column(default=dict)
    position: Mapped[int] = mapped_column(default=0)
    is_default: Mapped[bool] = mapped_column(default=False)
    for_gigs: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class Playlist(Base):
    """A smart playlist: a definition (see plekstender.playlists.definition) that the worker
    turns into a regular Plex playlist under the user's own account, and can rebuild."""

    __tablename__ = "playlists"
    __table_args__ = (
        Index("ix_playlists_user_server", "user_server_id"),
        Index("ix_playlists_next_run", "next_run_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_server_id: Mapped[int] = mapped_column(ForeignKey("user_servers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    definition: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # How the builder page shows the definition (chosen genres, names), not used to build.
    display: Mapped[dict[str, Any]] = mapped_column(default=dict)
    schedule: Mapped[str] = mapped_column(
        String(16), default="manual"
    )  # manual|daily|weekly|monthly
    plex_playlist_key: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|queued|running|ok|error
    error: Mapped[str | None] = mapped_column(Text)
    last_result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # The songs (rating keys, in order) of the last build: what's in Plex, for M3U exports.
    song_keys: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default="[]")
    last_built_at: Mapped[dt.datetime | None]
    next_run_at: Mapped[dt.datetime | None]
    # Its image in Plex (see plekstender.playlists.images): {kind: preset|upload|photo|none,
    # preset_id, seed, colors, ...}; empty: the server's default preset.
    art: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
