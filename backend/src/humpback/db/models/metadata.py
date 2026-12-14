"""Metadata this server looked up or took in from paired servers (humpback.claims,
humpback.take_in and humpback.federation.metadata)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import BigInteger, Date, ForeignKey, Index, LargeBinary, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base

__all__ = [
    "AgreedClaim",
    "Claim",
    "ClaimPack",
    "MetadataSuggestion",
    "PeerMetadata",
    "ServiceUse",
]


class Claim(Base):
    """One answer of a source's, with where it came from: "MusicBrainz says this about
    release X". `key` is what it's about ("release/<mbid>", "country/<mbid>",
    "members/<mbid>"). `peer_id` None: this server asked the source itself. Otherwise a
    paired server did, and passed it on in the signed pack `pack`; deleting the pairing
    deletes what it gave."""

    __tablename__ = "claims"
    __table_args__ = (
        Index("uq_claims_own", "key", unique=True, postgresql_where=text("peer_id IS NULL")),
        Index(
            "uq_claims_peer",
            "key",
            "peer_id",
            unique=True,
            postgresql_where=text("peer_id IS NOT NULL"),
        ),
        Index("ix_claims_check", "peer_id", postgresql_where=text("spot = 'due'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key: Mapped[str] = mapped_column(String(60))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(20), default="musicbrainz")
    asked: Mapped[str] = mapped_column(Text)  # the address the source was asked at
    fetched_at: Mapped[dt.datetime]
    raw_hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256 of the source's answer
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))
    pack: Mapped[str | None] = mapped_column(String(64))
    # Passed on: the paired server didn't ask the source itself. `maker` is the key id of the
    # server that did and signed the pack; `held_since` is when the paired server got it.
    maker: Mapped[str | None] = mapped_column(String(32))
    held_since: Mapped[dt.datetime | None]
    # A peer's claim picked to be checked against the source: due, ok or mismatch.
    spot: Mapped[str | None] = mapped_column(String(10))
    spot_at: Mapped[dt.datetime | None]
    # What the source said when a check didn't match (this server's own answer since).
    found: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ClaimPack(Base):
    """A batch of claims as a paired server signed it, named by its hash: what it said, in
    its own words. One with a claim that didn't match the source is kept as evidence (even
    after the pairing ends)."""

    __tablename__ = "claim_packs"

    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="SET NULL"))
    peer_name: Mapped[str] = mapped_column(String(120))
    key_id: Mapped[str] = mapped_column(String(32))  # of the server that made and signed it
    public_key: Mapped[str | None] = mapped_column(String(64))  # that server's key (base64)
    signature: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    claims: Mapped[int] = mapped_column(default=0)
    flagged: Mapped[bool] = mapped_column(default=False, server_default="false")
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class PeerMetadata(Base):
    """Taking metadata from one paired server: whether it's trusted for that (off until an
    admin turns it on), its summary of what it holds, and how its claims have checked out."""

    __tablename__ = "peer_metadata"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    take: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Its summary (a Bloom filter over the keys it holds), as last fetched.
    summary_version: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[bytes | None] = mapped_column(LargeBinary)
    summary_hashes: Mapped[int] = mapped_column(default=0, server_default="0")
    taken: Mapped[int] = mapped_column(default=0, server_default="0")
    taken_at: Mapped[dt.datetime | None]
    checked: Mapped[int] = mapped_column(default=0, server_default="0")
    mismatches: Mapped[int] = mapped_column(default=0, server_default="0")
    # [{key, said, found, pack, at}]: the claims that didn't match the source (the latest).
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # Set when too many of its claims didn't match: nothing more is taken until an admin
    # turns it on again. What it gave stays in use (but for the claims that didn't match)
    # until the admin has looked at it and decided: `kept_at` when it's to stay.
    stopped_at: Mapped[dt.datetime | None]
    kept_at: Mapped[dt.datetime | None]
    problem: Mapped[str | None] = mapped_column(Text)


class AgreedClaim(Base):
    """An answer several servers of the open network with standing, on unrelated networks,
    give alike (humpback.federation.standing.agree): usable by the owner's rules for "the
    network" until this server has the source's own answer. `servers`: their key ids."""

    __tablename__ = "agreed_claims"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[dt.datetime]
    agreed_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # agreed (three servers), or established (five, each held here a month, undoubted).
    level: Mapped[str] = mapped_column(String(12), default="agreed", server_default="agreed")
    servers: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")


class MetadataSuggestion(Base):
    """A change to one album or artist's metadata that's offered, not made: accepted or
    refused on the review page. An accepted one is applied after every scan. `peer_id`: the
    paired server whose claim it came from (None: this server's own lookup)."""

    __tablename__ = "metadata_suggestions"
    __table_args__ = (
        Index("uq_metadata_suggestions", "library_id", "item_key", "field", unique=True),
        Index("ix_metadata_suggestions_state", "state", "field"),
        Index("ix_metadata_suggestions_group", "state", "field", "change", "peer_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(10))  # album | artist | track
    field: Mapped[str] = mapped_column(String(20))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)  # what's offered
    was: Mapped[dict[str, Any]] = mapped_column(JSONB)  # what it is now
    # How much it asks: adds (there's nothing there), more (detail beside what's there) or
    # changes (humpback.take_in.kind_of_change).
    change: Mapped[str] = mapped_column(String(10), default="changes", server_default="changes")
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))
    # From what servers of the open network agree on (then `peer_id` is None too).
    network: Mapped[bool] = mapped_column(default=False, server_default="false")
    state: Mapped[str] = mapped_column(String(10), default="open")  # open | accepted | refused
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    decided_at: Mapped[dt.datetime | None]


class ServiceUse(Base):
    """How much this server asked of an outside service in a day (humpback.service_use):
    its requests, what came back, and when the last was. Kept for 30 days."""

    __tablename__ = "service_use"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    service: Mapped[str] = mapped_column(String(30), primary_key=True)
    requests: Mapped[int] = mapped_column(BigInteger, default=0)
    bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    last_at: Mapped[dt.datetime]
