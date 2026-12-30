"""The library mirror: sections, artists, albums, tracks, tags, and what's known about them
(areas, members, colours, covers, similar and sonically close artists, covers of songs).

Metadata (artists, albums, tracks, tags) is stored once per library and keyed by
(library_id, item_key). Everything personal lives in `user_item_state`, which also
records *which* items each user's own token can see: library queries always go through
it, so nobody sees items they have no access to."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    REAL,
    BigInteger,
    Computed,
    Date,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.fold import TITLE_KEY
from humpback.db.models.base import Base, TimestampMixin


class LibrarySection(Base):
    """Server-level sync state for one music library."""

    __tablename__ = "library_sections"
    __table_args__ = (PrimaryKeyConstraint("library_id", "section_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    section_key: Mapped[str] = mapped_column(String(16))
    title: Mapped[str | None] = mapped_column(String(255))
    # Last full sync run by the server owner (the only kind that may delete metadata).
    last_owner_full_sync_at: Mapped[dt.datetime | None]


class UserSectionSync(Base):
    """Per-user sync state for one music library (watermark for incremental syncs)."""

    __tablename__ = "user_section_syncs"
    __table_args__ = (PrimaryKeyConstraint("connection_id", "section_key"),)

    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    section_key: Mapped[str] = mapped_column(String(16))
    last_full_sync_at: Mapped[dt.datetime | None]
    # Start time of the last successful sync of any kind; incremental syncs fetch what
    # changed since then.
    last_sync_started_at: Mapped[dt.datetime | None]


class _LibraryItem:
    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    section_key: Mapped[str] = mapped_column(String(16))
    guid: Mapped[str | None] = mapped_column(Text)
    mbid: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    title_sort: Mapped[str | None] = mapped_column(Text)
    # What it's put in order by, A to Z: its sort title (else its title) by its letters and
    # digits, as the letter index files it (see humpback.db.fold). Worked out by Postgres
    # whenever the row is written, so lists don't fold every name for each request.
    title_key: Mapped[str] = mapped_column(Text, Computed(TITLE_KEY, persisted=True))
    summary: Mapped[str | None] = mapped_column(Text)
    thumb: Mapped[str | None] = mapped_column(Text)
    art: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[dt.datetime | None]
    plex_updated_at: Mapped[dt.datetime | None]
    # Tracks: Plex `ratingCount` (Last.fm listeners). Albums / artists: derived from their
    # tracks, see humpback.sync.popularity. Shown; what's compared is the score.
    popularity: Mapped[int | None] = mapped_column(BigInteger)
    # How popular it is among the library's, 0 to 100, by every source that counts who listens
    # (humpback.sync.places). None: nobody's counted.
    score: Mapped[float | None] = mapped_column(REAL)
    last_seen_at: Mapped[dt.datetime]


class OwnItem(Base):
    """An item's key in a library of Humpback's own (humpback.own_library): given once,
    by what the item is (`identity`: a MusicBrainz id, or its names), never by where its file
    is, and kept when the item goes, so what hangs on the key survives renaming, moving and
    coming back. One run of numbers for artists, albums and tracks, one never used twice."""

    __tablename__ = "own_items"
    __table_args__ = (UniqueConstraint("library_id", "kind", "identity"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # artist | album | track
    identity: Mapped[str] = mapped_column(Text)


class BroughtFact(Base):
    """What Plex had for an item that the files don't say, brought over to the library of
    Humpback's own (humpback.own_import): when it was added to the library (the file's
    date says something else), an album's record label and its critic rating. The
    library's rows are made again at every read, so these are kept here, by the item's
    key, and put back on after each read (own_import.apply_brought)."""

    __tablename__ = "brought_facts"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    added_at: Mapped[dt.datetime | None]
    label: Mapped[str | None] = mapped_column(Text)
    critic_rating: Mapped[float | None] = mapped_column(Float)


class BroughtReleaseType(Base):
    """What kind of release Plex had an album down as (Live, Compilation, EP…), brought over
    to the library of Humpback's own (humpback.own_import). The tags don't hold a kind and
    the library's rows are made again at every read, so it's kept here, by the album's key,
    and put on by humpback.take_in.apply wherever no lookup has given one."""

    __tablename__ = "brought_release_types"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    release_type: Mapped[str] = mapped_column(Text)


class OwnArtistPicture(Base):
    """An artist's pictures brought over from Plex to the library of Humpback's own
    (humpback.own_import): their own picture and the large one behind their page, each as
    `/own/<sha1>`. The library's rows are made again from the files at every read of the music
    folder, so which artist has which is kept here, by the artist's key (which stays theirs)."""

    __tablename__ = "own_artist_pictures"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    thumb: Mapped[str | None] = mapped_column(Text)
    art: Mapped[str | None] = mapped_column(Text)


class OwnChosenPicture(Base):
    """The picture chosen for an artist or an album of a library of Humpback's own
    (humpback.own_pictures), as `/own/<sha1>`: it comes before the files' own. Kept by the
    item's key, as the library's rows are made again at every read of the music folder."""

    __tablename__ = "own_chosen_pictures"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)  # artist | album
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    thumb: Mapped[str] = mapped_column(Text)


class OwnMerge(Base):
    """Two artists or two albums of a library of Humpback's own that an admin said are one
    (humpback.own_merges): the files that say `identity` are part of `into` from then on, at
    every read of the music folder. By identity, not by key: it's what the files say."""

    __tablename__ = "own_merges"
    __table_args__ = (UniqueConstraint("library_id", "kind", "identity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # artist | album
    identity: Mapped[str] = mapped_column(Text)
    into: Mapped[str] = mapped_column(Text)
    # What the two were called, for the list of what's been merged.
    title: Mapped[str] = mapped_column(Text)
    into_title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class Artist(_LibraryItem, Base):
    __tablename__ = "artists"
    __table_args__ = (Index("ix_artists_server_section", "library_id", "section_key"),)

    country: Mapped[str | None] = mapped_column(String(128))
    # When it came into the library (None: before this was kept). What "new" is for a
    # library of Humpback's own: a file's date says nothing about when it arrived.
    first_seen_at: Mapped[dt.datetime | None] = mapped_column(server_default=func.now())
    # Normalised name, to match listens (see humpback.sync.parse.normalise_artist).
    name_key: Mapped[str | None] = mapped_column(Text)


class Album(_LibraryItem, Base):
    __tablename__ = "albums"
    __table_args__ = (
        Index("ix_albums_server_section", "library_id", "section_key"),
        Index("ix_albums_server_artist", "library_id", "artist_item_key"),
        Index("ix_albums_other_artists", "other_artist_keys", postgresql_using="gin"),
    )

    # When it came into the library (None: before this was kept): see Artist.
    first_seen_at: Mapped[dt.datetime | None] = mapped_column(server_default=func.now())
    artist_item_key: Mapped[int | None] = mapped_column(BigInteger)
    # A split release's other artists, as credited (own_library._splits). It's listed under
    # each of them: humpback.library.queries.by_artist.
    other_artist_keys: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), server_default=text("'{}'")
    )
    year: Mapped[int | None]
    released: Mapped[dt.date | None] = mapped_column(Date)
    studio: Mapped[str | None] = mapped_column(Text)
    critic_rating: Mapped[float | None] = mapped_column(Float)
    track_count: Mapped[int | None]
    # Normalised title, to match listens' album names.
    title_norm: Mapped[str | None] = mapped_column(Text)
    # What kind of release it is: its Subformat (Compilation, Live…) if Plex set one, else its
    # Format (Album, EP, Single), else Album. Kept by the sync, from the album's tags, each
    # time it stores them (`sync.runner`), so nothing has to look the tags up to list albums
    # or tracks.
    release_type: Mapped[str] = mapped_column(Text, server_default="Album")


class Track(_LibraryItem, Base):
    __tablename__ = "tracks"
    __table_args__ = (
        Index("ix_tracks_server_section", "library_id", "section_key"),
        Index("ix_tracks_server_album", "library_id", "album_item_key"),
        Index("ix_tracks_server_artist", "library_id", "artist_item_key"),
        Index("ix_tracks_versions", "library_id", "artist_key", "title_core"),
        Index("ix_tracks_server_format", "library_id", "file_format"),
    )

    album_item_key: Mapped[int | None] = mapped_column(BigInteger)
    artist_item_key: Mapped[int | None] = mapped_column(BigInteger)
    disc: Mapped[int | None]
    number: Mapped[int | None]
    duration_ms: Mapped[int | None]
    # Track artist when it differs from the album artist (e.g. features, compilations).
    original_title: Mapped[str | None] = mapped_column(Text)
    # Whose song a cover is: as the file's "original artist" tag has it, and as it's shown
    # (the tag and the cover lookups, by the owner's rules: humpback.take_in.apply_covers).
    cover_of_tag: Mapped[str | None] = mapped_column(Text)
    cover_of: Mapped[str | None] = mapped_column(Text)
    # The same by MusicBrainz ID, beside the name: the file's "MusicBrainz Original Artist
    # Id" tag, and the artist shown (when a lookup, a paired server or the tag knows the ID).
    cover_of_tag_mbid: Mapped[str | None] = mapped_column(String(36))
    cover_of_mbid: Mapped[str | None] = mapped_column(String(36))
    # Lower-cased title without "(2011 Remaster)"-style suffixes; groups duplicates.
    title_norm: Mapped[str] = mapped_column(Text)
    # The title without any bracketed or dashed suffix (live, demo, acoustic...): with the
    # artist, every version of a song (`sync.parse.core_title`; the Tracks page lists each once).
    title_core: Mapped[str | None] = mapped_column(Text)
    # Normalised track artist (original title, else album artist), to match listens.
    artist_key: Mapped[str | None] = mapped_column(Text)
    part_key: Mapped[str | None] = mapped_column(Text)
    # How many listen to it on Last.fm, by its title, asked of Last.fm itself: used instead of
    # `popularity`, and never passed on to other servers (humpback.popularity_lastfm).
    lastfm: Mapped[int | None] = mapped_column(BigInteger)
    # How many listen to it on ListenBrainz, by its title (humpback.popularity_sources).
    listenbrainz: Mapped[int | None] = mapped_column(BigInteger)
    # How popular it is for its artist, 0 to 100, and whether that's only its album's or
    # artist's middle, as nobody's counted it (humpback.sync.places).
    place: Mapped[float | None] = mapped_column(REAL)
    place_filled: Mapped[bool] = mapped_column(server_default=false())
    file_path: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[int | None] = mapped_column(BigInteger)  # bytes
    # Worked out by Postgres whenever the row is written, so they're never out of date and
    # the Tracks page doesn't run a regular expression over every track for each request.
    # The file's type, from its name ("…/01 Angel.flac": "flac").
    file_format: Mapped[str | None] = mapped_column(
        Text, Computed(r"lower(substring(file_path from '\.([A-Za-z0-9]+)$'))", persisted=True)
    )
    # Its title says it's live ("Angel (Live)", "Angel - live at…").
    live_title: Mapped[bool | None] = mapped_column(
        Computed(r"title ~* '[(\[-]\s*live\M'", persisted=True)
    )

    @property
    def listeners(self) -> int | None:
        """How many listen to it on Last.fm: by its own word, else as Plex or servers have it."""
        return self.popularity if self.lastfm is None else self.lastfm


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("library_id", "kind", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # genre | mood | style | country
    name: Mapped[str] = mapped_column(String(255))


class ItemTag(Base):
    __tablename__ = "item_tags"
    __table_args__ = (
        PrimaryKeyConstraint("library_id", "item_key", "tag_id"),
        Index("ix_item_tags_tag", "tag_id"),
    )

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"))


class ArtistArea(Base):
    """Where an artist is from, as MusicBrainz says (for artists the library has no country for).
    Shared by every server: keyed by MusicBrainz ID ("mbid:…") or normalised name
    ("name:…"). A None country was looked up and not found (tried again after a while)."""

    __tablename__ = "artist_areas"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    country_code: Mapped[str | None] = mapped_column(String(2))
    checked_at: Mapped[dt.datetime]
    # The paired server it came from (None: this server asked MusicBrainz itself).
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))


class BandMembers(Base):
    """A band's members, as MusicBrainz lists them (its "member of band" relations), with a
    short Wikipedia summary and photo of each where Wikidata links one (artist pages). Shared by
    every server, by the band's MusicBrainz ID. A solo artist is kept as `is_group` False, so
    it isn't looked up again soon (see humpback.band_members)."""

    __tablename__ = "band_members"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    is_group: Mapped[bool] = mapped_column(default=False)
    # [{mbid, name, instruments, begin, end, current, founder, bio, page_url, photo,
    #   photo_page}], current members first.
    members: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    checked_at: Mapped[dt.datetime]
    error: Mapped[str | None] = mapped_column(Text)
    # The paired server it came from (None: this server asked MusicBrainz itself). A row
    # from another server has no biographies or photos: it's looked up here when first shown.
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))


class ArtistYears(Base):
    """The years an artist has been active (artist pages), by their MusicBrainz ID, for every
    server: from the "years active" in their English Wikipedia infobox, else Wikidata's work
    period, else a band's MusicBrainz life span. No periods: none found (kept so it isn't asked
    again soon). See humpback.active_years."""

    __tablename__ = "artist_years"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    # [[start, end], ...] in order; end None: still active.
    periods: Mapped[list[list[int | None]]] = mapped_column(JSONB, default=list)
    source: Mapped[str | None] = mapped_column(String(24))  # "wikipedia", "wikidata", ...
    url: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[dt.datetime]
    error: Mapped[str | None] = mapped_column(Text)


class AlbumRating(Base):
    """How a source's listeners and reviewers rate an album (`mbid`: the album's MusicBrainz
    ID as the library has it; `source`: "critiquebrainz", "discogs"): 0 to 10, with how
    many rated it and the page. No rating: the source has none (kept so it isn't asked
    again soon). See humpback.album_ratings."""

    __tablename__ = "album_ratings"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    # (Up to 48: a plugin's is "plugin:<id>".)
    source: Mapped[str] = mapped_column(String(48), primary_key=True)
    rating: Mapped[float | None] = mapped_column(Float)
    votes: Mapped[int | None]
    url: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[dt.datetime]
    error: Mapped[str | None] = mapped_column(Text)
    # From what servers of the open network agree on, or from a paired server, not asked
    # of the source here (humpback.federation.album_ratings, .friends_texts): never passed
    # on as this server's own.
    network: Mapped[bool] = mapped_column(default=False, server_default="false")
    # The paired server that gave it ("peer:<id>", humpback.federation.friends.giver);
    # none where the open network agreed on it.
    given_by: Mapped[str | None] = mapped_column(String(32), index=True)


class AboutText(Base):
    """What a source has written about an artist or an album (`key`: "artist/<mbid>" or
    "album/<mbid>"; `source`: "wikipedia"), with the page it's from, that page's revision
    and the licence, so it can be named where it's shown. No text: the source has none
    (kept so it isn't asked again soon). See humpback.about."""

    __tablename__ = "about_texts"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    source: Mapped[str] = mapped_column(String(48), primary_key=True)
    text: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[str | None] = mapped_column(String(40))
    language: Mapped[str] = mapped_column(String(12), default="en", server_default="en")
    licence: Mapped[str | None] = mapped_column(String(40))
    checked_at: Mapped[dt.datetime]
    error: Mapped[str | None] = mapped_column(Text)
    # Taken from the open network, where servers with standing agree on it, or from a
    # paired server, and not yet held up against the source by this server
    # (humpback.federation.texts, .friends_texts).
    network: Mapped[bool] = mapped_column(default=False, server_default="false")
    # The paired server that gave it ("peer:<id>", humpback.federation.friends.giver);
    # none where the open network agreed on it.
    given_by: Mapped[str | None] = mapped_column(String(32), index=True)
    # SHA-256 of the page's address and the text (humpback.about.digest): what servers compare.
    sha256: Mapped[str | None] = mapped_column(String(64))


class AlbumColour(Base):
    """An album cover's main colour and its accent (worker, from a small thumbnail). `thumb` is
    the cover it was taken from: a new cover is looked at again. No colour: the cover couldn't
    be read."""

    __tablename__ = "album_colours"
    __table_args__ = (PrimaryKeyConstraint("library_id", "item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    thumb: Mapped[str] = mapped_column(Text)
    hex: Mapped[str | None] = mapped_column(String(7))
    hue: Mapped[float | None] = mapped_column(Float)  # 0-360
    saturation: Mapped[float | None] = mapped_column(Float)  # 0-1
    lightness: Mapped[float | None] = mapped_column(Float)  # 0-1
    # How light the whole cover is, 0-1 (relative luminance): light or dark backgrounds.
    brightness: Mapped[float | None] = mapped_column(Float)
    # Its liveliest colour (cover_colours.accent_colour), for the apps' colours from what's
    # playing; none for a cover without colour (black, grey, white).
    accent: Mapped[str | None] = mapped_column(String(7))
    # How much of it is about one colour, 0-1 (cover_colours.plain_share): the quiz leaves out the
    # all but plain ones.
    plain: Mapped[float | None] = mapped_column(Float)
    # cover_colours.METHOD it was worked out with (older: worked out again).
    method: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
    checked_at: Mapped[dt.datetime]


class CoverWords(Base):
    """Where the words are on a cover (humpback.cover_words), for the quiz to hide them. By the
    picture (a library picture's sha1), whichever albums have it. No boxes (null): it couldn't be
    looked at; an empty list: no words on it."""

    __tablename__ = "cover_words"

    picture: Mapped[str] = mapped_column(String(40), primary_key=True)
    # [[left, top, right, bottom], ...]: 0 to 1 of its sides.
    boxes: Mapped[list[list[float]] | None] = mapped_column(JSONB(none_as_null=True))
    hidden: Mapped[float] = mapped_column(Float)  # 0-1: how much of it they hide
    plain: Mapped[float] = mapped_column(Float)  # 0-1: how much of the rest is about one colour
    checked_at: Mapped[dt.datetime]


class AlbumCover(Base):
    """An album cover's size (measured by the worker, for Library → Edit →
    Album covers), and what's been done about it."""

    __tablename__ = "album_covers"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # The picture measured (a new one is measured again); null size: unreadable.
    thumb: Mapped[str | None] = mapped_column(Text)
    width: Mapped[int | None]
    height: Mapped[int | None]
    checked_at: Mapped[dt.datetime | None]
    # MusicBrainz release group found by name (when the library has no MBID for the album).
    mbid: Mapped[str | None] = mapped_column(String(64))
    # "This one's fine": left out of the lists of covers to improve.
    kept: Mapped[bool] = mapped_column(default=False)
    source: Mapped[str | None] = mapped_column(String(48))  # (a plugin's: "plugin:<id>")
    source_url: Mapped[str | None] = mapped_column(Text)
    applied_at: Mapped[dt.datetime | None]
    applied_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SimilarArtist(Base):
    __tablename__ = "similar_artists"
    __table_args__ = (PrimaryKeyConstraint("library_id", "artist_item_key", "position"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    artist_item_key: Mapped[int] = mapped_column(BigInteger)
    position: Mapped[int]
    name: Mapped[str] = mapped_column(String(255))


class UserItemState(Base):
    """A user's own view of an item: rating, plays, and that their token can see it."""

    __tablename__ = "user_item_state"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "library_id", "item_key"),
        Index("ix_user_item_state_type", "user_id", "library_id", "item_type"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    item_type: Mapped[str] = mapped_column(String(8))  # artist | album | track
    section_key: Mapped[str] = mapped_column(String(16))
    user_rating: Mapped[float | None] = mapped_column(Float)  # 0-10 (half stars)
    view_count: Mapped[int] = mapped_column(default=0)
    skip_count: Mapped[int] = mapped_column(default=0)
    last_viewed_at: Mapped[dt.datetime | None]
    last_rated_at: Mapped[dt.datetime | None]
    seen_at: Mapped[dt.datetime]
    # The user's listens from Humpback's history (plays here, Plex's and imports), matched by name.
    listens: Mapped[int] = mapped_column(default=0, server_default="0")
    # Tracks: the user's latest listen in that history, matched the same way.
    last_listened_at: Mapped[dt.datetime | None]


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (Index("ix_sync_runs_connection", "connection_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(16))  # full | incremental
    trigger: Mapped[str] = mapped_column(String(16))  # manual | schedule | setup
    status: Mapped[str] = mapped_column(String(16), default="queued")
    # queued | running | succeeded | failed
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[dt.datetime | None]
    finished_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    progress: Mapped[dict[str, Any]] = mapped_column(default=dict)
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class SongCover(Base):
    """Whether a song is a cover, and of whose song (SecondHandSongs, then MusicBrainz): looked
    up once per song, by its normalised artist and title, whichever releases and servers have
    it."""

    __tablename__ = "song_covers"
    __table_args__ = (
        PrimaryKeyConstraint("artist_key", "title_norm"),
        Index("ix_song_covers_checked", "checked_at"),
        Index("ix_song_covers_original", "original_artist_key", "original_title_norm"),
    )

    artist_key: Mapped[str] = mapped_column(Text)
    title_norm: Mapped[str] = mapped_column(Text)
    # cover | original (the artist's own song, or a re-recording of it) | unknown (not on
    # SecondHandSongs) | error (tried again the next day)
    status: Mapped[str] = mapped_column(String(12))
    original_artist: Mapped[str | None] = mapped_column(Text)
    original_title: Mapped[str | None] = mapped_column(Text)
    # The original as tracks are keyed (normalise_artist, normalise_title): the library's tracks
    # that are the original of a cover (Tracks → Covers → Only originals).
    original_artist_key: Mapped[str | None] = mapped_column(Text)
    original_title_norm: Mapped[str | None] = mapped_column(Text)
    # By MusicBrainz ID: the recording MusicBrainz was asked about (the claim "cover/<mbid>"
    # holds its answer), and the original artist, when MusicBrainz has them among those who
    # recorded the song as their own. What paired servers pass on goes by these, not names.
    mbid: Mapped[str | None] = mapped_column(String(36))
    original_artist_mbid: Mapped[str | None] = mapped_column(String(36))
    # Pages on the source: this recording, and the original's.
    performance_url: Mapped[str | None] = mapped_column(Text)
    original_url: Mapped[str | None] = mapped_column(Text)
    # Where the answer came from: secondhandsongs | musicbrainz (for unknown, the last tried).
    source: Mapped[str] = mapped_column(String(24), default="secondhandsongs")
    # The sources asked, comma-separated ("secondhandsongs,musicbrainz").
    tried: Mapped[str] = mapped_column(String(64), default="")
    # Requests made to SecondHandSongs for it, counted against its limits.
    requests: Mapped[int] = mapped_column(SmallInteger, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[dt.datetime]


class SonicNeighbour(Base):
    """An artist that sounds like another, on a server: by Plex's sonic analysis (scanned
    weekly by humpback.sonic), or for a library of our own by our own (humpback.sonic_artists).
    For the artist page's "Sounds like" and Play's Islands and Hubs."""

    __tablename__ = "sonic_neighbours"
    __table_args__ = (PrimaryKeyConstraint("library_id", "artist_item_key", "neighbour_item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    artist_item_key: Mapped[int] = mapped_column(BigInteger)
    neighbour_item_key: Mapped[int] = mapped_column(BigInteger)
    # How near, among the artist's neighbours: 0 the nearest (None: Plex's, kept unordered).
    rank: Mapped[int | None] = mapped_column(SmallInteger)


class SonicScan(Base):
    """When a server's artists were last asked for their sonic neighbours (and what came of it:
    none at all when the server has no sonic analysis)."""

    __tablename__ = "sonic_scans"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    scanned_at: Mapped[dt.datetime]
    artists: Mapped[int] = mapped_column(default=0)
    links: Mapped[int] = mapped_column(default=0)
    # The genre and style tags the soniverse was worked out from, as a hash (ours only).
    tags: Mapped[str | None] = mapped_column(String(64))


class SoniversePoint(Base):
    """Where an artist sits on a server's soniverse (humpback.soniverse): a place in 3D and
    one in 2D (each its own layout), their broad genre and likeliest style, and how crowded
    it is around them in each (0 spread out, 1 the most crowded). Worked out with the
    artists' sonic neighbours, for a library of our own."""

    __tablename__ = "soniverse_points"
    __table_args__ = (PrimaryKeyConstraint("library_id", "artist_item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    artist_item_key: Mapped[int] = mapped_column(BigInteger)
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    z: Mapped[float] = mapped_column(Float)
    u: Mapped[float] = mapped_column(Float)
    v: Mapped[float] = mapped_column(Float)
    crowd3: Mapped[float] = mapped_column(Float, default=0.0)
    crowd2: Mapped[float] = mapped_column(Float, default=0.0)
    # One of humpback.soniverse.GENRES' keys, and a Discogs style ("Doom Metal"), if any.
    genre: Mapped[str] = mapped_column(String(20))
    style: Mapped[str | None] = mapped_column(String(100))
    # My library's genres (humpback.genres.Genre), the main one first; none until the next scan
    # for one placed before they were kept.
    genres: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))


class MyLibrary(TimestampMixin, Base):
    """Someone's own part of a server's library: the rule for what's in it
    (humpback.my_library.Rule), and how far radios may stray from it."""

    __tablename__ = "my_libraries"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    rule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # How many degrees outside it radios go (none: they keep to it).
    radio_degrees: Mapped[int | None] = mapped_column(SmallInteger)


class MyLibraryArtist(Base):
    """An artist in someone's own library, as its rule comes out (humpback.my_library), or
    one near enough for their radios."""

    __tablename__ = "my_library_artists"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id", "artist_item_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    artist_item_key: Mapped[int] = mapped_column(BigInteger)
    # 0: in the library. More: only radios go there, this many degrees outside it.
    beyond: Mapped[int] = mapped_column(SmallInteger, default=0)


class TrackAnalysis(Base):
    """What humpback-sonic (analyser/) worked out about a track's sound, copied from its results
    file by the worker (humpback.sonic_file): which audio the track is, its measurements
    and its likeliest styles. The numbers for comparing tracks stay out of the database."""

    __tablename__ = "track_analyses"
    __table_args__ = (PrimaryKeyConstraint("library_id", "item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    audio_id: Mapped[str] = mapped_column(Text, index=True)
    # {"loudness_lufs": -9.3, "key": "A minor", "aggressive": 0.71, ...}
    measures: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # [["Rock---Doom Metal", 0.62], ...], the likeliest first.
    styles: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # Its place on each dial, from -1 (the softest, the calmest of the library's tracks) to 1
    # (humpback.sonic_dials); none until the dial has been taught well enough.
    heavy: Mapped[float | None] = mapped_column(Float)
    energy: Mapped[float | None] = mapped_column(Float)
    # ...and on the server's own dials (SonicOwnDial), by their slugs: {"d3fa91c20": 0.42}.
    own: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Each dial along the track, a digit (0-9) for every ten seconds of it
    # (humpback.sonic_dials.draw): {"heavy": "0013468", "energy": "1124577"}.
    curves: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class SonicImport(Base):
    """The worker's last look at humpback-sonic's results file for a server: how much of the
    library it covers, or why it couldn't be read."""

    __tablename__ = "sonic_imports"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    imported_at: Mapped[dt.datetime]
    # The file's own date when it was read: nothing is read again until it changes.
    file_changed: Mapped[float | None]
    # The newest analysis in the file: when it goes up, every track's numbers are read again.
    analysis_version: Mapped[int] = mapped_column(default=0)
    # ...and the file's revision: raised when the analyser has put results right where they
    # stand (a style's name, a measure dropped), and they're all read again then too.
    revision: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    in_file: Mapped[int] = mapped_column(default=0)  # tracks analysed, whoever's they are
    unreadable: Mapped[int] = mapped_column(default=0)  # files the analyser couldn't read
    tracks: Mapped[int] = mapped_column(default=0)  # the library's tracks
    matched: Mapped[int] = mapped_column(default=0)  # ...of which analysed
    problem: Mapped[str | None] = mapped_column(Text)
    # How each dial stood when the tracks' places were last worked out
    # (humpback.sonic_dials): {"heavy": {"answers": 240, "tracks": 9000, ...}}.
    dials: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )


class PlexSonicTrack(Base):
    """A track as it was when Plex was asked what sounds like it (or named it as an answer):
    what's needed to find it again without Plex, whose keys mean nothing once it's gone
    (humpback.sonic_tracks)."""

    __tablename__ = "plex_sonic_tracks"
    __table_args__ = (UniqueConstraint("library_id", "item_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    mbid: Mapped[str | None] = mapped_column(String(64))
    file_path: Mapped[str | None] = mapped_column(Text)
    artist: Mapped[str | None] = mapped_column(Text)
    album: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    duration_ms: Mapped[int | None]
    # When its own neighbours were asked for (never, for a track that's only an answer).
    asked_at: Mapped[dt.datetime | None]


class PlexTrackNeighbour(Base):
    """A track Plex's sonic analysis says sounds like another: the nearest first (`position`),
    with Plex's distance when it gives one."""

    __tablename__ = "plex_track_neighbours"
    __table_args__ = (PrimaryKeyConstraint("track_id", "neighbour_id"),)

    track_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("plex_sonic_tracks.id", ondelete="CASCADE")
    )
    neighbour_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("plex_sonic_tracks.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(SmallInteger)
    distance: Mapped[float | None] = mapped_column(Float)


class PlexTrackHarvest(Base):
    """An artist whose tracks' neighbours have been taken from Plex: how many tracks they had
    then, how many were asked about, and how many different neighbours came back."""

    __tablename__ = "plex_track_harvests"
    __table_args__ = (PrimaryKeyConstraint("library_id", "artist_item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    artist_item_key: Mapped[int] = mapped_column(BigInteger)
    tracks: Mapped[int]
    asked: Mapped[int]
    neighbours: Mapped[int]
    harvested_at: Mapped[dt.datetime]


class SonicFollowRound(Base):
    """A "which follows better?" round (humpback.sonic_rounds): a track and two that could
    come next, one that Plex's analysis picked and one that ours did, shown in an order the
    listener can't tell them by. Unanswered until `choice` is set."""

    __tablename__ = "sonic_follow_rounds"
    __table_args__ = (Index("ix_sonic_follow_rounds_user", "user_id", "library_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))  # which of our sets of numbers picked
    item_key: Mapped[int] = mapped_column(BigInteger)
    plex_key: Mapped[int] = mapped_column(BigInteger)
    ours_key: Mapped[int] = mapped_column(BigInteger)
    plex_first: Mapped[bool]
    genres: Mapped[list[Any]] = mapped_column(JSONB, default=list)  # the first track's artist's
    choice: Mapped[str | None] = mapped_column(String(16))  # plex | ours | both | neither
    # Flagged by the listener as an odd pick, whatever they answered.
    plex_odd: Mapped[bool] = mapped_column(default=False, server_default="false")
    ours_odd: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class TrackInstrument(Base):
    """An instrument heard in a track (humpback.sonic_instruments): in what share of it,
    how clearly at its clearest, and where. Kept by the audio, as the analysis is; only
    tracks where it's heard at all have a row."""

    __tablename__ = "track_instruments"
    __table_args__ = (
        PrimaryKeyConstraint("library_id", "audio_id", "name"),
        Index("ix_track_instruments_name", "library_id", "name", "share"),
    )

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    audio_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)  # as the analyser names it: "Hammond organ"
    share: Mapped[float] = mapped_column(Float)  # of the track's ten-second stretches, 0-1
    peak: Mapped[float] = mapped_column(Float)  # how far above the usual, at its clearest
    along: Mapped[str] = mapped_column(Text)  # a digit (0-9) for every ten seconds


class SonicOwnDial(Base):
    """A dial the server's owner made up: two ends with names of their own ("dark" to
    "bright"), taught by the same rounds as soft-to-heavy and calm-to-energetic
    (SonicHeavierRound, by its slug), and optionally started off from a few artists that
    stand for each end. See humpback.sonic_own."""

    __tablename__ = "sonic_own_dials"
    __table_args__ = (UniqueConstraint("library_id", "slug"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # What the rounds, the places and the rules know it by (it fits a round's `dial`).
    slug: Mapped[str] = mapped_column(String(16))
    low: Mapped[str] = mapped_column(Text)  # the name of each end: "Dark"
    high: Mapped[str] = mapped_column(Text)  # "Bright"
    # The artists that stand for each end (Plex's keys, for showing), and the tracks of
    # theirs it starts from (by the audio itself).
    low_artists: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    high_artists: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    low_examples: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    high_examples: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # How it stood when the tracks' places were last worked out (humpback.sonic_dials).
    state: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class SonicHearRound(Base):
    """A round that checks what the analysis hears: ten seconds of a track, an instrument,
    and whether the listener heard it there (humpback.sonic_hear). Kept by the audio and
    the stretch, which outlive Plex's keys, with what the analysis said of that stretch at
    the time."""

    __tablename__ = "sonic_hear_rounds"
    __table_args__ = (Index("ix_sonic_hear_rounds_user", "user_id", "library_id", "name"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)  # the instrument, as the analyser names it
    item_key: Mapped[int] = mapped_column(BigInteger)
    audio_id: Mapped[str] = mapped_column(Text)
    at: Mapped[int]  # which ten seconds of the track, from 0
    guess: Mapped[int] = mapped_column(SmallInteger)  # how clearly it heard it there, 0-9
    heard: Mapped[bool | None] = mapped_column()  # the listener's answer
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class SonicHeavierRound(Base):
    """A round that teaches a dial: two tracks, and which one the listener called heavier
    (the soft-to-heavy dial) or more energetic (calm to energetic). The answers are kept by
    the audio itself as well, which outlives Plex's keys."""

    __tablename__ = "sonic_heavier_rounds"
    __table_args__ = (Index("ix_sonic_heavier_rounds_user", "user_id", "library_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    a_key: Mapped[int] = mapped_column(BigInteger)
    b_key: Mapped[int] = mapped_column(BigInteger)
    a_audio: Mapped[str] = mapped_column(Text)
    b_audio: Mapped[str] = mapped_column(Text)
    choice: Mapped[str | None] = mapped_column(String(16))  # a | b | same
    dial: Mapped[str] = mapped_column(String(16), default="heavy", server_default="heavy")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
