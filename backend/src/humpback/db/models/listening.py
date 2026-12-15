"""Listening: history and its imports, scrobbling, ratings' log, plays seen in Plex, top 10s,
hidden songs, and Today in music."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base, TimestampMixin


class ListenImport(Base):
    """One import of a user's listening history from another service."""

    __tablename__ = "listen_imports"
    __table_args__ = (Index("ix_listen_imports_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # lastfm | listenbrainz | librefm | maloja | spotify | applemusic | lb_send
    source: Mapped[str] = mapped_column(String(16))
    # The account's name; for Maloja the server's address; for a file, the file's name.
    username: Mapped[str] = mapped_column(String(255))
    # A key the import needs while it runs (Maloja's), encrypted: purpose "listen_import.secret".
    secret_enc: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    # queued | running | succeeded | failed
    # Only listens in (window_from, window_to] are fetched: a repeat import picks up
    # where the last one ended, and listens made during the import don't shift pages.
    window_from: Mapped[dt.datetime | None]
    window_to: Mapped[dt.datetime]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[dt.datetime | None]
    finished_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # {"page": last page stored, "pages": n, "done": listens read, "total": n}
    progress: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # {"added": n, "existing": n, "skipped": n}
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    # Asked to stop from the app: "stop" (keep what's done) or "cancel" (also take it back,
    # where that's possible). The job checks between items.
    stop_requested: Mapped[str | None] = mapped_column(String(8))


class Listen(Base):
    """One play by one user: played here, read from Plex, or from an imported history.

    Listens keep the names they were played under (plus normalised keys), so plays of
    music that isn't, or is no longer, in a library still count.
    """

    __tablename__ = "listens"
    __table_args__ = (
        # Makes imports idempotent: the same play from the same source is stored once.
        UniqueConstraint(
            "user_id", "source", "listened_at", "artist_key", "track_key", name="uq_listens_play"
        ),
        Index("ix_listens_user_time", "user_id", "listened_at"),
        Index("ix_listens_user_track", "user_id", "artist_key", "track_key"),
        # A Plex history entry is stored once, however often it's read.
        Index(
            "uq_listens_source_ref",
            "user_id",
            "library_id",
            "source_ref",
            unique=True,
            postgresql_where=text("source_ref IS NOT NULL"),
        ),
        # Deleting a play looks for the plays that are duplicates of it.
        Index(
            "ix_listens_duplicate_of",
            "duplicate_of",
            postgresql_where=text("duplicate_of IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # When the track started playing (Last.fm and ListenBrainz convention).
    listened_at: Mapped[dt.datetime]
    source: Mapped[str] = mapped_column(String(16))  # plex | own | an IMPORTED source
    import_id: Mapped[int | None] = mapped_column(
        ForeignKey("listen_imports.id", ondelete="SET NULL")
    )
    artist_name: Mapped[str] = mapped_column(Text)
    album_name: Mapped[str | None] = mapped_column(Text)
    track_name: Mapped[str] = mapped_column(Text)
    artist_key: Mapped[str] = mapped_column(Text)
    album_key: Mapped[str | None] = mapped_column(Text)
    track_key: Mapped[str] = mapped_column(Text)
    duration_ms: Mapped[int | None]
    artist_mbid: Mapped[str | None] = mapped_column(String(36))
    release_mbid: Mapped[str | None] = mapped_column(String(36))
    recording_mbid: Mapped[str | None] = mapped_column(String(36))
    # Plex plays: the server and track played, and Plex's `historyKey`.
    library_id: Mapped[int | None] = mapped_column(ForeignKey("libraries.id", ondelete="SET NULL"))
    item_key: Mapped[int | None] = mapped_column(BigInteger)
    source_ref: Mapped[str | None] = mapped_column(Text)
    # Plays reported as they played: the player and where it played from.
    client: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(String(64))
    network: Mapped[str | None] = mapped_column(String(8))  # lan | wan
    location: Mapped[str | None] = mapped_column(Text)  # "Oslo, Norway" (from the IP database)
    # ISO country and continent codes of `location` (home-network plays: the server's).
    country_code: Mapped[str | None] = mapped_column(String(2))
    continent_code: Mapped[str | None] = mapped_column(String(2))
    # Same play recorded by another source (e.g. a Plexamp play also scrobbled to Last.fm).
    duplicate_of: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("listens.id", ondelete="SET NULL")
    )
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class HistoryCursor(Base):
    """How far Plex's play history has been read, per server connection and music library."""

    __tablename__ = "history_cursors"
    __table_args__ = (PrimaryKeyConstraint("connection_id", "section_key"),)

    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    section_key: Mapped[str] = mapped_column(String(16))
    # Newest `viewedAt` read so far; the next read starts a little before it.
    viewed_through: Mapped[dt.datetime | None]
    backfilled_at: Mapped[dt.datetime | None]  # when all older history had been read
    last_run_at: Mapped[dt.datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)


class ListenBrainzLink(TimestampMixin, Base):
    """A user's ListenBrainz account, for scrobbling their new plays."""

    __tablename__ = "listenbrainz_links"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # ListenBrainz user token, encrypted (purpose "user.listenbrainz_token").
    token_enc: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(255))
    # Only plays that started from this time on are sent.
    enabled_at: Mapped[dt.datetime]
    # Listens up to this id have been handled (sent or skipped).
    submitted_through_id: Mapped[int] = mapped_column(BigInteger, default=0)
    sent_count: Mapped[int] = mapped_column(default=0)
    last_submitted_at: Mapped[dt.datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    # ListenBrainz rejected the token: nothing is sent until it's replaced.
    paused: Mapped[bool] = mapped_column(default=False)


class RatingEvent(Base):
    """A rating set in Humpback: an append-only log for undo and history."""

    __tablename__ = "rating_events"
    __table_args__ = (
        Index("ix_rating_events_user", "user_id", "id"),
        Index("ix_rating_events_item", "user_id", "library_id", "item_key", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    item_type: Mapped[str] = mapped_column(String(8))
    old_rating: Mapped[float | None] = mapped_column(Float)  # 0-10; None = unrated
    new_rating: Mapped[float | None] = mapped_column(Float)
    # When the old rating had been set: an undo puts that back too (so the item returns to
    # its place in "your ratings" instead of looking newly rated).
    old_rated_at: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    undone_at: Mapped[dt.datetime | None]


class PlaySession(Base):
    """A track noted as it played (by the player's own reports), to
    tell finished plays from skips and to know the player and where it played from."""

    __tablename__ = "play_sessions"
    __table_args__ = (
        UniqueConstraint("library_id", "session_key", "item_key", "started_at"),
        Index("ix_play_sessions_user_track", "user_id", "item_key", "last_seen_at"),
        Index("ix_play_sessions_open", "library_id", "ended_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_key: Mapped[str] = mapped_column(String(64))
    item_key: Mapped[int] = mapped_column(BigInteger)
    started_at: Mapped[dt.datetime]
    last_seen_at: Mapped[dt.datetime]
    ended_at: Mapped[dt.datetime | None]
    # Furthest position reached, and the track's length (ms).
    max_offset_ms: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int | None]
    client: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(String(64))
    network: Mapped[str | None] = mapped_column(String(8))
    location: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(String(2))
    continent_code: Mapped[str | None] = mapped_column(String(2))


class TopSeen(Base):
    """A person's all-time top 10 artists, albums or songs as last seen, to tell them when
    one enters it or there's a new #1 (see humpback.history.top_watch)."""

    __tablename__ = "top_seen"
    __table_args__ = (PrimaryKeyConstraint("user_id", "kind"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # artist | album | track
    # [{"key": "artist key/album key", "name", "artist", "listens"}], #1 first.
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # Worked out from the listens up to this one (nothing to do until there are newer).
    last_listen_id: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[dt.datetime]


class HiddenSong(Base):
    """A song someone doesn't want in History -> Rediscover (or its forgotten favourites
    playlist). Any release of the song hides it."""

    __tablename__ = "hidden_songs"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id", "item_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    hidden_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class ScrobbledArtistChoice(Base):
    """What someone said about an artist in their history the library doesn't have (Scrobbled,
    not in your library): hidden from the list, or linked to one of the library's artists
    (scrobbled under another name: "British Sea Power" for "Sea Power"). A linked one's listens
    count as the library artist's (`to_key`: their name's key, as listens are matched)."""

    __tablename__ = "scrobbled_artist_choices"
    __table_args__ = (PrimaryKeyConstraint("user_id", "artist_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    artist_key: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(default=False)
    library_id: Mapped[int | None] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int | None] = mapped_column(BigInteger)
    to_key: Mapped[str | None] = mapped_column(Text)
    chosen_at: Mapped[dt.datetime]


class ScrobbleTarget(Base):
    """Another service a user's new plays are sent to: Last.fm, a ListenBrainz-compatible
    server (Maloja, Koito, Multi-Scrobbler…) or Libre.fm (or another GNU FM server)."""

    __tablename__ = "scrobble_targets"
    __table_args__ = (UniqueConstraint("user_id", "kind", "api_url"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # listenbrainz | librefm | lastfm (protocol)
    # What was picked: maloja | koito | multi-scrobbler | listenbrainz-other | librefm | lastfm
    service: Mapped[str] = mapped_column(String(24))
    api_url: Mapped[str] = mapped_column(Text)
    # The token (ListenBrainz-compatible) or session key (Libre.fm, Last.fm), encrypted.
    token_enc: Mapped[str] = mapped_column(Text)
    username: Mapped[str | None] = mapped_column(String(255))
    # Only plays that started from this time on are sent.
    enabled_at: Mapped[dt.datetime]
    submitted_through_id: Mapped[int] = mapped_column(BigInteger, default=0)
    sent_count: Mapped[int] = mapped_column(default=0)
    last_submitted_at: Mapped[dt.datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    paused: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class TodayPage(Base):
    """Today in music (humpback.today): what's kept for a day of the year ("12-04"), by
    source: Wikipedia's music events ("events") or Wikidata's music films ("films"). Shared by
    every server."""

    __tablename__ = "today_pages"
    __table_args__ = (PrimaryKeyConstraint("source", "day"),)

    source: Mapped[str] = mapped_column(String(16))
    day: Mapped[str] = mapped_column(String(5))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    fetched_at: Mapped[dt.datetime]


class TodayCheck(Base):
    """Today in music: when something was last fetched ("films", "page:<Wikipedia page>"), and
    the error if it failed (tried again the next day)."""

    __tablename__ = "today_checks"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    checked_at: Mapped[dt.datetime]
    error: Mapped[str | None] = mapped_column(Text)


class NumberOne(Base):
    """A chart's number one from the week it got there (until the next), read from Wikipedia's
    lists (`page`): the Billboard Hot 100 ("billboard"), the UK singles chart ("uk") and
    Sverigetopplistan ("se")."""

    __tablename__ = "number_ones"
    __table_args__ = (PrimaryKeyConstraint("chart", "starts"),)

    chart: Mapped[str] = mapped_column(String(16))
    starts: Mapped[dt.date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(Text)
    artist: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    page: Mapped[str] = mapped_column(Text)


class ArtistDay(Base):
    """An artist's birthday, day of death, or a band's forming or split (full dates only), by
    the artist's MusicBrainz ID: from Wikidata, or MusicBrainz where Wikidata has nothing."""

    __tablename__ = "artist_days"
    __table_args__ = (
        PrimaryKeyConstraint("mbid", "kind"),
        Index("ix_artist_days_month_day", "month_day"),
    )

    mbid: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(8))  # born | died | formed | split
    day: Mapped[dt.date] = mapped_column(Date)
    month_day: Mapped[str] = mapped_column(String(5))  # "12-04"


class ArtistDayCheck(Base):
    """When an artist's days were last looked up, and where they were found (None: nowhere)."""

    __tablename__ = "artist_day_checks"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    source: Mapped[str | None] = mapped_column(String(16))
    checked_at: Mapped[dt.datetime]
