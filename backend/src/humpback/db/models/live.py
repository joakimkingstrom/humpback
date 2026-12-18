"""Live: upcoming shows near each user, their sources, and what they've seen or hidden."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    Date,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base, utcnow


class LiveSettings(Base):
    """A user's Live tab: where they are, how far they'd go, and how many artists to follow."""

    __tablename__ = "live_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    place_name: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    radius_km: Mapped[int] = mapped_column(default=100, server_default="100")
    # Follow the top N% of the artists the user has listened to (at most MAX_ARTISTS).
    top_percent: Mapped[int] = mapped_column(SmallInteger, default=10, server_default="10")
    # Rank artists by the listens of the past N months (None: all time).
    period_months: Mapped[int | None] = mapped_column(SmallInteger)
    # The address of the user's calendar of starred shows (iCal) ends in a secret token; only
    # its SHA-256 is kept (like sessions), so the address can only be shown when it's made.
    calendar_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    calendar_created_at: Mapped[dt.datetime | None]
    # Last refresh: queued | running | done | failed; when; how many artists and requests.
    refresh_status: Mapped[str | None] = mapped_column(String(8))
    refresh_error: Mapped[str | None] = mapped_column(Text)
    refreshed_at: Mapped[dt.datetime | None]
    refresh_requested_at: Mapped[dt.datetime | None]
    # Data Thistle is looked up when the Live tab is opened (its listings may be kept a day).
    datathistle_at: Mapped[dt.datetime | None]
    datathistle_error: Mapped[str | None] = mapped_column(Text)
    artist_count: Mapped[int | None]
    request_count: Mapped[int | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now(), onupdate=utcnow)


class LiveShow(Base):
    """An upcoming show by an artist the user follows, near them, from one source."""

    __tablename__ = "live_shows"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "source_id"),
        Index("ix_live_shows_user_date", "user_id", "start_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(48))  # jambase, … or plugin:<id>
    source_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(Text)
    festival: Mapped[bool] = mapped_column(default=False)
    # The venue's local date and time ("20:00"), as the source gives them.
    start_date: Mapped[dt.date] = mapped_column(Date)
    start_time: Mapped[str | None] = mapped_column(String(5))
    end_date: Mapped[dt.date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    venue: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(2))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    distance_km: Mapped[float | None] = mapped_column(Float)
    ticket_url: Mapped[str | None] = mapped_column(Text)
    seller: Mapped[str | None] = mapped_column(Text)
    page_url: Mapped[str | None] = mapped_column(Text)
    # Ticket prices, when the source has them (0 is free).
    price_min: Mapped[float | None] = mapped_column(Float)
    price_max: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    # Everyone on the bill: [{"name", "headliner"}]; the user's artists among them:
    # [{"name", "headliner", "library_id", "item_key"}].
    performers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    artists: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    fetched_at: Mapped[dt.datetime]
    # Starred by the user: kept (and in their calendar) even when no longer found.
    starred_at: Mapped[dt.datetime | None]
    # The user has a ticket (only for starred shows).
    ticket_at: Mapped[dt.datetime | None]
    # Whether the user shares this gig with other servers: their choice for this one gig,
    # or None to go by their choice for its source (humpback.live.sharing).
    shared: Mapped[bool | None]


class LiveSharing(Base):
    """A person's choices about gigs and other servers: which sources' gigs they share,
    and whether they're shown gigs other servers shared (humpback.live.sharing)."""

    __tablename__ = "live_sharing"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # The sources whose gigs are shared unless a gig says otherwise: ["own", "calendar"].
    sources: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    from_network: Mapped[bool] = mapped_column(default=True, server_default="true")
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now(), onupdate=utcnow)


class LiveFeed(Base):
    """A calendar link (iCal) a user added as a source of shows, e.g. their Songkick one."""

    __tablename__ = "live_feeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # The address, encrypted (purpose "live_feed.url": it may hold a private token).
    url_enc: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)  # the calendar's own name, if it has one
    added_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    fetched_at: Mapped[dt.datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    show_count: Mapped[int | None]


class LiveSeen(Base):
    """When each show was first seen, to list new ones. Only a fingerprint of the source's
    ID is kept (SHA-256 of "source:id"), not the listing: Data Thistle's listings may only
    be kept a day, but a listing fetched again is still recognised."""

    __tablename__ = "live_seen"
    __table_args__ = (PrimaryKeyConstraint("user_id", "key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(48))
    first_seen_at: Mapped[dt.datetime]


class LiveHidden(Base):
    """An upcoming show the user hid ("Hide this gig"), by the same fingerprint as LiveSeen
    (a source's listings come and go; a hidden one stays hidden when it's found again)."""

    __tablename__ = "live_hidden"
    __table_args__ = (PrimaryKeyConstraint("user_id", "key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(64))
    hidden_at: Mapped[dt.datetime]
