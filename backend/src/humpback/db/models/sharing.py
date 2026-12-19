"""Public links, their visitors, and mix tapes."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    ForeignKey,
    Index,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, deferred, mapped_column

from humpback.db.models.base import Base, utcnow


class ShareLink(Base):
    """A public link to an album or a song, or a mix tape or a CD (humpback.sharing): its
    token, whose it is, what it shares (with its name, as it was), when it ends, and how often
    it's been played. A mix tape or a CD (made from a playlist: item_key is the playlist's id)
    has its songs, its look (a MixLook) and maybe a picture. The token is kept as its SHA-256
    (to find the link by) and encrypted (to show its maker the link again): the database alone
    gives no working link."""

    __tablename__ = "share_links"
    __table_args__ = (Index("ix_share_links_user", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_enc: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(16))  # album | song | tape | cd | soniverse
    item_key: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(Text)
    subtitle: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[dt.datetime | None]
    revoked_at: Mapped[dt.datetime | None]
    plays: Mapped[int] = mapped_column(default=0)
    songs: Mapped[list[int] | None] = mapped_column(JSONB)
    look: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    picture: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    # For its maker: how often it was opened, how long it was listened to (as the page says),
    # and how much it sent.
    opens: Mapped[int] = mapped_column(default=0, server_default="0")
    last_opened_at: Mapped[dt.datetime | None]
    listened_s: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    bytes_sent: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    # What it has sent on `bytes_day` (UTC), for its allowance a day: kept here, not in the
    # web process's memory, so several web processes count together.
    bytes_day: Mapped[dt.date | None] = mapped_column(Date)
    bytes_today: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")


class SharePlayStart(Base):
    """When someone last started a track on a link (a keyed hash of their address, as
    ShareVisitor's): the same track started again within a minute isn't another play. Old
    rows are cleared away by the hourly clean-up; gone with the link."""

    __tablename__ = "share_play_starts"
    __table_args__ = (PrimaryKeyConstraint("link_id", "track", "visitor"),)

    link_id: Mapped[int] = mapped_column(ForeignKey("share_links.id", ondelete="CASCADE"))
    track: Mapped[int]
    visitor: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[dt.datetime]


class ShareVisitor(Base):
    """Someone who opened a link, for its maker's numbers: a keyed hash of their address (for
    this link only: it can't be turned back into the address, nor matched across links) and
    their country. Gone with the link."""

    __tablename__ = "share_visitors"
    __table_args__ = (PrimaryKeyConstraint("link_id", "visitor"),)

    link_id: Mapped[int] = mapped_column(ForeignKey("share_links.id", ondelete="CASCADE"))
    visitor: Mapped[str] = mapped_column(String(32))
    country_code: Mapped[str | None] = mapped_column(String(2))
    first_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    last_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    # When an opening of theirs last counted (again within half an hour doesn't).
    opened_at: Mapped[dt.datetime | None]


class Mix(Base):
    """A mix tape or a CD someone is making (Play → Playlists → Your mix tapes): kept to come
    back to, as it was left: its look (a MixLook), its songs in order, its picture, and the
    playlist it was made from (none: made from scratch)."""

    __tablename__ = "mixes"
    __table_args__ = (Index("ix_mixes_connection", "connection_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(8))  # tape | cd
    title: Mapped[str] = mapped_column(Text)
    look: Mapped[dict[str, Any]] = mapped_column(JSONB)
    songs: Mapped[list[int]] = mapped_column(JSONB)
    playlist_id: Mapped[int | None] = mapped_column(ForeignKey("playlists.id", ondelete="SET NULL"))
    picture: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(default=utcnow, onupdate=utcnow)
