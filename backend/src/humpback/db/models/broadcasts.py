"""Broadcasts: a public link to what someone's playing right now, and who's listening."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base, utcnow


class Broadcast(Base):
    """A person's broadcast (humpback.broadcasts): the player it follows, what listeners see,
    and when it ends. One a person at a time (`ended_at` none). The token is kept as a share
    link's is: its SHA-256, and encrypted to show its maker the link again."""

    __tablename__ = "broadcasts"
    __table_args__ = (
        Index(
            "uq_broadcasts_on_air",
            "user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_enc: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    player: Mapped[str] = mapped_column(String(80))
    show_queue: Mapped[bool] = mapped_column(default=True, server_default="true")
    most: Mapped[int] = mapped_column(default=20, server_default="20")
    started_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[dt.datetime | None]
    ended_at: Mapped[dt.datetime | None]


class BroadcastListener(Base):
    """Someone listening to a broadcast: a page with its line open, by an id the server gave it
    (its tracks are only sent to one that's here). `sent`: how much it's been sent, for what a
    listener may take. Gone when its line closes, or hasn't been seen for a while."""

    __tablename__ = "broadcast_listeners"
    __table_args__ = (Index("ix_broadcast_listeners_broadcast", "broadcast_id", "seen_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id", ondelete="CASCADE"))
    since: Mapped[dt.datetime] = mapped_column(default=utcnow)
    seen_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    sent: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
