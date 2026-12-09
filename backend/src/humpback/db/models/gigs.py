"""Gigs the user went to, their playlists and where the venues are."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    Date,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from plekstender.db.models.base import Base, utcnow


class Gig(Base):
    """A gig the user went to: added by hand, from a starred Live gig, or imported."""

    __tablename__ = "gigs"
    __table_args__ = (
        Index("ix_gigs_user_date", "user_id", "date"),
        Index(
            "uq_gigs_source_ref",
            "user_id",
            "source",
            "source_ref",
            unique=True,
            postgresql_where=text("source_ref IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    # A festival's or tour's name, if it had one.
    name: Mapped[str | None] = mapped_column(Text)
    venue: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(2))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    # How exact the place is: venue | city (None: not looked up yet, or not found).
    place_precision: Mapped[str | None] = mapped_column(String(8))
    notes: Mapped[str | None] = mapped_column(Text)
    # On the bill, the first ones the headliners: [{"name", "server_id", "rating_key"}].
    artists: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # What was played, per artist (from setlist.fm): [{"artist", "url", "songs": [{"name",
    # "cover", "tape"}]}]. Songs in the library played here are "seen live".
    setlists: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Where it came from: manual | live | setlistfm | csv | ical; and its ID there.
    source: Mapped[str] = mapped_column(String(16), default="manual")
    source_ref: Mapped[str | None] = mapped_column(String(128))
    url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now(), onupdate=utcnow)


class GigPlaylist(Base):
    """A playlist made for a gig: before a starred one ("before", `ref` the Live gig's
    source:id), or after one the user went to ("after", `ref` the gig's id). Kept when the
    playlist is deleted, so it isn't made again."""

    __tablename__ = "gig_playlists"
    __table_args__ = (PrimaryKeyConstraint("user_id", "kind", "ref"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # before | after
    ref: Mapped[str] = mapped_column(String(128))
    playlist_id: Mapped[int | None] = mapped_column(ForeignKey("playlists.id", ondelete="SET NULL"))
    gig_date: Mapped[dt.date] = mapped_column(Date)
    songs: Mapped[int] = mapped_column(default=0)  # matched in the library, last time
    made_at: Mapped[dt.datetime]
    refreshed_at: Mapped[dt.datetime]


class GigPlace(Base):
    """Where a venue is (looked up once, shared by everyone's gigs)."""

    __tablename__ = "gig_places"

    # "venue|city|country", folded.
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    precision: Mapped[str | None] = mapped_column(String(8))  # venue | city | None (not found)
    looked_up_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
