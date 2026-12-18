"""Which MusicBrainz release an album's files are, and the tags it would change.

The tag editor's MusicBrainz release (one album, previewed), its "MusicBrainz releases" (the
likeliest for each album, clear matches accepted together), and new arrivals tagged by
themselves (humpback.tags.arrivals) all ask here, so all three judge a match the same way.

A match is clear when every file is matched to a track of a release with as many tracks, and
the release was found surely: by the release ID already in the files, by Lidarr (which
downloaded that release), by sound for most of the files, or by a near-certain search.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import liner_notes, musicbrainz
from humpback.db.models import Album, Artist, ItemTag, MediaFile, Tag, Track
from humpback.tags.identify import file_key
from humpback.tags.mbapply import MB_FIELDS, AlbumFile, match, plan_file, wanted
from humpback.tags.planned import Planned
from humpback.tags.read import unread_fields
from humpback.tags.write import clean

# How sure a find has to be to be a clear match: a search's score, or the share of the files
# identified by sound on the release.
CLEAR_SEARCH_SCORE = 95
CLEAR_SOUND_SHARE = 80
# A find worth a look at all (not clear unless it reaches the marks above).
LIKELY_SEARCH_SCORE = 80
LIKELY_SOUND_SHARE = 50

Source = Literal["tags", "lidarr", "sound", "search"]


class NoFiles(Exception):
    """The album has no scanned files."""


class BadMapping(Exception):
    """A given file-to-track mapping names a track that isn't the release's, or one twice."""


def current_identity(media: MediaFile) -> dict[str, Any] | None:
    """The file's identity by sound, if it's still about the file as it is."""
    identity = media.identity
    return identity if identity and identity.get("key") == file_key(media) else None


def recordings(media: MediaFile) -> frozenset[str]:
    """The recordings a file sounds like (identified by sound, while the file is unchanged)."""
    return frozenset(
        rec["id"]
        for result in (current_identity(media) or {}).get("results") or []
        for rec in result["recordings"]
    )


def popular(files: list[MediaFile]) -> dict[str, int]:
    """How many of these files each release has (to suggest one release for an album)."""
    counts: dict[str, int] = {}
    for media in files:
        seen = {
            rel["id"]
            for result in (current_identity(media) or {}).get("results") or []
            for rec in result["recordings"]
            for rel in rec["releases"]
        }
        for release_id in seen:
            counts[release_id] = counts.get(release_id, 0) + 1
    return counts


async def album_media(db: AsyncSession, library_id: int, album_key: int) -> list[MediaFile]:
    """The album's files that could be read, by path."""
    return list(
        await db.scalars(
            select(MediaFile)
            .join(
                Track,
                (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
            )
            .where(
                MediaFile.library_id == library_id,
                Track.album_item_key == album_key,
                MediaFile.error.is_(None),
            )
            .order_by(MediaFile.path)
        )
    )


def as_album_file(m: MediaFile) -> AlbumFile:
    return AlbumFile(
        m.id,
        m.path,
        m.item_key,
        m.tags or {},
        m.duration_ms,
        recordings(m),
        unread_fields(m.reader),
        m.folder_id,
    )


async def album_files(db: AsyncSession, library_id: int, album_key: int) -> list[AlbumFile]:
    return [as_album_file(m) for m in await album_media(db, library_id, album_key)]


async def album_genres(db: AsyncSession, library_id: int, album_key: int) -> list[str]:
    """An album's genres in the library."""
    return list(
        await db.scalars(
            select(Tag.name)
            .join(ItemTag, ItemTag.tag_id == Tag.id)
            .where(
                ItemTag.library_id == library_id,
                ItemTag.item_key == album_key,
                Tag.kind == "genre",
            )
            .order_by(Tag.name)
        )
    )


async def by_sound(
    db: AsyncSession, library_id: int, album_key: int
) -> list[musicbrainz.Candidate]:
    """The releases the album's files were identified on (by sound), most files first; the
    score is the share of the files on it."""
    files = list(
        await db.scalars(
            select(MediaFile)
            .join(
                Track,
                (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
            )
            .where(MediaFile.library_id == library_id, Track.album_item_key == album_key)
        )
    )
    counts = popular(files)
    releases: dict[str, dict[str, Any]] = {}
    for media in files:
        for result in (current_identity(media) or {}).get("results") or []:
            for rec in result["recordings"]:
                for rel in rec["releases"]:
                    releases.setdefault(rel["id"], rel)
    ranked = sorted(releases.values(), key=lambda r: (-counts[r["id"]], r["date"] or "9999"))
    return [
        musicbrainz.Candidate(
            id=r["id"],
            score=round(100 * counts[r["id"]] / len(files)),
            title=r["title"],
            artist=r["artist"],
            date=r["date"],
            country=r["country"],
            formats=r["format"] or "",
            track_count=r["track_count"],
            label=None,
            catalog_number=None,
            type=None,
            status=None,
            disambiguation=None,
            barcode=None,
        )
        for r in ranked[:10]
    ]


@dataclass
class Plan:
    release: musicbrainz.Release
    files: list[AlbumFile]
    mapping: dict[int, str | None]  # file id -> release track id (None: not matched)
    planned: list[Planned]


async def plan(
    db: AsyncSession,
    http: httpx.AsyncClient,
    library_id: int,
    album_key: int,
    release_id: str,
    mapping: dict[int, str | None] | None = None,
    fields: Collection[str] = MB_FIELDS,
) -> Plan:
    """A release's tracks matched to the album's files (automatically unless `mapping` is
    given), and the tags that would change. Raises NoFiles, BadMapping, and MusicBrainz's
    errors."""
    files = await album_files(db, library_id, album_key)
    if not files:
        raise NoFiles
    release = await musicbrainz.release(http, release_id)
    tracks = {t.id: t for t in release.tracks}
    if mapping is None:
        mapping = match(files, release)
    else:
        mapping = {f.id: mapping.get(f.id) for f in files}
        picked = [t for t in mapping.values() if t is not None]
        if any(t not in tracks for t in picked):
            raise BadMapping("Unknown track")
        if len(picked) != len(set(picked)):
            raise BadMapping("A track can only be matched to one file.")
    wanted_fields = set(fields)
    album = await db.get(Album, (library_id, album_key))
    genres = await album_genres(db, library_id, album_key) if "genre" in wanted_fields else []
    planned = []
    for f in files:
        track_id = mapping.get(f.id)
        if track_id is None:
            continue
        values = wanted(release, tracks[track_id], genres, album.year if album else None)
        for field, new in plan_file(f.tags, values, wanted_fields).items():
            planned.append(
                Planned(
                    f.id,
                    f.path,
                    f.item_key or 0,
                    field,
                    clean(field, f.tags.get(field)),
                    new,
                    field in f.unknown,
                )
            )
    return Plan(release, files, mapping, planned)


@dataclass
class Best:
    release: musicbrainz.Candidate | None
    source: Source | None
    files: int
    matched: int
    changes: int
    clear: bool
    note: str | None
    plan: Plan | None = None


@dataclass
class Given:
    """A release someone else knows the files are (Lidarr, which downloaded it), with which
    file is which of its tracks where that's known too."""

    release_id: str
    source: Source
    mapping: dict[int, str] = dataclasses.field(default_factory=dict)


def _pick(
    candidates: list[musicbrainz.Candidate], least: int, n: int
) -> musicbrainz.Candidate | None:
    good = [c for c in candidates if c.score >= least]
    same = [c for c in good if c.track_count == n]
    best = same or good
    return best[0] if best else None


async def best(
    db: AsyncSession,
    http: httpx.AsyncClient,
    library_id: int,
    album_key: int,
    given: Given | None = None,
) -> Best:
    """The likeliest release for an album's files, and whether it's a clear match. `given`
    comes first (unless MusicBrainz doesn't know it), then the release ID in the files, by
    sound, by searching. Nothing is written. Raises NoFiles, and MusicBrainz's errors."""
    album = await db.get(Album, (library_id, album_key))
    files = await album_files(db, library_id, album_key)
    if album is None or not files:
        raise NoFiles
    n = len(files)
    chosen: musicbrainz.Candidate | None = None
    source: Source | None = None
    mapping: dict[int, str | None] | None = None
    # Releases known for sure: the one given, then the one the files' tags name.
    known: list[tuple[str, Source]] = [(given.release_id, given.source)] if given else []
    known += _tagged(files)
    for release_id, from_ in known:
        try:
            release = await musicbrainz.release(http, release_id)
        except musicbrainz.MusicBrainzError:
            continue  # gone from MusicBrainz or mistyped: look again
        chosen, source = dataclasses.replace(release.summary, score=100), from_
        # Which file is which track, as the one who gave it says (when it says for every
        # file, and they're this release's tracks): else matched as any files are.
        said = {f.id: given.mapping.get(f.id) for f in files} if given and given.mapping else {}
        tracks = {t.id for t in release.tracks}
        if from_ == "lidarr" and said and all(t in tracks for t in said.values()):
            mapping = dict(said)
        break
    if chosen is None:
        chosen, source = (
            _pick(await by_sound(db, library_id, album_key), LIKELY_SOUND_SHARE, n),
            "sound",
        )
    if chosen is None:
        artist = (
            await db.get(Artist, (library_id, album.artist_item_key))
            if album.artist_item_key
            else None
        )
        found = await musicbrainz.search(http, album.title, artist.title if artist else None)
        chosen, source = _pick(found, LIKELY_SEARCH_SCORE, n), "search"
    if chosen is None:
        return Best(
            release=None, source=None, files=n, matched=0, changes=0, clear=False,
            note="No likely release found on MusicBrainz.",
        )  # fmt: skip
    made = await plan(db, http, library_id, album_key, chosen.id, mapping)
    matched = sum(1 for t in made.mapping.values() if t is not None)
    sure = (
        source in ("tags", "lidarr")
        or (source == "sound" and chosen.score >= CLEAR_SOUND_SHARE)
        or (source == "search" and chosen.score >= CLEAR_SEARCH_SCORE)
    )
    clear = sure and matched == n and chosen.track_count == n
    note = None
    if matched < n:
        note = f"{n - matched} of {n} files didn't match a track."
    elif chosen.track_count != n:
        note = f"The release has {chosen.track_count} tracks; the album has {n} files."
    elif not sure:
        note = "Not a certain match: check it."
    return Best(
        release=chosen,
        source=source,
        files=n,
        matched=matched,
        changes=len(made.planned),
        clear=clear,
        note=note,
        plan=made,
    )


def _tagged(files: list[AlbumFile]) -> list[tuple[str, Source]]:
    """The release ID the files' tags name, when they all name the same one."""
    ids = {f.tags.get("musicbrainz_albumid") for f in files}
    if len(ids) == 1 and (tagged := ids.pop()):
        return [(str(tagged), "tags")]
    return []


# --- the info panel's Tags tab: every tag MusicBrainz has, compared --------------------------

# What the Tags tab compares: the release's tags (but genres, which come from the library, not
# MusicBrainz), and the credits and numbers a release lookup with its relationships gives.
COMPARED_EXTRA = ("composer", "lyricist", "label", "catalognumber", "barcode", "isrc")
COMPARED = (*(f for f in MB_FIELDS if f != "genre"), *COMPARED_EXTRA)


@dataclass
class FileCompared:
    file_id: int
    item_key: int | None
    track_id: str | None  # the release track it's matched to (None: none)
    values: dict[str, Any]  # what MusicBrainz says, as it would be written, where it differs
    same: list[str]  # the fields where the file already says what MusicBrainz does


@dataclass
class Compared:
    release: musicbrainz.Candidate | None
    source: Source | None  # None: the release was picked
    note: str | None
    files: list[FileCompared]


def known_tags(m: MediaFile) -> dict[str, list[str]]:
    """A file's fields the tag editor knows (every tag read), else its scan's."""
    known = (m.all_tags or {}).get("known")
    if isinstance(known, dict):
        return known
    return {
        k: [str(x) for x in v] if isinstance(v, list) else [str(v)]
        for k, v in (m.tags or {}).items()
        if v not in (None, "", [])
    }


def _people(values: list[str] | str) -> set[str]:
    items = [values] if isinstance(values, str) else values
    return {
        " ".join(n.split()).casefold()
        for v in items
        for n in str(v).replace(" / ", ";").split(";")
        if n.strip()
    }


def _agrees(field: str, have: list[str], mb: str, isrcs: list[str]) -> bool:
    if not have:
        return False
    if field in ("composer", "lyricist"):
        return _people(have) == _people(mb)
    if field == "barcode":
        return re.sub(r"\D", "", have[0]) == re.sub(r"\D", "", mb)
    if field == "isrc":
        mine = have[0].replace("-", "").strip().upper()
        return mine in {i.replace("-", "").upper() for i in isrcs or [mb]}
    return " ".join(have[0].split()).casefold() == " ".join(mb.split()).casefold()


async def compare(
    db: AsyncSession,
    http: httpx.AsyncClient,
    library_id: int,
    album_key: int,
    release_id: str | None = None,
) -> Compared:
    """Every tag MusicBrainz has for the album's files, compared with what they say: the
    release picked (`release_id`), else the likeliest. Nothing is written. Raises NoFiles,
    and MusicBrainz's errors."""
    media = await album_media(db, library_id, album_key)
    if not media:
        raise NoFiles
    files = [as_album_file(m) for m in media]
    source: Source | None = None
    note: str | None = None
    mapping: dict[int, str | None] | None = None
    if release_id is None:
        found = await best(db, http, library_id, album_key)
        if found.release is None:
            return Compared(None, None, found.note, [])
        release_id, source, note = found.release.id, found.source, found.note
        if found.plan is not None and found.plan.release.id == release_id:
            mapping = found.plan.mapping
    release, raw = await musicbrainz.release_with_credits(http, release_id)
    if mapping is None:
        mapping = match(files, release)
    credits = liner_notes.release_credits(raw)
    tracks = {t.id: t for t in release.tracks}
    album = await db.get(Album, (library_id, album_key))
    year = album.year if album else None
    fields = set(COMPARED)
    out: list[FileCompared] = []
    for f, m in zip(files, media, strict=True):
        track_id = mapping.get(f.id)
        track = tracks.get(track_id or "")
        if track is None:
            out.append(FileCompared(f.id, f.item_key, None, {}, []))
            continue
        values = wanted(release, track, [], year)
        differs = plan_file(f.tags, values, fields)
        same = [
            field
            for field in COMPARED
            if field in values
            and values.get(field)
            and field not in differs
            and clean(field, f.tags.get(field)) not in (None, "", [])
        ]
        own = credits.of(track.id)
        extra: dict[str, str | None] = {
            "composer": "; ".join(own.names("Written by")) or None,
            "lyricist": "; ".join(own.names("Lyrics by")) or None,
            "label": release.summary.label,
            "catalognumber": release.summary.catalog_number,
            "barcode": release.summary.barcode,
            "isrc": own.isrcs[0] if own.isrcs else None,
        }
        known = known_tags(m)
        for field, mb in extra.items():
            if not mb:
                continue
            if _agrees(field, known.get(field) or [], mb, own.isrcs):
                same.append(field)
            else:
                differs[field] = mb
        out.append(FileCompared(f.id, f.item_key, track.id, differs, same))
    picked = dataclasses.replace(release.summary, score=100)
    return Compared(picked, source, note, out)
