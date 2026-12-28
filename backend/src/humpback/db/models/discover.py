"""Discover and releases: suggested artists, new releases (MusicBrainz), music requests."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    BigInteger,
    Date,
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


class MusicRequest(Base):
    """An album or artist someone asked for (status "waiting" until an admin decides), or
    added themselves within their limits (`direct`). See humpback.music_requests."""

    __tablename__ = "music_requests"
    __table_args__ = (
        Index("ix_music_requests_user", "user_id", "created_at"),
        Index("ix_music_requests_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # album | artist
    mbid: Mapped[str] = mapped_column(String(36))  # the release group's, or the artist's
    title: Mapped[str] = mapped_column(String(500))
    artist: Mapped[str | None] = mapped_column(String(500))
    release_kind: Mapped[str | None] = mapped_column(String(16))  # album, ep, live...
    tracks: Mapped[int | None]
    note: Mapped[str | None] = mapped_column(Text)  # from the person asking
    # waiting | approved | downloaded | declined | failed | done (by hand, without Lidarr)
    status: Mapped[str] = mapped_column(String(12))
    reply: Mapped[str | None] = mapped_column(Text)  # why declined, or what went wrong
    direct: Mapped[bool] = mapped_column(default=False)  # added by them, within limits
    lidarr_id: Mapped[int | None]
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)  # once downloaded
    created_at: Mapped[dt.datetime]
    decided_at: Mapped[dt.datetime | None]
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class HiddenSuggestion(Base):
    """An artist someone doesn't want suggested for their library (Library → Artists to add)."""

    __tablename__ = "hidden_suggestions"
    __table_args__ = (PrimaryKeyConstraint("user_id", "artist_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    artist_key: Mapped[str] = mapped_column(Text)  # normalise_artist(name)
    name: Mapped[str] = mapped_column(String(255))
    hidden_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class DiscoverArt(Base):
    """fanart.tv artwork of an artist suggested on Library → Explore → Discover (the top few): the
    artist found on MusicBrainz by name, and which of its images are saved under
    DATA_DIR/discover-art (see humpback.discover_art)."""

    __tablename__ = "discover_art"

    artist_key: Mapped[str] = mapped_column(Text, primary_key=True)  # normalise_artist(name)
    name: Mapped[str] = mapped_column(String(255))
    mbid: Mapped[str | None] = mapped_column(String(36))
    background: Mapped[bool] = mapped_column(default=False)
    banner: Mapped[bool] = mapped_column(default=False)
    logo: Mapped[bool] = mapped_column(default=False)
    checked_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    error: Mapped[str | None] = mapped_column(Text)


class ReleaseGroup(Base):
    """An artist's release group on MusicBrainz (album, EP, single...), for Library -> Releases.
    Shared by every server, by the artist's MBID; the worker refreshes them (`releases`)."""

    __tablename__ = "release_groups"
    __table_args__ = (
        PrimaryKeyConstraint("artist_mbid", "mbid"),
        Index("ix_release_groups_released", "released"),
    )

    artist_mbid: Mapped[str] = mapped_column(String(36))
    mbid: Mapped[str] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(Text)
    # normalise_title(title), to match library albums named the same.
    title_norm: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))  # album|ep|single|live|compilation|other
    primary_type: Mapped[str | None] = mapped_column(String(32))
    secondary_types: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # As MusicBrainz gives it: "2019", "2019-05" or "2019-05-21".
    first_release_date: Mapped[str | None] = mapped_column(String(10))
    # The same as a date (the 1st of the month / year when only those are known).
    released: Mapped[dt.date | None] = mapped_column(Date)


class ArtistCount(Base):
    """How many listen to an artist's songs, as a source counts them (`source`:
    "listenbrainz" or "lastfm"): `titles` is normalise_title(title) → listeners. Last.fm's are
    only the library's titles, 0 for one it didn't list. By the artist's MBID, for every library
    (humpback.popularity_sources, humpback.popularity_lastfm)."""

    __tablename__ = "artist_counts"

    artist_mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    titles: Mapped[dict[str, int]] = mapped_column(JSONB)
    checked_at: Mapped[dt.datetime]


class ArtistReleaseCheck(Base):
    """When an artist's release groups were last read from MusicBrainz."""

    __tablename__ = "artist_release_checks"

    artist_mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    checked_at: Mapped[dt.datetime]
    # False: MusicBrainz doesn't know the MBID (merged or deleted there).
    found: Mapped[bool] = mapped_column(default=True)


class HiddenRelease(Base):
    """A release group someone doesn't want to see in Library -> Releases."""

    __tablename__ = "hidden_releases"
    __table_args__ = (PrimaryKeyConstraint("user_id", "mbid"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mbid: Mapped[str] = mapped_column(String(36))
    hidden_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
