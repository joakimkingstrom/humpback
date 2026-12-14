"""Reading a music file's tags into one shape, whatever the format (via mutagen)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.mp4 import MP4

from humpback.tags import native  # (registers the editor's fields' easy names too)
from humpback.tags.keys import open_easy  # also registers the extra keys

AUDIO_EXTENSIONS = {
    ".flac", ".mp3", ".m4a", ".mp4", ".aac", ".alac", ".ogg", ".oga", ".opus",
    ".wav", ".aif", ".aiff", ".wv", ".ape", ".wma", ".dsf",
}  # fmt: skip
# Video covers in an album's folder (cover.mp4, animated.webm...): by name, not songs.
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}
VIDEO_COVER_NAMES = {
    "cover", "folder", "front", "album", "animated", "animated_cover", "cover_animated",
    "animated-cover", "cover-animated", "motion", "video_cover",
}  # fmt: skip


def is_video_cover(name: str) -> bool:
    """A video cover by its file name (cover.mp4, Folder.webm, animated.mov...)."""
    path = Path(name)
    return path.suffix.lower() in VIDEO_EXTENSIONS and path.stem.lower() in VIDEO_COVER_NAMES


def is_song_file(name: str) -> bool:
    """A song by its file name: an audio file, but not a video cover (cover.mp4 isn't one)."""
    return Path(name).suffix.lower() in AUDIO_EXTENSIONS and not is_video_cover(name)


# Easy-interface keys (the same for ID3, MP4 and Vorbis comments) and how they're kept.
TEXT_FIELDS = (
    "title", "artist", "album", "albumartist", "date", "originaldate", "composer",
    "tracknumber", "discnumber", "musicbrainz_trackid", "musicbrainz_albumid",
    "musicbrainz_artistid", "musicbrainz_albumartistid", "musicbrainz_releasegroupid",
    "musicbrainz_releasetrackid", "releasecountry", "rating", "label", "catalognumber",
    "barcode", "originalartist", "musicbrainz_originalartistid", "albumartistsort",
    "artistsort", "albumsort", "titlesort",
)  # fmt: skip
LIST_FIELDS = ("genre",)
# Bumped when more fields are read: the next scan re-reads every file once.
READER = 11
# A file read quickly, for its tags alone (no cover, no lyrics), is marked -READER: the next
# full scan reads it again. (Below any version, so neither its cover nor its lyrics count.)
# The reader version that started describing embedded covers.
COVERS_READER = 4
# The fields each reader version added: a file read by an older reader may have them without
# Humpback knowing (until it's read again).
ADDED = {
    2: frozenset({"musicbrainz_releasetrackid", "releasecountry"}),
    3: frozenset({"rating"}),
    4: frozenset(),  # embedded covers described (not a tag)
    5: frozenset({"label", "catalognumber", "barcode"}),  # and MP4 composers
    6: frozenset(),  # the kind of lyrics in the tags (not a tag field)
    7: frozenset({"originalartist"}),  # whose song a cover is
    8: frozenset(),  # how the sound is stored (not a tag field)
    9: frozenset({"musicbrainz_originalartistid"}),  # the original artist by ID
    10: frozenset({"albumartistsort", "artistsort"}),  # what an artist is sorted by
    11: frozenset({"albumsort", "titlesort"}),  # ...and an album and a track
}
# The reader version that started noting the kind of lyrics in the tags.
LYRICS_READER = 6


def unread_fields(reader: int) -> frozenset[str]:
    """Fields a file read by this reader version may hold without Humpback knowing. (Read
    quickly, its tags alone: the version, negative.)"""
    reader = abs(reader)
    return frozenset().union(*(fields for version, fields in ADDED.items() if version > reader))


MAX_VALUE = 500


class TagReadError(Exception):
    pass


def _first(values: Any) -> str | None:
    if isinstance(values, list):
        values = values[0] if values else None
    if values is None:
        return None
    text = str(values).strip()
    return text[:MAX_VALUE] or None


def _number(value: str | None) -> tuple[int | None, int | None]:
    """ "3/12" -> (3, 12); "3" -> (3, None)."""
    if not value:
        return None, None
    head, _, tail = value.partition("/")
    try:
        number = int(head)
    except ValueError:
        return None, None
    try:
        total = int(tail) if tail else None
    except ValueError:
        total = None
    return number, total


def _has_cover(path: Path, audio: Any) -> bool:
    if isinstance(audio, FLAC):
        return bool(audio.pictures)
    suffix = path.suffix.lower()
    try:
        if suffix == ".mp3":
            return bool(ID3(path).getall("APIC"))
        if suffix in {".m4a", ".mp4", ".aac", ".alac"}:
            tags = MP4(path).tags
            return bool(tags and tags.get("covr"))
    except Exception:
        return False
    return False


# What a file's sound is stored as, by the kind of file mutagen says it is (MP4 says itself).
CODECS = {
    "flac": "flac", "mp3": "mp3", "easymp3": "mp3", "oggvorbis": "vorbis", "oggopus": "opus",
    "oggflac": "flac", "wave": "pcm", "aiff": "pcm", "wavpack": "wavpack",
    "monkeysaudio": "ape", "dsf": "dsd", "dsdiff": "dsd", "asf": "wma", "aac": "aac",
    "trueaudio": "tta", "musepack": "musepack",
}  # fmt: skip


def _whole(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and value > 0 else None


def sound(audio: Any) -> dict[str, Any]:
    """How a file's sound is stored, as far as the file says: {"codec", "sample_rate",
    "bits", "bitrate" (kbps), "channels"}. What the player goes by: whether the browser can
    play it, and whether it's more than the quality the person chose."""
    info = audio.info
    kind = type(audio).__name__.lower()
    codec = CODECS.get(kind)
    if kind in ("mp4", "easymp4"):
        named = str(getattr(info, "codec", "") or "").lower()
        codec = "alac" if named.startswith("alac") else "aac" if named.startswith("mp4a") else None
    bitrate = _whole(getattr(info, "bitrate", None))
    found = {
        "codec": codec,
        "sample_rate": _whole(getattr(info, "sample_rate", None)),
        "bits": _whole(getattr(info, "bits_per_sample", None)),
        "bitrate": round(bitrate / 1000) if bitrate else None,
        "channels": _whole(getattr(info, "channels", None)),
    }
    return {k: v for k, v in found.items() if v is not None}


def read_file(path: Path) -> dict[str, Any]:
    """Format, duration, how the sound is stored, normalised tags, whether there's an
    embedded cover, and every tag (for the tag editor)."""
    try:
        audio = open_easy(path)
    except Exception as exc:  # mutagen raises many kinds for broken files
        raise TagReadError(f"Couldn't read the file: {exc}") from exc
    if audio is None:
        raise TagReadError("Not an audio format Humpback can read tags from.")
    raw = audio.tags or {}
    tags: dict[str, Any] = {}
    for field in TEXT_FIELDS:
        try:
            value = _first(raw.get(field))
        except KeyError, ValueError:
            value = None
        if value is not None:
            tags[field] = value
    for field in LIST_FIELDS:
        try:
            values = raw.get(field) or []
        except KeyError, ValueError:
            values = []
        cleaned = [str(v).strip()[:MAX_VALUE] for v in values if str(v).strip()]
        if cleaned:
            tags[field] = cleaned
    track, track_total = _number(tags.get("tracknumber"))
    disc, disc_total = _number(tags.get("discnumber"))
    tags.update(
        {
            k: v
            for k, v in {
                "track": track,
                "track_total": track_total,
                "disc": disc,
                "disc_total": disc_total,
            }.items()
            if v is not None
        }
    )
    length = getattr(audio.info, "length", None)
    return {
        "format": path.suffix.lower().lstrip(".")[:16] or None,
        "duration_ms": round(length * 1000) if length else None,
        "audio": sound(audio),
        "tags": tags,
        "has_cover": _has_cover(path, audio),
        "all_tags": native.read_all(path),
    }
