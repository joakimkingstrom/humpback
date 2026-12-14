"""Every tag in a music file, for the tag editor: the fields Humpback knows by name (Picard's
names, the same in every format) and, by the file's own key, everything else that's text.

Formats name their tags differently: an artist is TPE1 in an MP3 (ID3), ©ART in an M4A,
ARTIST in a FLAC or Ogg file (Vorbis comments). `KNOWN` says, for each field, what each
format calls it; a tag not in it is an "other" tag, kept by the key the file has
("TXXX:REPLAYGAIN_TRACK_GAIN", "----:com.apple.iTunes:MOOD", "MY_OWN_TAG").

Pictures, lyrics (the lyrics tools look after those) and binary data are left out. The worker
reads files (the web app has no music folder); what it read is kept with the file
(`media_files.all_tags`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mutagen
from mutagen._vorbis import VComment
from mutagen.apev2 import APETextValue, APEv2
from mutagen.asf import ASFTags
from mutagen.easyid3 import EasyID3
from mutagen.easymp4 import EasyMP4Tags
from mutagen.id3 import COMM, ID3, TCON, TXXX, WXXX, Frames, PairedTextFrame, TextFrame, UrlFrame
from mutagen.mp4 import MP4FreeForm, MP4Tags

from humpback.tags.keys import popm_to_rating

MAX_VALUE = 2000
MOST_OTHERS = 200
ITUNES = "----:com.apple.iTunes:"


@dataclass(frozen=True)
class Field:
    """A tag Humpback knows: what ID3 ("TPE1", "TXXX:desc"), MP4 ("©ART", or a freeform name
    under ----:com.apple.iTunes:) and Vorbis comments call it."""

    id3: str | None
    mp4: str | None
    vorbis: str


def _f(id3: str | None, mp4: str | None, vorbis: str) -> Field:
    return Field(id3, mp4, vorbis)


def _free(name: str) -> str:
    return ITUNES + name


KNOWN: dict[str, Field] = {
    "title": _f("TIT2", "©nam", "TITLE"),
    "artist": _f("TPE1", "©ART", "ARTIST"),
    "album": _f("TALB", "©alb", "ALBUM"),
    "albumartist": _f("TPE2", "aART", "ALBUMARTIST"),
    "date": _f("TDRC", "©day", "DATE"),
    "originaldate": _f("TDOR", _free("ORIGINALDATE"), "ORIGINALDATE"),
    "genre": _f("TCON", "©gen", "GENRE"),
    "tracknumber": _f("TRCK", "trkn", "TRACKNUMBER"),
    "discnumber": _f("TPOS", "disk", "DISCNUMBER"),
    "subtitle": _f("TIT3", _free("SUBTITLE"), "SUBTITLE"),
    "discsubtitle": _f("TSST", _free("DISCSUBTITLE"), "DISCSUBTITLE"),
    "composer": _f("TCOM", "©wrt", "COMPOSER"),
    "lyricist": _f("TEXT", _free("LYRICIST"), "LYRICIST"),
    "conductor": _f("TPE3", _free("CONDUCTOR"), "CONDUCTOR"),
    "arranger": _f("TPE4", _free("ARRANGER"), "ARRANGER"),
    "originalartist": _f("TOPE", _free("ORIGINALARTIST"), "ORIGINALARTIST"),
    "label": _f("TPUB", _free("LABEL"), "LABEL"),
    "catalognumber": _f("TXXX:CATALOGNUMBER", _free("CATALOGNUMBER"), "CATALOGNUMBER"),
    "barcode": _f("TXXX:BARCODE", _free("BARCODE"), "BARCODE"),
    "asin": _f("TXXX:ASIN", _free("ASIN"), "ASIN"),
    "isrc": _f("TSRC", _free("ISRC"), "ISRC"),
    "releasecountry": _f(
        "TXXX:MusicBrainz Album Release Country",
        _free("MusicBrainz Album Release Country"),
        "RELEASECOUNTRY",
    ),
    "musicbrainz_albumtype": _f(
        "TXXX:MusicBrainz Album Type", _free("MusicBrainz Album Type"), "RELEASETYPE"
    ),
    "musicbrainz_albumstatus": _f(
        "TXXX:MusicBrainz Album Status", _free("MusicBrainz Album Status"), "RELEASESTATUS"
    ),
    "media": _f("TMED", _free("MEDIA"), "MEDIA"),
    "compilation": _f("TCMP", "cpil", "COMPILATION"),
    "language": _f("TLAN", _free("LANGUAGE"), "LANGUAGE"),
    "script": _f("TXXX:SCRIPT", _free("SCRIPT"), "SCRIPT"),
    "grouping": _f("TIT1", "©grp", "GROUPING"),
    "mood": _f("TMOO", _free("MOOD"), "MOOD"),
    "bpm": _f("TBPM", "tmpo", "BPM"),
    "initialkey": _f("TKEY", _free("initialkey"), "KEY"),
    "comment": _f("COMM", "©cmt", "COMMENT"),
    "copyright": _f("TCOP", "cprt", "COPYRIGHT"),
    "encodedby": _f("TENC", "©too", "ENCODEDBY"),
    "website": _f("WOAR", None, "WEBSITE"),
    "rating": _f("POPM", _free("RATING"), "RATING"),
    "artistsort": _f("TSOP", "soar", "ARTISTSORT"),
    "albumartistsort": _f("TSO2", "soaa", "ALBUMARTISTSORT"),
    "albumsort": _f("TSOA", "soal", "ALBUMSORT"),
    "titlesort": _f("TSOT", "sonm", "TITLESORT"),
    "composersort": _f("TSOC", "soco", "COMPOSERSORT"),
    "musicbrainz_trackid": _f(
        "UFID:http://musicbrainz.org", _free("MusicBrainz Track Id"), "MUSICBRAINZ_TRACKID"
    ),
    "musicbrainz_releasetrackid": _f(
        "TXXX:MusicBrainz Release Track Id",
        _free("MusicBrainz Release Track Id"),
        "MUSICBRAINZ_RELEASETRACKID",
    ),
    "musicbrainz_albumid": _f(
        "TXXX:MusicBrainz Album Id", _free("MusicBrainz Album Id"), "MUSICBRAINZ_ALBUMID"
    ),
    "musicbrainz_artistid": _f(
        "TXXX:MusicBrainz Artist Id", _free("MusicBrainz Artist Id"), "MUSICBRAINZ_ARTISTID"
    ),
    "musicbrainz_albumartistid": _f(
        "TXXX:MusicBrainz Album Artist Id",
        _free("MusicBrainz Album Artist Id"),
        "MUSICBRAINZ_ALBUMARTISTID",
    ),
    "musicbrainz_releasegroupid": _f(
        "TXXX:MusicBrainz Release Group Id",
        _free("MusicBrainz Release Group Id"),
        "MUSICBRAINZ_RELEASEGROUPID",
    ),
    "musicbrainz_workid": _f(
        "TXXX:MusicBrainz Work Id", _free("MusicBrainz Work Id"), "MUSICBRAINZ_WORKID"
    ),
    "musicbrainz_discid": _f(
        "TXXX:MusicBrainz Disc Id", _free("MusicBrainz Disc Id"), "MUSICBRAINZ_DISCID"
    ),
    "musicbrainz_originalartistid": _f(
        "TXXX:MusicBrainz Original Artist Id",
        _free("MusicBrainz Original Artist Id"),
        "MUSICBRAINZ_ORIGINALARTISTID",
    ),
    "acoustid_id": _f("TXXX:Acoustid Id", _free("Acoustid Id"), "ACOUSTID_ID"),
}
# Never shown: pictures, lyrics and what isn't text.
_ID3_LEFT_OUT = {
    "APIC", "USLT", "SYLT", "PRIV", "GEOB", "MCDI", "ETCO", "MLLT", "SYTC", "RVRB", "EQU2",
    "EQUA", "AENC", "ENCR", "GRID", "SIGN", "SEEK", "ASPI", "RBUF", "POSS", "OWNE", "COMR",
    "LINK", "PCNT", "RVAD", "NCON", "CHAP", "CTOC", "POPM",
}  # fmt: skip
_MP4_LEFT_OUT = {"covr", "©lyr"}
_VORBIS_LEFT_OUT = {"METADATA_BLOCK_PICTURE", "COVERART", "COVERARTMIME", "LYRICS",
                    "UNSYNCEDLYRICS"}  # fmt: skip
_APE_LEFT_OUT = {"COVER ART (FRONT)", "COVER ART (BACK)", "LYRICS"}

# By each format's key (ID3's TXXX descriptions and Vorbis keys in any case).
_BY_ID3 = {f.id3.casefold(): name for name, f in KNOWN.items() if f.id3}
_BY_MP4 = {f.mp4.casefold(): name for name, f in KNOWN.items() if f.mp4}
_BY_VORBIS = {f.vorbis.casefold(): name for name, f in KNOWN.items()}


# --- the easy names for the fields mutagen doesn't know -----------------------------------
# (So writing a known field is the same in every format: tags/write.py.)


def _comm_get(id3: Any, key: str) -> list[str]:
    frames = [f for f in id3.getall("COMM") if not f.desc]
    if not frames:
        raise KeyError(key)
    return [str(t) for f in frames for t in f.text]


def _comm_set(id3: Any, key: str, value: list[str]) -> None:
    for frame in [f for f in id3.getall("COMM") if not f.desc]:
        id3.pop(frame.HashKey)
    id3.add(COMM(encoding=3, lang="eng", desc="", text=list(value)))


def _comm_delete(id3: Any, key: str) -> None:
    for frame in [f for f in id3.getall("COMM") if not f.desc]:
        id3.pop(frame.HashKey)


def _cpil_get(tags: Any, key: str) -> list[str]:
    if "cpil" not in tags:
        raise KeyError(key)
    return ["1" if tags["cpil"] else "0"]


def _cpil_set(tags: Any, key: str, value: list[str]) -> None:
    tags["cpil"] = str(value[0]).strip() not in ("", "0", "false", "False")


def _cpil_delete(tags: Any, key: str) -> None:
    del tags["cpil"]


for _name, _field in KNOWN.items():
    if _name not in EasyID3.valid_keys and _field.id3:
        if _field.id3.startswith("TXXX:"):
            EasyID3.RegisterTXXXKey(_name, _field.id3.removeprefix("TXXX:"))
        elif _field.id3 == "COMM":
            EasyID3.RegisterKey(_name, _comm_get, _comm_set, _comm_delete)
        elif len(_field.id3) == 4 and _field.id3.startswith("T"):
            EasyID3.RegisterTextKey(_name, _field.id3)
    if _name not in EasyMP4Tags.Get and _field.mp4:
        if _field.mp4.startswith(ITUNES):
            EasyMP4Tags.RegisterFreeformKey(_name, _field.mp4.removeprefix(ITUNES))
        elif _field.mp4 == "cpil":
            EasyMP4Tags.RegisterKey(_name, _cpil_get, _cpil_set, _cpil_delete)
        elif _field.mp4.startswith("©"):
            EasyMP4Tags.RegisterTextKey(_name, _field.mp4)


# --- reading ---------------------------------------------------------------------------------


def _text(value: Any) -> str | None:
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    text = str(value).replace("\x00", "").strip()
    return text[:MAX_VALUE] or None


def family(audio: Any) -> str | None:
    """Which kind of tags a file has: id3, mp4, vorbis, ape or asf (None: none it can have)."""
    tags = getattr(audio, "tags", None)
    if isinstance(tags, ID3):
        return "id3"
    if isinstance(tags, MP4Tags):
        return "mp4"
    if isinstance(tags, APEv2):
        return "ape"
    if isinstance(tags, ASFTags):
        return "asf"
    if isinstance(tags, VComment):
        return "vorbis"
    if tags is None:
        # (A file with no tags yet: what it would have.)
        kind = type(audio).__name__.lower()
        if kind in ("mp3", "aiff", "wave", "dsf", "dsdiff", "trueaudio"):
            return "id3"
        if kind == "mp4":
            return "mp4"
        if kind in ("flac", "oggvorbis", "oggopus", "oggflac", "oggspeex", "oggtheora"):
            return "vorbis"
        if kind in ("wavpack", "monkeysaudio", "musepack", "optimfrog"):
            return "ape"
        if kind == "asf":
            return "asf"
    return None


def _id3_items(tags: ID3) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for key, frame in tags.items():
        frame_id = key.split(":", 1)[0]
        if frame_id in _ID3_LEFT_OUT:
            continue
        if frame_id == "COMM":
            key = "COMM" if not frame.desc else f"COMM:{frame.desc}"
            values = [str(t) for t in frame.text]
        elif frame_id == "TCON" and isinstance(frame, TCON):
            values = list(frame.genres)
        elif frame_id == "UFID":
            values = [frame.data]
        elif frame_id.startswith("W") and hasattr(frame, "url"):
            key = key if frame_id == "WXXX" else frame_id  # (the address is in its key)
            values = [frame.url]
        elif hasattr(frame, "text"):
            values = [str(t) for t in frame.text]
        else:
            values = [str(frame)]
        cleaned = [t for v in values if (t := _text(v))]
        if cleaned:
            out.append((key, cleaned))
    # The rating (POPM, ours first), as 0-100.
    popms = sorted(tags.getall("POPM"), key=lambda f: f.email != "Windows Media Player 9 Series")
    for frame in popms:
        stars = popm_to_rating(int(frame.rating))
        if stars is not None:
            out.append(("POPM", [str(stars * 10)]))
            break
    return out


def _mp4_value(key: str, value: Any) -> str | None:
    if key in ("trkn", "disk") and isinstance(value, tuple):
        number, total = [*value, 0, 0][:2]
        return f"{number}/{total}" if total else str(number) if number else None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, MP4FreeForm):
        return _text(bytes(value))
    if key == "gnre" and isinstance(value, int):
        return TCON.GENRES[value - 1] if 0 < value <= len(TCON.GENRES) else None
    return _text(value)


def _items(tags: Any, kind: str) -> list[tuple[str, list[str]]]:
    if tags is None:
        return []
    if kind == "id3":
        return _id3_items(tags)
    out: list[tuple[str, list[str]]] = []
    if kind == "mp4":
        for key, values in tags.items():
            if key in _MP4_LEFT_OUT:
                continue
            listed = values if isinstance(values, list) else [values]
            cleaned = [t for v in listed if (t := _mp4_value(key, v))]
            if cleaned:
                out.append(("©gen" if key == "gnre" else key, cleaned))
        return out
    if kind == "vorbis":
        grouped: dict[str, list[str]] = {}
        for key, value in tags:
            if key.upper() in _VORBIS_LEFT_OUT:
                continue
            if (text := _text(value)) is not None:
                grouped.setdefault(key, []).append(text)
        return list(grouped.items())
    if kind == "ape":
        for key, value in tags.items():
            if key.upper() in _APE_LEFT_OUT or not isinstance(value, APETextValue):
                continue
            cleaned = [t for v in list(value) if (t := _text(v))]
            if cleaned:
                out.append((key, cleaned))
        return out
    if kind == "asf":
        for key, values in tags.items():
            if key in ("WM/Picture", "WM/Lyrics"):
                continue
            cleaned = [t for v in values if (t := _text(getattr(v, "value", v)))]
            if cleaned:
                out.append((key, cleaned))
    return out


def field_of(kind: str, key: str) -> str | None:
    """The known field a format's own key is (None: an other tag)."""
    folded = key.casefold()
    if kind == "id3":
        return _BY_ID3.get(folded)
    if kind == "mp4":
        return _BY_MP4.get(folded)
    if kind in ("vorbis", "ape"):
        return _BY_VORBIS.get(folded)
    return None


def easy_key(audio: Any, field: str) -> str:
    """The key to write a known field under through mutagen's easy interface: its own name,
    except in Vorbis comments and APE tags, which are written by the format's key ("KEY",
    "RELEASETYPE")."""
    known = KNOWN.get(field)
    if known is not None and family(audio) in ("vorbis", "ape"):
        return known.vorbis
    return field


def read_all(path: Path) -> dict[str, Any] | None:
    """Every tag in the file: {"family": "id3", "known": {field: [values]}, "other":
    {key: [values]}}. None: not a file whose tags can be read."""
    try:
        audio = mutagen.File(path)
    except Exception:  # mutagen raises many kinds for broken files
        return None
    if audio is None or (kind := family(audio)) is None:
        return None
    known: dict[str, list[str]] = {}
    other: dict[str, list[str]] = {}
    for key, values in _items(audio.tags, kind):
        field = field_of(kind, key)
        if field is not None:
            known.setdefault(field, []).extend(values)
        elif len(other) < MOST_OTHERS:
            other[key] = values
    return {"family": kind, "known": known, "other": other}


# --- writing other tags (by the file's own key) ------------------------------------------------

OTHER = "other:"


class CantWrite(ValueError):
    """A tag of a kind that can't be written as text (or in a format that's read only)."""


def raw_tags(audio: Any) -> tuple[str | None, Any]:
    """The kind of tags and the format's own tags under mutagen's easy interface (the same
    object: written with the rest, in the one save)."""
    tags = audio.tags
    inner = getattr(tags, "_EasyID3__id3", None)
    if inner is not None:
        return "id3", inner
    inner = getattr(tags, "_EasyMP4Tags__mp4", None)
    if inner is not None:
        return "mp4", inner
    return family(audio), tags


def get_other(tags: Any, kind: str, key: str) -> list[str] | None:
    """An other tag's values as `read_all` gives them (None: not there)."""
    return dict(_items(tags, kind)).get(key)


def set_other(tags: Any, kind: str, key: str, values: list[str] | None) -> None:
    """Write (or, None, remove) an other tag by its own key."""
    if kind in ("vorbis", "ape"):
        if values:
            tags[key] = list(values)
        elif key in tags:
            del tags[key]
        return
    if kind == "mp4":
        if not (key.startswith(ITUNES) or key.startswith("©")):
            raise CantWrite(f"{key} isn't a text tag.")
        if values:
            tags[key] = (
                [MP4FreeForm(v.encode("utf-8")) for v in values]
                if key.startswith(ITUNES)
                else list(values)
            )
        elif key in tags:
            del tags[key]
        return
    if kind == "id3":
        frame_id, _, desc = key.partition(":")
        frame = Frames.get(frame_id)
        if frame is None or frame_id in _ID3_LEFT_OUT or issubclass(frame, PairedTextFrame):
            raise CantWrite(f"{key} isn't a text tag.")
        tags.delall(key)
        if not values:
            return
        if frame_id == "TXXX":
            tags.add(TXXX(encoding=3, desc=desc, text=list(values)))
        elif frame_id == "COMM":
            tags.add(COMM(encoding=3, lang="eng", desc=desc, text=list(values)))
        elif frame_id == "WXXX":
            tags.add(WXXX(encoding=3, desc=desc, url=values[0]))
        elif issubclass(frame, UrlFrame):
            tags.add(frame(url=values[0]))
        elif issubclass(frame, TextFrame):
            tags.add(frame(encoding=3, text=list(values)))
        else:
            raise CantWrite(f"{key} isn't a text tag.")
        return
    raise CantWrite("Tags in this kind of file can be read here, not written.")
