"""Broadcasts: a public link to what someone's playing right now, who's listening, and the
tracks they ask for."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text,
)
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
    # The most listeners are sent (humpback.player.transcode.Quality), under the cap the admin
    # has for public links.
    quality: Mapped[str] = mapped_column(String(8), default="original", server_default="original")
    # What listeners can do: "listen", "request" (ask for tracks, and vote) or "add" (put
    # them in the queue themselves).
    can: Mapped[str] = mapped_column(String(8), default="listen", server_default="listen")
    # Where they may ask from: one of the person's playlists (`own_playlists`), or None: the
    # library. (No foreign key: with the playlist gone there's nothing to ask for, rather
    # than everything.)
    from_playlist: Mapped[int | None] = mapped_column(BigInteger)
    # The request with the most votes goes in by itself when little is lined up.
    auto_add: Mapped[bool] = mapped_column(default=False, server_default="false")
    requests_open: Mapped[bool] = mapped_column(default=True, server_default="true")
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
    # Whose page it is, by an id their browser made up and keeps: one vote each, the same
    # after opening the page again.
    visitor: Mapped[str | None] = mapped_column(String(64))


class BroadcastRequest(Base):
    """A track a listener asked for, waiting: gone once it's in the queue or turned down. A
    track waits once: asking for it again is a vote."""

    __tablename__ = "broadcast_requests"
    __table_args__ = (
        UniqueConstraint("broadcast_id", "item_key", name="uq_broadcast_requests_track"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    visitor: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(24))  # as they gave it, if they did
    made_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class BroadcastVote(Base):
    """A visitor's vote for a request (whoever asked has voted for it)."""

    __tablename__ = "broadcast_votes"
    __table_args__ = (PrimaryKeyConstraint("request_id", "visitor"),)

    request_id: Mapped[int] = mapped_column(ForeignKey("broadcast_requests.id", ondelete="CASCADE"))
    visitor: Mapped[str] = mapped_column(String(64))


class BroadcastAdded(Base):
    """A track a listener put in the queue (`item_id`, its place in the queue `queue_id`), and
    who: for how many each may have coming up, and to take theirs out again."""

    __tablename__ = "broadcast_added"
    __table_args__ = (PrimaryKeyConstraint("broadcast_id", "queue_id", "item_id"),)

    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id", ondelete="CASCADE"))
    queue_id: Mapped[int] = mapped_column(BigInteger)
    item_id: Mapped[int] = mapped_column(BigInteger)
    visitor: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(24))  # as they gave it, if they did
    made_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class BroadcastBlock(Base):
    """A visitor whose requests and votes a broadcast no longer takes."""

    __tablename__ = "broadcast_blocks"
    __table_args__ = (PrimaryKeyConstraint("broadcast_id", "visitor"),)

    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id", ondelete="CASCADE"))
    visitor: Mapped[str] = mapped_column(String(64))
