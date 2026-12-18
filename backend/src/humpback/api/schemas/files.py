"""Music files: scanning, the tag editor and its undo, duplicates, lyrics, MusicBrainz,
identifying unknown files, renames, covers in files and folders, albums with issues."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field, field_validator


class FileScanOut(BaseModel):
    id: int
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class FilesSummaryOut(BaseModel):
    mapped: bool = Field(description="The music folder is mapped (Settings → Library).")
    tag_editing: bool = Field(default=False, description="Tags may be edited (owner's choice).")
    files: int
    matched: int = Field(description="Files that are a Plex track.")
    errors: int = Field(description="Files whose tags couldn't be read (not those ignored).")
    active: FileScanOut | None
    last: FileScanOut | None


class FileErrorOut(BaseModel):
    """A file that couldn't be scanned, and why."""

    id: int
    folder: str | None = Field(description="The music folder's name.")
    path: str = Field(description="The file, within its music folder.")
    error: str


class FileErrorsOut(BaseModel):
    count: int = Field(description="Every one not ignored (`files` holds the first 200).")
    files: list[FileErrorOut]


class FileErrorsIgnoreIn(BaseModel):
    """Files to stop counting as not scanned, until they change: these, or every one."""

    ids: list[int] | None = Field(default=None, max_length=1000, description="None: all.")


class TrackFileOut(BaseModel):
    item_key: int
    file_id: int | None = Field(default=None, description="The music file, for edits.")
    disc: int | None
    number: int | None
    plex: dict[str, Any] = Field(description="Plex's values, in the same fields as `tags`.")
    file: str | None = Field(description="The file, relative to the music folder.")
    format: str | None
    duration_ms: int | None
    has_cover: bool
    tags: dict[str, Any]
    error: str | None
    differences: list[str] = Field(description="Fields where the file and Plex disagree.")


class AlbumFilesOut(BaseModel):
    scanned: bool = Field(description="The music folder has been scanned.")
    read_only: bool = Field(
        default=False,
        description="Some of its files are in a music folder whose files aren't to be changed.",
    )
    tracks: list[TrackFileOut]


TagValue = str | list[str] | None


class TagEditChange(BaseModel):
    file_id: int
    field: str = Field(
        max_length=260,
        description="A field the tag editor knows (title, artist, mood, isrc...), or any other "
        "tag by the file's own key: other:KEY.",
    )
    value: TagValue = Field(
        description="New value; a list for genre and other tags; null removes the tag."
    )

    @field_validator("field")
    @classmethod
    def _known(cls, field: str) -> str:
        from humpback.tags.write import editable

        if not editable(field):
            raise ValueError(f"{field} isn't a tag that can be edited.")
        return field


class TagEditIn(BaseModel):
    description: str | None = Field(default=None, max_length=200)
    changes: list[TagEditChange] = Field(min_length=1, max_length=5000)


class TagChangeOut(BaseModel):
    id: int
    file_id: int | None
    path: str
    item_key: int | None
    field: str
    old_value: TagValue
    new_value: TagValue
    status: Literal["pending", "applied", "conflict", "failed"]
    error: str | None
    undoes_id: int | None
    undone: bool = Field(description="An applied undo put this change back.")


class DupeFileOut(BaseModel):
    file_id: int
    path: str
    format: str | None
    size: int
    duration_ms: int | None
    kbps: int | None = Field(description="Average bitrate.")
    item_key: int | None = Field(description="The Plex track, if Plex has it.")
    title: str | None
    artist: str | None
    album: str | None
    sidecars: list[str] = Field(description="Lyrics files next to it (moved with it).")
    keep: bool = Field(description="The suggested copy to keep.")
    cutoff_hz: int | None = Field(
        default=None,
        description="How high its frequencies reach, from our own analysis (none when it "
        "hasn't measured the file).",
    )
    notes: list[Literal["lossy_source", "less_dynamic", "clipped"]] = Field(
        default_factory=list,
        description="What's wrong with it by its sound: lossless but nothing up high (may be "
        "made from a lossy file), less dynamic than another copy, clipped.",
    )


class DupeGroupOut(BaseModel):
    confirmed: bool = Field(description="Compared by sound: they're the same recording.")
    similarity: float | None = Field(description="How alike the least alike pair sounds (0-1).")
    files: list[DupeFileOut]
    by_sound: bool = Field(
        default=False, description="The copy to keep was chosen by what the copies sound like, too."
    )


class AlbumSoundOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    year: int | None
    tracks: int = Field(description="How many of its tracks have been measured.")
    cutoff_hz: int = Field(description="The highest any of its tracks reaches.")
    clipped_share: float = Field(description="How much of it is clipped, on average (0-1).")


class SoundQualityOut(BaseModel):
    """Albums that don't sound as good as their format says, by our own analysis."""

    tracks: int = Field(description="Tracks measured so far, of the whole library.")
    lossy: list[AlbumSoundOut] = Field(
        description="Lossless albums that may have been made from lossy files: no track "
        "reaches past where lossy files stop, and all stop at about the same height. The "
        "lowest reaching first."
    )
    clipped: list[AlbumSoundOut] = Field(
        description="Albums mastered so loud that the peaks are cut off, the most clipped first."
    )


class DuplicatesOut(BaseModel):
    job: FileScanOut
    groups: list[DupeGroupOut]
    total_groups: int
    files: int = Field(description="Files checked.")
    fingerprint_error: str | None = Field(description="Why files couldn't be compared by sound.")
    applied_set_id: int | None


class DuplicatesApplyIn(BaseModel):
    remove: list[int] = Field(min_length=1, max_length=5000, description="Files to take out.")


class LyricsApplyIn(BaseModel):
    sidecar: bool = Field(default=True, description="A .lrc (synced) or .txt next to each song.")
    lyricsfile: bool = Field(default=False, description="A .lyricsfile.yaml next to each song.")
    embedded: bool = Field(default=False, description="The plain lyrics in each song's tags.")
    overwrite: bool = Field(default=False, description="Replace lyrics the files already have.")


class LyricsLookupIn(BaseModel):
    albums: list[int] = Field(
        default_factory=list, max_length=1000, description="These albums; none: the library."
    )
    mode: Literal["new", "missing", "unsynced", "all"] | None = Field(
        default=None,
        description="new: songs not looked up before; missing: songs without lyrics; "
        "unsynced: songs without synced lyrics; all: every song. Left out: from `again`.",
    )
    again: bool = Field(default=False, description="Old form of mode=all (False: mode=new).")
    write: LyricsApplyIn | None = Field(
        default=None,
        description="Write lyrics as they're found (one edit), instead of after the lookup.",
    )


class LyricsSampleOut(BaseModel):
    path: str
    status: str
    lrc: bool = Field(description="A .lrc (synced lyrics) is written next to it.")
    txt: bool = Field(description="A .txt (plain lyrics) is written next to it.")
    lyricsfile: bool = Field(description="A .lyricsfile.yaml is written next to it.")
    word_synced: bool = Field(description="The lyrics found time each word.")
    lyrics: bool = Field(description="The lyrics are written into its tags.")
    had_lyrics: bool = Field(description="It had lyrics already (replaced when overwriting).")
    preview: str | None = Field(description="The start of the lyrics.")


class LyricsPlanOut(BaseModel):
    job: FileScanOut
    files: int = Field(description="Files the job covers.")
    looked_up: int
    synced: int
    word_synced: int = Field(description="Of the synced ones, those timed word by word.")
    plain: int = Field(description="Found without times.")
    instrumental: int
    none: int = Field(description="LRCLIB has nothing for them.")
    untagged: int = Field(description="No artist or title to look up.")
    errors: int
    had_lyrics: int = Field(description="Files that already had lyrics somewhere.")
    lrc: int = Field(description=".lrc files that writing would make or replace.")
    txt: int
    lyricsfile: int = Field(description=".lyricsfile.yaml files writing would make or replace.")
    lyrics: int = Field(description="Files whose tags would get lyrics.")
    songs: int = Field(description="Files that writing would change.")
    sample: list[LyricsSampleOut] = Field(description="The first 100 of them.")
    applied_set_id: int | None


class LyricsStopIn(BaseModel):
    cancel: bool = Field(
        default=False, description="Throw away the lyrics it found (else they're kept)."
    )
    undo: bool = Field(
        default=True, description="When cancelling: take out the lyrics it wrote too."
    )


class LyricsCoverageOut(BaseModel):
    files: int = Field(description="Music files in the folder.")
    word: int = Field(description="With lyrics timed word by word.")
    synced: int = Field(description="With lyrics timed line by line.")
    plain: int = Field(description="With lyrics without times.")
    instrumental: int = Field(description="Marked as instrumental (a Lyricsfile says so).")
    none: int = Field(description="Without lyrics.")
    unchecked: int = Field(description="Not looked at since lyrics were counted (scan again).")


class TagChangeSetOut(BaseModel):
    id: int
    kind: Literal["edit", "undo"]
    description: str
    status: Literal["queued", "running", "applied", "partial", "failed"]
    error: str | None
    user: str | None
    created_at: dt.datetime
    applied_at: dt.datetime | None
    total: int = Field(default=0, description="All its changes.")
    counts: dict[str, int] = Field(
        default_factory=dict, description="Changes per status (pending, applied, ...)."
    )
    undoable: int = Field(default=0, description="Written changes not undone yet.")
    changes: list[TagChangeOut] = Field(description="The first 200 (big edits are listed in part).")
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class TagUndoIn(BaseModel):
    change_ids: list[int] = Field(default_factory=list, max_length=5000)
    set_id: int | None = Field(default=None, description="Undo all of an edit (any size).")


class TagsPreviewSample(BaseModel):
    path: str
    field: str
    old_unknown: bool = Field(
        default=False, description="The file was scanned before this field was read."
    )
    old_value: TagValue
    new_value: TagValue


class TagsPreviewOut(BaseModel):
    files: int = Field(description="Files that would change.")
    changes: int
    by_field: dict[str, int]
    samples: list[TagsPreviewSample] = Field(description="The first 100 changes.")


MbField = Literal[
    "title", "artist", "album", "albumartist", "tracknumber", "discnumber", "date",
    "originaldate", "genre", "releasecountry", "musicbrainz_trackid", "musicbrainz_releasetrackid",
    "musicbrainz_albumid", "musicbrainz_artistid", "musicbrainz_albumartistid",
    "musicbrainz_releasegroupid",
]  # fmt: skip


class MbReleaseSummary(BaseModel):
    id: str
    score: int = Field(description="MusicBrainz's search score (0-100).")
    title: str
    artist: str
    date: str | None
    country: str | None
    formats: str = Field(description="The media: CD, two CDs, Digital Media...")
    track_count: int
    label: str | None
    catalog_number: str | None
    type: str | None = Field(description='"Album", "Album + Live"...')
    status: str | None
    disambiguation: str | None
    barcode: str | None


class MbTrackOut(BaseModel):
    id: str
    disc: int
    position: int
    title: str
    artist: str
    length_ms: int | None


class MbApplyIn(BaseModel):
    release_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    mapping: dict[int, str | None] | None = Field(
        default=None,
        description="File id -> release track id (None: leave the file alone). "
        "Left out: matched automatically.",
    )
    fields: list[MbField] = Field(default_factory=lambda: list(get_args(MbField)), min_length=1)


class MbFieldChange(BaseModel):
    field: str
    old_unknown: bool = Field(
        default=False, description="The file was scanned before this field was read."
    )
    old_value: TagValue
    new_value: TagValue


class MbFileOut(BaseModel):
    file_id: int
    path: str
    disc: int | None
    track: int | None
    title: str | None
    duration_ms: int | None
    track_id: str | None = Field(description="The release track it's matched to.")
    changes: list[MbFieldChange]


class MbPreviewOut(BaseModel):
    release: MbReleaseSummary
    tracks: list[MbTrackOut]
    files: list[MbFileOut]
    changes: int


class MbCompareIn(BaseModel):
    release_id: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f-]{36}$",
        description="The release to compare with (left out: the likeliest).",
    )


class MbCompareFileOut(BaseModel):
    file_id: int
    item_key: int | None
    track_id: str | None = Field(description="The release track it's matched to (None: none).")
    values: dict[str, TagValue] = Field(
        description="What MusicBrainz says, as it would be written, where the file differs."
    )
    same: list[str] = Field(description="The fields where the file says what MusicBrainz does.")


class MbCompareOut(BaseModel):
    """Every tag MusicBrainz has for an album's files, compared (the info panel's Tags tab)."""

    release: MbReleaseSummary | None = Field(description="None: MusicBrainz has none that fits.")
    source: Literal["tags", "sound", "search"] | None = Field(
        description="How it was found (None: it was picked)."
    )
    note: str | None = Field(description="Why it isn't a clear match.")
    files: list[MbCompareFileOut]


UnknownKind = Literal["missing", "unmatched", "no_mbid"]


class IdentifyIn(BaseModel):
    kind: UnknownKind | None = Field(default=None, description="Every file of this kind...")
    file_ids: list[int] = Field(default_factory=list, max_length=5000, description="...or these.")
    album_key: int | None = Field(default=None, description="...or an album's files.")
    again: bool = Field(default=False, description="Look up files identified before again.")


class IdentifyStatusOut(BaseModel):
    configured: bool = Field(description="An AcoustID key is set.")
    active: FileScanOut | None
    last: FileScanOut | None


class IdentityRelease(BaseModel):
    id: str
    title: str
    artist: str
    date: str | None
    country: str | None
    format: str | None
    disc: int
    discs: int
    track_count: int
    position: int
    track_id: str | None


class IdentityRecording(BaseModel):
    id: str
    title: str
    artist: str
    duration: int | None = Field(description="Seconds.")
    releases: list[IdentityRelease]

    @field_validator("duration", mode="before")
    @classmethod
    def _whole_seconds(cls, value: object) -> object:
        """AcoustID gives some lengths with a fraction (133.426); results kept from before
        rounding was added still have them."""
        return round(value) if isinstance(value, float) else value


class IdentityResult(BaseModel):
    acoustid: str | None
    score: float = Field(description="How alike it sounds, 0-1.")
    recordings: list[IdentityRecording]


class IdentityChoice(BaseModel):
    file_id: int
    recording_id: str
    track_id: str | None = Field(default=None, description="A release track; none: song only.")


class UnknownFileOut(BaseModel):
    file_id: int
    path: str
    in_plex: bool
    duration_ms: int | None
    tags: dict[str, Any]
    status: Literal["new", "identified", "no_match", "error"]
    error: str | None
    results: list[IdentityResult]
    suggestion: IdentityChoice | None


class UnknownFolder(BaseModel):
    folder: str = Field(description="Relative to the music folder; '' for files right in it.")
    files: int
    music_folder: int | None = Field(
        default=None, description="Which music folder it's in (None: a Plex server's one)."
    )
    music_folder_name: str | None = Field(
        default=None, description="That music folder's name, where the library has several."
    )


class UnknownFilesOut(BaseModel):
    total: int
    folders: list[UnknownFolder] = Field(
        default_factory=list, description="The folders the files are in, by path, with how many."
    )
    files: list[UnknownFileOut] = Field(
        description="The first 200 (in the folder asked for, when one was)."
    )


class IdentifyApplyIn(BaseModel):
    choices: list[IdentityChoice] = Field(min_length=1, max_length=5000)
    fields: list[MbField] = Field(default_factory=lambda: list(get_args(MbField)), min_length=1)


class IdentifyFileChanges(BaseModel):
    file_id: int
    path: str
    changes: list[MbFieldChange]


class IdentifyPreviewOut(BaseModel):
    files: list[IdentifyFileChanges]
    changes: int


class RenameIn(BaseModel):
    scope: Literal["album", "artist"]
    key: int
    template: str = Field(min_length=1, max_length=300)


class RenameMove(BaseModel):
    kind: Literal["song", "sidecar", "folder"] = Field(
        description="A song, a file named like a song (lyrics), or a folder's other files."
    )
    source: str
    target: str


class RenameSkip(BaseModel):
    path: str
    target: str | None
    reason: str


class RenamePlanOut(BaseModel):
    job: FileScanOut
    template: str | None
    songs: int = Field(description="Songs the template was applied to.")
    unchanged: int = Field(description="Songs already where the template puts them.")
    moves: list[RenameMove]
    skipped: list[RenameSkip]
    applied_set_id: int | None = Field(description="The edit that made these moves, once made.")


class NfoOut(BaseModel):
    path: str
    kind: Literal["artist", "album"]
    data: dict[str, Any] = Field(
        description="album: title, artist, year, release_date, label, type, review, "
        "musicbrainz_albumid, musicbrainz_releasegroupid, genres, styles, moods, themes. "
        "artist: name, sort_name, type, gender, disambiguation, born, died, years_active, "
        "biography, musicbrainz_artistid, genres, styles, moods, themes."
    )
    error: str | None
    file_release_ids: list[str] = Field(
        default_factory=list, description="Album: the MusicBrainz release IDs in its files."
    )
    plex_mbid: str | None = Field(default=None, description="Artist: Plex's MusicBrainz ID.")


class FolderImageOut(BaseModel):
    path: str
    kind: Literal["cover", "artist"]
    sha1: str | None
    width: int | None
    height: int | None
    size: int
    error: str | None


class EmbeddedCoverOut(BaseModel):
    sha1: str
    mime: str
    bytes: int
    width: int | None
    height: int | None
    files: int = Field(description="Songs with this cover.")
    oversized: bool = Field(description="Bigger than players cope with well.")


class AlbumArtworkOut(BaseModel):
    songs: int = Field(description="The album's songs with a file.")
    without_cover: int
    covers: list[EmbeddedCoverOut] = Field(description="Embedded covers, most songs first.")
    folder_images: list[FolderImageOut]
    folder: str | None = Field(description="The album's folder (where cover.jpg goes).")
    plex_poster: bool


class EmbedCoverIn(BaseModel):
    source: Literal["folder", "plex"]
    path: str | None = Field(default=None, description="The folder image (source folder).")
    max_px: int = Field(default=1000, ge=300, le=3000)


class FolderCoverIn(BaseModel):
    source: Literal["embedded", "plex"]
    sha1: str | None = Field(default=None, description="Which embedded cover (source embedded).")
    name: Literal["cover.jpg", "folder.jpg"] = "cover.jpg"


class ArtworkSummaryOut(BaseModel):
    songs: int
    without_cover: int
    oversized: int = Field(description="Embedded covers bigger than album covers are kept at.")
    oversized_px: int | None = Field(
        default=None, description="The size over which one counts (None: none does)."
    )
    folders_without_cover: int = Field(description="Folders with songs and no cover image.")


class ShrinkCoversIn(BaseModel):
    max_px: int = Field(default=1000, ge=300, le=3000)


class TagSettingsIn(BaseModel):
    tag_editing: bool


class AlbumIssues(BaseModel):
    """An album with scanned files, and how many of them need a look, per kind."""

    item_key: int
    title: str
    year: int | None
    thumb: str | None
    artist_item_key: int | None
    artist_title: str | None
    files: int
    differs: int = Field(description="Files whose tags differ from Plex's metadata.")
    differing_fields: list[str] = Field(description="Which fields differ, in any file.")
    no_mbid: int = Field(description="Files without a MusicBrainz release ID.")
    missing: int = Field(description="Files without a title, artist, album or track number.")
    errors: int = Field(description="Files whose tags couldn't be read.")
    skipped_at: dt.datetime | None = Field(
        default=None, description="When you last skipped it in a MusicBrainz lookup."
    )


class AlbumIssuesPage(BaseModel):
    items: list[AlbumIssues]
    total: int
    offset: int
    limit: int
    albums: int = Field(description="Albums with scanned files.")
    counts: dict[str, int] = Field(description="Albums with each kind of issue (and any).")
    not_in_plex: int = Field(description="Readable files that aren't a Plex track.")
    skipped_hidden: int = Field(
        default=0, description="Albums with this filter left out as skipped lately."
    )


class MbBestOut(BaseModel):
    """MusicBrainz's most likely release for an album's files."""

    release: MbReleaseSummary | None
    source: Literal["tags", "sound", "search"] | None = Field(
        description="Found by the release ID in the files, by sound, or by searching."
    )
    files: int
    matched: int = Field(description="Files matched to one of the release's tracks.")
    changes: int = Field(description="Tags that writing it would change.")
    clear: bool = Field(description="Sure enough to accept with the other clear matches.")
    note: str | None = Field(description="Why it isn't a clear match.")


class SkipAlbumsIn(BaseModel):
    album_keys: list[int] = Field(min_length=1, max_length=500)


# --- the tag editor (Library → Edit → Tags) ------------------------------------------------


class EditorFolderOut(BaseModel):
    folder_id: int | None
    path: str = Field(description='Inside its music folder ("": the music folder itself).')
    name: str
    files: int = Field(description="Music files in it and every folder inside it.")
    read_only: bool = False


class EditorFoldersOut(BaseModel):
    folders: list[EditorFolderOut]
    files: int = Field(description="Music files in this folder itself (not those inside).")


class EditorFolderIn(BaseModel):
    folder_id: int | None
    path: str = Field(default="", max_length=4000)
    deep: bool = Field(default=True, description="Every folder inside it too.")


class EditorSelectionIn(BaseModel):
    folders: list[EditorFolderIn] = Field(default_factory=list, max_length=50)
    album_keys: list[int] = Field(default_factory=list, max_length=500)
    artist_keys: list[int] = Field(default_factory=list, max_length=100)
    track_keys: list[int] = Field(default_factory=list, max_length=2000)
    file_ids: list[int] = Field(default_factory=list, max_length=5000)


class EditorFillFileOut(BaseModel):
    file_id: int
    values: dict[str, str | list[str]] = Field(
        description="By field: what the library has, where the file's tag says otherwise."
    )


class EditorFillOut(BaseModel):
    files: list[EditorFillFileOut]
    fields: list[str] = Field(description="Every field filled in, in the order to list them.")
    identity: list[str] = Field(
        description="Of those, the ones saying which track, album and artist a file is."
    )


class EditorFileOut(BaseModel):
    file_id: int
    folder_id: int | None
    path: str
    format: str | None
    duration_ms: int | None
    item_key: int | None
    error: str | None
    read_only: bool
    family: str | None = Field(description="id3, mp4, vorbis, ape or asf (None: not read).")
    known: dict[str, list[str]] = Field(description="The fields the editor knows, by name.")
    other: dict[str, list[str]] = Field(description="Every other tag, by the file's own key.")
    complete: bool = Field(
        description="Every tag was read (false: only the scan's fields so far; ask for the "
        "rest with /editor/read)."
    )


class EditorSelectionOut(BaseModel):
    files: list[EditorFileOut]
    more: bool = Field(description="There are more files than were sent.")
    unread: int = Field(description="Files whose every tag hasn't been read yet.")


class EditorReadIn(BaseModel):
    file_ids: list[int] = Field(min_length=1, max_length=5000)


class EditorReadOut(BaseModel):
    queued: int


class TagWritingLastOut(BaseModel):
    at: dt.datetime
    set_id: int | None = Field(description="The edit it made (none: nothing to write).")
    changes: int


class TagWritingOut(BaseModel):
    when: Literal["demand", "after", "schedule"]
    every: Literal["day", "week"]
    weekday: int = Field(description="0: Monday.")
    hour: int
    tz: str = Field(description="The time zone the hour is in.")
    fields: dict[str, Literal["fill", "overwrite"]] = Field(
        description="The fields written, and how: into empty tags, or over what's there too."
    )
    can: list[str] = Field(description="Every field that can be written by itself.")
    tag_editing: bool = Field(description="Changing files is allowed at all.")
    last: TagWritingLastOut | None


class TagWritingIn(BaseModel):
    when: Literal["demand", "after", "schedule"] | None = None
    every: Literal["day", "week"] | None = None
    weekday: int | None = Field(default=None, ge=0, le=6)
    hour: int | None = Field(default=None, ge=0, le=23)
    tz: str | None = Field(default=None, max_length=64)
    fields: dict[str, Literal["fill", "overwrite"]] | None = Field(
        default=None, description="Every field written (those left out aren't)."
    )


class TagWritingNowOut(BaseModel):
    queued: bool = Field(description="False: it's waiting to start already.")


class ArrivalToCheck(BaseModel):
    """An album (or a folder, when the library hasn't put its files on one) whose new
    arrivals weren't tagged by themselves."""

    album_key: int | None
    artist: str | None
    title: str = Field(description="The album's title, else the folder's path.")
    folder: str = Field(description="Where the files arrived: the music folder's name and path.")
    files: int
    note: str | None = Field(description="Why it wasn't tagged by itself.")
    release_id: str | None = Field(description="The likeliest MusicBrainz release found.")
    source: Literal["lidarr", "tags", "sound", "search"] | None
    found_at: dt.datetime
    ids: list[int] = Field(description="The arrivals, to mark them checked.")


class ArrivalsOut(BaseModel):
    """New arrivals in the music folders whose arrivals are tagged."""

    folders: int = Field(description="Music folders with Tag new arrivals on.")
    waiting: int = Field(description="Files waiting for their folder to settle.")
    tagged: int = Field(description="Files tagged by themselves in the last 30 days.")
    check: list[ArrivalToCheck]


class ArrivalsCheckedIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)
