"""Artwork work: per-artist status, image searches, background jobs."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base


class ArtistArtwork(Base):
    """Artwork work-in-progress per artist: a to-do status and what was applied."""

    __tablename__ = "artist_artwork"
    __table_args__ = (PrimaryKeyConstraint("library_id", "item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    # none: not looked at | custom: needs a custom image | done: happy with it
    status: Mapped[str] = mapped_column(String(8), default="none")
    # What was applied last: fanart | plex | search | upload | text
    source: Mapped[str | None] = mapped_column(String(16))
    source_url: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # MusicBrainz ID found by name when the library has none.
    mbid: Mapped[str | None] = mapped_column(String(36))
    image_sha256: Mapped[str | None] = mapped_column(String(64))
    applied_at: Mapped[dt.datetime | None]
    # artist.jpg in the artist's folder (written by the worker): where, or why not.
    folder_path: Mapped[str | None] = mapped_column(Text)
    folder_error: Mapped[str | None] = mapped_column(Text)
    folder_saved_at: Mapped[dt.datetime | None]
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class ArtistPictureVersion(Base):
    """One of the pictures an artist's header has had, chosen here (humpback.artist_art):
    nothing chosen is ever lost. By what the pictures are kept under (the MusicBrainz ID, or
    the artist's stand-in), and kind: `background` or `logo`. The whole picture is kept as
    `artist-art/versions/<sha256>.img` while `sha256` is set; older ones keep only where
    they came from, to be fetched again from fanart.tv."""

    __tablename__ = "artist_picture_versions"
    __table_args__ = (Index("ix_artist_picture_versions_mbid", "mbid", "kind", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    mbid: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(10))
    # fanart | search | upload | kept (the one the header had by itself)
    source: Mapped[str] = mapped_column(String(8))
    # fanart.tv's id for it, or the address a search found it at.
    ref: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    # A header picture: which part shows ({"spot", "zoom", "across"}), or null: as it is.
    view: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    chosen_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class ArtistPictureCount(Base):
    """How many other servers chose one of fanart.tv's pictures for an artist (paired
    servers, and servers with standing on humpback.network): what makes a picture popular.
    With the middle of the parts of it they showed (a header picture)."""

    __tablename__ = "artist_picture_counts"
    __table_args__ = (PrimaryKeyConstraint("mbid", "kind", "picture_id"),)

    mbid: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(10))
    picture_id: Mapped[str] = mapped_column(String(12))
    servers: Mapped[int] = mapped_column(default=0)
    view: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class ImageSearchCache(Base):
    """Image search results, cached so repeated lookups don't hit search engines."""

    __tablename__ = "image_search_cache"

    query: Mapped[str] = mapped_column(Text, primary_key=True)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class ArtworkJob(Base):
    """A background artwork job on one server: bulk fanart.tv logos, export or import."""

    __tablename__ = "artwork_jobs"
    __table_args__ = (Index("ix_artwork_jobs_server", "library_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The owner's connection the job uses (and who started it).
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(16))  # fanart | export | import
    status: Mapped[str] = mapped_column(String(16), default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    progress: Mapped[dict[str, Any]] = mapped_column(default=dict)  # {"done": n, "total": n}
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    result_path: Mapped[str | None] = mapped_column(Text)  # export: the zip under DATA_DIR
    # What it replaced, to put back when it's cancelled (see artwork/undo.py); not shown.
    undo: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[dt.datetime | None]
    finished_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # Asked to stop from the app: "stop" (keep what's done) or "cancel" (also take it back,
    # where that's possible). The job checks between items.
    stop_requested: Mapped[str | None] = mapped_column(String(8))
