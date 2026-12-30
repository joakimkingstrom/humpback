"""Music files: what's in the music folder, scans, lyrics, fingerprints, tag edits and their
undo."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base


class MusicFolder(Base):
    """A music folder of the library of Humpback's own (it can have several), with what's
    allowed in it. `path` is absolute, as the worker sees it; its files' paths are under it.
    (A Plex server has no rows here: its one folder is the mapping on its own row.)"""

    __tablename__ = "music_folders"
    __table_args__ = (UniqueConstraint("library_id", "path"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(255))
    # Which folder's file is kept when two are the same track: the lowest first.
    position: Mapped[int] = mapped_column(default=0, server_default="0")
    # Read again on the library's schedule (off: only when asked).
    scan_auto: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Changed folders in it are scanned within a minute (humpback.tags.look).
    quick_auto: Mapped[bool] = mapped_column(default=False, server_default="false")
    # The automatic actions for new albums run for what's new in it.
    new_music: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Its files may be changed (tags, names, places, pictures beside them).
    tag_editing: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Files that arrive in it get their MusicBrainz release's tags (humpback.tags.arrivals).
    tag_arrivals: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class MusicDir(Base):
    """A folder inside a music folder ('' is the music folder itself), with its date as it
    was when its files were last read and found as the library has them. A folder's date
    changes when something is added to it, taken out or renamed, so a look at the folders
    alone (humpback.tags.look) tells which to read."""

    __tablename__ = "music_dirs"

    folder_id: Mapped[int] = mapped_column(
        ForeignKey("music_folders.id", ondelete="CASCADE"), primary_key=True
    )
    path: Mapped[str] = mapped_column(Text, primary_key=True)
    mtime: Mapped[float] = mapped_column(Float)


class TagArrival(Base):
    """A music file that arrived in a folder whose arrivals are tagged (humpback.tags.arrivals):
    waiting for its folder to settle, then tagged, or left for someone to check."""

    __tablename__ = "tag_arrivals"
    __table_args__ = (
        UniqueConstraint("folder_id", "path"),
        Index("ix_tag_arrivals_state", "library_id", "state"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    folder_id: Mapped[int] = mapped_column(ForeignKey("music_folders.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(Text)  # relative to the folder
    found_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # waiting | tagged (its edit is queued) | check (not a clear match) | done (checked)
    # | left (its album had been played or rated: left as it is)
    state: Mapped[str] = mapped_column(String(8), default="waiting")
    # Its album, once the library has it, and the release found for it (if any).
    album_key: Mapped[int | None] = mapped_column(BigInteger)
    release_id: Mapped[str | None] = mapped_column(String(36))
    source: Mapped[str | None] = mapped_column(String(8))  # lidarr | tags | sound | search
    note: Mapped[str | None] = mapped_column(Text)  # why it's left to check (or as it is)
    change_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("tag_change_sets.id", ondelete="SET NULL")
    )
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class QualityUpgrade(Base):
    """A better copy of an album chosen for Lidarr to download (humpback.better_copy): kept
    until it's in place, so the worker can put it there when Lidarr's quality profile won't."""

    __tablename__ = "quality_upgrades"
    __table_args__ = (Index("ix_quality_upgrades_state", "state"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    album_key: Mapped[int] = mapped_column(BigInteger)
    lidarr_album_id: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(Text)  # the release's
    quality: Mapped[str | None] = mapped_column(String(40))
    # waiting (on its way) | importing (Lidarr told to put it in place) | done | failed
    state: Mapped[str] = mapped_column(String(10), default="waiting")
    note: Mapped[str | None] = mapped_column(Text)  # what happened, said to the admin
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class MediaFile(Base):
    """A music file in the mounted music folder, with its tags (read by the worker).

    `path` is relative to the server's mapped folder (local_path_prefix). Files are re-read
    only when their size or modification time changes.
    """

    __tablename__ = "media_files"
    __table_args__ = (
        UniqueConstraint("library_id", "folder_id", "path", postgresql_nulls_not_distinct=True),
        Index("ix_media_files_track", "library_id", "item_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The music folder it's in (a library of our own; None: a Plex server's one mapped folder).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="CASCADE")
    )
    path: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[float]
    format: Mapped[str | None] = mapped_column(String(16))
    duration_ms: Mapped[int | None]
    # How the sound is stored, as the file says: {"codec": "flac", "sample_rate": 96000,
    # "bits": 24, "bitrate": 2890 (kbps), "channels": 2} (see tags/read.py).
    audio: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Normalised tags: {"title": "...", "artist": "...", "genre": ["..."], ...}.
    tags: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Every tag in it, for the tag editor (tags/native.py): {"family": "id3", "known":
    # {field: [values]}, "other": {its own key: [values]}}. None: not read so yet.
    all_tags: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    has_cover: Mapped[bool] = mapped_column(default=False)
    # The tag reader's version when the file was read (older: re-read on the next scan).
    reader: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
    # The embedded front cover: {"sha1", "mime", "bytes", "width", "height"}.
    cover: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Identified by sound: {"key": "size:mtime", "fingerprint", "duration", "results": [...],
    # "error", "at"} (AcoustID's matches, condensed; see tags/identify.py).
    identity: Mapped[dict[str, Any] | None]
    # The Plex track this file is (matched by its path), if any.
    item_key: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(Text)
    # Its error was looked at and ignored (Folders → the files that couldn't be scanned): not
    # counted any more, until the file changes and is read again.
    error_ignored: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Lyrics in its tags, and the best it has anywhere (a .lrc, .txt or .lyricsfile.yaml next
    # to it too): word | synced | plain | instrumental, None: none (see tags/lyrics_kinds.py).
    embedded_lyrics: Mapped[str | None] = mapped_column(String(12))
    lyrics: Mapped[str | None] = mapped_column(String(12))
    # The lyrics files next to it as the scan last read them: {path: [size, mtime, kind]}.
    # One that hasn't changed isn't opened again.
    lyrics_seen: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class NfoFile(Base):
    """A Kodi-style artist.nfo or album.nfo in the music folder, with the fields read from it
    (worker scans). `path` is relative to the mapped folder; its folder says what it's about."""

    __tablename__ = "nfo_files"
    __table_args__ = (
        UniqueConstraint("library_id", "folder_id", "path", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The music folder it's in (a library of our own; None: a Plex server's one mapped folder).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="CASCADE")
    )
    path: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))  # artist | album
    size: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[float]
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class FolderImage(Base):
    """A cover.jpg / folder.jpg / front.jpg / album.jpg or artist.jpg in the music folder
    (worker scans), described like embedded covers."""

    __tablename__ = "folder_images"
    __table_args__ = (
        UniqueConstraint("library_id", "folder_id", "path", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The music folder it's in (a library of our own; None: a Plex server's one mapped folder).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="CASCADE")
    )
    path: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))  # cover | artist
    size: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[float]
    sha1: Mapped[str | None] = mapped_column(String(40))
    width: Mapped[int | None]
    height: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)


class FolderVideo(Base):
    """A video cover in the music folder (cover.mp4, animated.webm...), kept as a copy under
    DATA_DIR/video-covers by the worker (the web app never reads the music folder)."""

    __tablename__ = "folder_videos"
    __table_args__ = (
        UniqueConstraint("library_id", "folder_id", "path", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The music folder it's in (a library of our own; None: a Plex server's one mapped folder).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="CASCADE")
    )
    path: Mapped[str] = mapped_column(Text)  # relative to the mapped folder
    size: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[float]
    # The copy's file name under DATA_DIR/video-covers/<server>; None: not copied (too big).
    stored: Mapped[str | None] = mapped_column(String(80))
    error: Mapped[str | None] = mapped_column(Text)


class FileScan(Base):
    """A worker job over a server's music folder: a scan, or identifying files by sound."""

    __tablename__ = "file_scans"
    __table_args__ = (Index("ix_file_scans_server", "library_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(
        String(8), default="scan", server_default="scan"
    )  # | quick | identify | rename | lyrics | dupes
    # A scan of one music folder (None: of them all, or of a Plex server's one).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="SET NULL")
    )
    # What an identify job covers: {"file_ids": [...], "again": bool}.
    params: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(
        String(16), default="queued"
    )  # queued|running|succeeded|failed
    progress: Mapped[dict[str, Any]] = mapped_column(default=dict)
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[dt.datetime | None]
    finished_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # Asked to stop from the app: "stop" (keep what's done) or "cancel" (also take it back,
    # where that's possible). The job checks between items.
    stop_requested: Mapped[str | None] = mapped_column(String(8))


class TrackLyrics(Base):
    """Lyrics found for a music file (LRCLIB, looked up by the worker), and the lyrics the file
    already had when it was looked at: a `.lrc` or `.txt` next to it, or in its tags."""

    __tablename__ = "track_lyrics"
    __table_args__ = (Index("ix_track_lyrics_server", "library_id"),)

    media_file_id: Mapped[int] = mapped_column(
        ForeignKey("media_files.id", ondelete="CASCADE"), primary_key=True
    )
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # synced | plain | instrumental | none (not found) | untagged (no artist or title) | error
    status: Mapped[str] = mapped_column(String(16))
    synced: Mapped[str | None] = mapped_column(Text)  # LRC, with [mm:ss.xx] times
    plain: Mapped[str | None] = mapped_column(Text)
    # LRCLIB's Lyricsfile (YAML), and whether it times each word.
    lyricsfile: Mapped[str | None] = mapped_column(Text)
    word_synced: Mapped[bool] = mapped_column(default=False, server_default="false")
    lrclib_id: Mapped[int | None] = mapped_column(BigInteger)
    # Who found them, when it wasn't LRCLIB: a plugin ("plugin:<id>").
    source: Mapped[str | None] = mapped_column(String(48))
    existing_lrc: Mapped[str | None] = mapped_column(Text)
    existing_txt: Mapped[str | None] = mapped_column(Text)
    existing_lyricsfile: Mapped[str | None] = mapped_column(Text)
    existing_embedded: Mapped[str | None] = mapped_column(Text)
    # Whether lyrics can be written into this file's tags (MP3, FLAC, Ogg, MP4 / M4A).
    embeddable: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None] = mapped_column(Text)
    looked_up_at: Mapped[dt.datetime]


class FileFingerprint(Base):
    """A music file's raw Chromaprint fingerprint (first two minutes), to find files that are
    the same recording. `file_key` is the file's size and modification time when it was made:
    a changed file is fingerprinted again. Numbers are stored signed (Postgres integers)."""

    __tablename__ = "file_fingerprints"

    media_file_id: Mapped[int] = mapped_column(
        ForeignKey("media_files.id", ondelete="CASCADE"), primary_key=True
    )
    file_key: Mapped[str] = mapped_column(String(64))
    values: Mapped[list[int]] = mapped_column(ARRAY(Integer))


class SkippedAlbum(Base):
    """An album someone looked up on MusicBrainz in Tag editing and skipped: hidden from the
    list for a while (their choice), so the next batch is albums not yet looked at."""

    __tablename__ = "skipped_albums"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id", "item_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    skipped_at: Mapped[dt.datetime]


class TagChangeSet(Base):
    """One edit of music files' tags (a user's edit, or an undo of earlier changes), applied
    by the worker. Its changes are recorded before anything is written."""

    __tablename__ = "tag_change_sets"
    __table_args__ = (Index("ix_tag_change_sets_server", "library_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(8), default="edit")  # edit | undo
    description: Mapped[str] = mapped_column(Text)
    # queued | running | applied | partial (some skipped or failed) | failed
    status: Mapped[str] = mapped_column(String(16), default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    applied_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # Asked to stop from the app: "stop" (keep what's done) or "cancel" (also take it back,
    # where that's possible). The job checks between items.
    stop_requested: Mapped[str | None] = mapped_column(String(8))


class TagChange(Base):
    """One field of one file: what it was, what it becomes. `old_value` is also what the
    file must still hold when the worker writes (otherwise it's a conflict, not written)."""

    __tablename__ = "tag_changes"
    __table_args__ = (
        Index("ix_tag_changes_set", "change_set_id"),
        Index("ix_tag_changes_file", "media_file_id"),
        Index("ix_tag_changes_undoes", "undoes_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    change_set_id: Mapped[int] = mapped_column(ForeignKey("tag_change_sets.id", ondelete="CASCADE"))
    media_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_files.id", ondelete="SET NULL")
    )
    path: Mapped[str] = mapped_column(Text)  # the file at the time (relative)
    # The music folder that path is under (None: a Plex server's one mapped folder, or a
    # folder that's been taken out of the library since).
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("music_folders.id", ondelete="SET NULL")
    )
    item_key: Mapped[int | None] = mapped_column(BigInteger)  # its Plex track
    field: Mapped[str] = mapped_column(String(260))  # "other:KEY" for any other tag
    old_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    new_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    # pending | applied | conflict (the file changed since) | failed
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    # For an undo: the change it puts back.
    undoes_id: Mapped[int | None] = mapped_column(ForeignKey("tag_changes.id", ondelete="SET NULL"))


class TagSnapshot(Base):
    """A file's tags the first time Humpback changed them (what was there before)."""

    __tablename__ = "tag_snapshots"

    media_file_id: Mapped[int] = mapped_column(
        ForeignKey("media_files.id", ondelete="CASCADE"), primary_key=True
    )
    path: Mapped[str] = mapped_column(Text)
    tags: Mapped[dict[str, Any]] = mapped_column(default=dict)
    taken_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
