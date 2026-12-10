"""Other Humpback servers this one is paired with (humpback.federation)."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import ForeignKey, Index, PrimaryKeyConstraint, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base

__all__ = ["Peer", "PeerGrant", "PeerInvite", "PeerNonce"]


class Peer(Base):
    """A server this one is paired with: its key is what its requests are checked against,
    and deleting the row is revoking it."""

    __tablename__ = "peers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(Text)  # where it's reached, as it gave it
    key_id: Mapped[str] = mapped_column(String(32), unique=True)
    public_key: Mapped[str] = mapped_column(String(64))  # base64, 32 bytes
    invited: Mapped[bool] = mapped_column(default=False)  # we made the link (else: we used theirs)
    requests_per_hour: Mapped[int] = mapped_column(default=600, server_default="600")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    key_changed_at: Mapped[dt.datetime | None]
    last_heard_at: Mapped[dt.datetime | None]  # a signed request of theirs
    last_reached_at: Mapped[dt.datetime | None]  # a request of ours they answered


class PeerInvite(Base):
    """A link another server pairs with: good once, for a week. Only its token's hash."""

    __tablename__ = "peer_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    note: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[dt.datetime]


class PeerNonce(Base):
    """A signature's nonce, seen: the same signed request isn't believed twice. Kept for as
    long as a signature's time is accepted."""

    __tablename__ = "peer_nonces"
    __table_args__ = (
        PrimaryKeyConstraint("peer_id", "nonce"),
        Index("ix_peer_nonces_seen", "seen_at"),
    )

    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))
    nonce: Mapped[str] = mapped_column(String(64))
    seen_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class PeerGrant(Base):
    """Something a person at a paired server may do here ("joakim" there may "stream"),
    until it's taken away. Not an account: they're believed because their server signs."""

    __tablename__ = "peer_grants"
    __table_args__ = (UniqueConstraint("peer_id", "person", "what"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"), index=True)
    person: Mapped[str] = mapped_column(String(255))  # their name at their server
    what: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
