"""Scanning a server's music folder (worker only): which files there are, their tags, and
which Plex track each one is.

Files are re-read only when their size or modification time changed (or the tag reader
learned new fields), so a rescan of a big library is quick. Symlinks aren't followed
(nothing outside the mapped folder is read).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
import os
import shutil
import time
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, notifications, own_library
from humpback.artwork.folders import MOUNT_HINT, is_empty
from humpback.config import get_settings
from humpback.db.models import (
    FileScan,
    FolderImage,
    FolderVideo,
    Library,
    MediaFile,
    MusicFolder,
    NfoFile,
    Track,
)
from humpback.jobs import JobStopped, check_stop
from humpback.music_folders import within
from humpback.tags import arrivals, embedded_lyrics, look
from humpback.tags.lyrics_kinds import (
    LYRICSFILE,
    SIDECARS,
    Kind,
    best,
    of_sidecar,
    of_text,
    sidecar_path,
)
from humpback.tags.nfo import NfoError, kind_of
from humpback.tags.nfo import parse as parse_nfo
from humpback.tags.pictures import cover_of, image_kind, thumbnail
from humpback.tags.pictures import info as picture_info
from humpback.tags.read import (
    AUDIO_EXTENSIONS,
    READER,
    TagReadError,
    is_video_cover,
    read_file,
)

log = logging.getLogger(__name__)

BATCH = 200
# Files read at once. On a network share each file waits on the server a few times (its
# tags are at its start, and an MP3's sometimes at its end too), so reading one at a time
# leaves the disks idle: 16 at once read about three times as fast over NFS.
READERS = 16
# What a scan is doing, for its progress.
STEPS = {
    "files": "Music files",
    "lyrics": "Lyrics files",
    "nfo": ".nfo files",
    "images": "Folder pictures",
    "matching": "Matching files to the library",
}
# Saves a step's progress (and stops the scan there when it's been asked to): done, total.
Report = Callable[[int, int], Awaitable[None]] | None


class ScanError(Exception):
    """Stops the scan with a message for the user."""


@dataclass
class Found:
    path: str  # relative to the root, POSIX
    size: int
    mtime: float


@dataclass(frozen=True)
class Scope:
    """The part of a music folder a small scan reads: the folders whose own files are looked
    at (`flat`), and those looked at with everything under them (`deep`; one that's gone
    takes its files with it). Paths from the music folder, '' for the folder itself."""

    flat: frozenset[str]
    deep: frozenset[str] = frozenset()

    def has(self, path: str) -> bool:
        """Whether a file (by its path) is in it."""
        parent = PurePosixPath(path).parent.as_posix()
        parent = "" if parent == "." else parent
        if parent in self.flat or "" in self.deep:
            return True
        while parent:
            if parent in self.deep:
                return True
            parent = parent.rpartition("/")[0]
        return False

    @classmethod
    def of(cls, params: dict[str, Any]) -> Scope:
        return cls(frozenset(params.get("flat") or {}), frozenset(params.get("deep") or []))


def walk(root: Path) -> list[Found]:
    """Every audio file under `root` (symlinks not followed)."""
    return walk_all(root).audio


def _is_lyrics(name: str) -> bool:
    lower = name.lower()
    return lower.endswith(LYRICSFILE) or Path(lower).suffix in (".lrc", ".txt")


@dataclass
class Walked:
    audio: list[Found]
    nfos: list[Found]
    images: list[Found]
    lyrics: dict[str, tuple[int, float]]  # each lyrics file's size and date, by its path
    videos: list[Found]
    dirs: dict[str, float] = field(default_factory=dict)  # each folder's date ('' the root's)


def _listed(root: Path, scope: Scope | None) -> Iterator[tuple[str, list[str]]]:
    """The folders to look in, each with its files' names: all of them, or a scope's."""
    if scope is None or "" in scope.deep:
        for folder, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            yield folder, files
        return
    for deep in sorted(scope.deep):
        for folder, dirs, files in os.walk(root / deep, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            yield folder, files
    for flat in sorted(scope.flat):
        if any(flat == d or flat.startswith(d + "/") for d in scope.deep):
            continue
        try:
            with os.scandir(root / flat) as entries:
                names = [e.name for e in entries if e.is_file(follow_symlinks=False)]
        except OSError:
            continue
        yield str(root / flat), names


def walk_all(root: Path, scope: Scope | None = None) -> Walked:
    """Every audio file, artist.nfo / album.nfo, folder image (cover.jpg, artist.jpg...) and
    video cover (cover.mp4...) under `root` (no symlinks), and the paths of lyrics files
    (.lrc, .txt, .lyricsfile.yaml). A video cover isn't a song, whatever its extension. With
    a `scope`, only what's in it."""
    audio: list[Found] = []
    nfos: list[Found] = []
    images: list[Found] = []
    videos: list[Found] = []
    lyrics: dict[str, tuple[int, float]] = {}
    seen: dict[str, float] = {}
    for folder, files in _listed(root, scope):
        if scope is None:
            try:
                at = Path(folder).relative_to(root).as_posix()
                seen["" if at == "." else at] = os.stat(folder).st_mtime
            except OSError:
                pass
        for name in sorted(files):
            if not name.startswith(".") and _is_lyrics(name):
                try:
                    st = (Path(folder) / name).lstat()
                except OSError:
                    continue
                at = (Path(folder) / name).relative_to(root).as_posix()
                lyrics[at] = (st.st_size, st.st_mtime)
                continue
            is_nfo = kind_of(name) is not None
            is_image = image_kind(name) is not None
            is_video = is_video_cover(name)
            if name.startswith(".") or not (
                is_nfo or is_image or is_video or Path(name).suffix.lower() in AUDIO_EXTENSIONS
            ):
                continue
            full = Path(folder) / name
            try:
                st = full.lstat()
            except OSError:
                continue
            if not full.is_file() or full.is_symlink():
                continue
            item = Found(full.relative_to(root).as_posix(), st.st_size, st.st_mtime)
            (nfos if is_nfo else images if is_image else videos if is_video else audio).append(item)
    return Walked(audio, nfos, images, lyrics, videos, seen)


def _read_nfos(root: Path, items: list[Found]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        try:
            kind, data = parse_nfo(root / item.path)
            out.append({"kind": kind, "data": data, "error": None})
        except NfoError as exc:
            out.append(
                {"kind": kind_of(PurePosixPath(item.path).name), "data": {}, "error": str(exc)}
            )
    return out


async def _scan_nfos(
    db: AsyncSession,
    server: Library,
    root: Path,
    nfos: list[Found],
    report: Report = None,
    folder_id: int | None = None,
    scope: Scope | None = None,
    tally: dict[str, int] | None = None,
) -> int:
    """Read new and changed .nfo files; forget the ones that are gone."""
    known = {
        path: (size, mtime)
        for path, size, mtime in (
            await db.execute(
                select(NfoFile.path, NfoFile.size, NfoFile.mtime).where(
                    within(NfoFile, server.id, folder_id)
                )
            )
        ).all()
        if scope is None or scope.has(path)
    }
    changed = [f for f in nfos if known.get(f.path) != (f.size, f.mtime)]
    for start in range(0, len(changed), BATCH):
        if report:
            await report(start, len(changed))
        batch = changed[start : start + BATCH]
        read = await asyncio.to_thread(_read_nfos, root, batch)
        rows = [
            {
                "library_id": server.id,
                "folder_id": folder_id,
                "path": f.path,
                "kind": info["kind"],
                "size": f.size,
                "mtime": f.mtime,
                "data": info["data"],
                "error": info["error"],
            }
            for f, info in zip(batch, read, strict=True)
        ]
        stmt = insert(NfoFile).values(rows)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[NfoFile.library_id, NfoFile.folder_id, NfoFile.path],
                set_={
                    c: stmt.excluded[c]
                    for c in rows[0]
                    if c not in ("library_id", "folder_id", "path")
                },
            )
        )
        await db.commit()
    present = {f.path for f in nfos}
    gone = [path for path in known if path not in present]
    _count(tally, len(changed) + len(gone))
    for start in range(0, len(gone), 1000):
        await db.execute(
            delete(NfoFile).where(
                within(NfoFile, server.id, folder_id), NfoFile.path.in_(gone[start : start + 1000])
            )
        )
    await db.commit()
    return len(nfos)


def _read(root: Path, item: Found, data_dir: Path, quick: bool = False) -> dict[str, Any]:
    try:
        info = read_file(root / item.path)
    except TagReadError as exc:
        return {
            "format": None,
            "duration_ms": None,
            "audio": None,
            "tags": {},
            "has_cover": False,
            "all_tags": None,
            "cover": None,
            "embedded_lyrics": None,
            "error": str(exc),
        }
    if quick:  # (The tags alone: the cover and the lyrics wait for the full read.)
        return {**info, "cover": None, "embedded_lyrics": None, "error": None}
    cover = cover_of(root / item.path, data_dir) if info["has_cover"] else None
    try:
        lyrics = of_text(embedded_lyrics.read(root / item.path))
    except embedded_lyrics.LyricsError:
        lyrics = None
    return {**info, "cover": cover, "embedded_lyrics": lyrics, "error": None}


Seen = dict[str, list[Any]]  # a song's lyrics files: {path: [size, mtime, kind]}


def lyrics_seen(
    root: Path,
    songs: list[str],
    lyrics: Mapping[str, tuple[int, float]] | Collection[str],
    before: Mapping[str, Seen | None] | None = None,
) -> dict[str, Seen]:
    """The lyrics files next to each song, with the kind of lyrics in each (songs without any
    are left out). A file whose size and date are as they were `before` isn't opened: its
    kind is the one read then."""
    out: dict[str, Seen] = {}
    stats = lyrics if isinstance(lyrics, Mapping) else None
    for song in songs:
        had = (before or {}).get(song) or {}
        seen: Seen = {}
        for suffix in SIDECARS:
            at = sidecar_path(song, suffix)
            if at not in lyrics:
                continue
            size, mtime = stats[at] if stats is not None else (-1, -1.0)
            old = had.get(at)
            if stats is not None and old and list(old[:2]) == [size, mtime]:
                seen[at] = list(old)
            else:
                seen[at] = [size, mtime, of_sidecar(root / at)]
        if seen:
            out[song] = seen
    return out


def lyrics_beside(
    root: Path, songs: list[str], lyrics: Mapping[str, tuple[int, float]] | Collection[str]
) -> dict[str, Kind]:
    """The best kind of lyrics in files next to each song (songs without any are left out)."""
    out: dict[str, Kind] = {}
    for song, seen in lyrics_seen(root, songs, lyrics).items():
        if (kind := best(*(one[2] for one in seen.values()))) is not None:
            out[song] = kind
    return out


def _read_all(
    root: Path, batch: list[Found], data_dir: Path, quick: bool = False
) -> list[dict[str, Any]]:
    with ThreadPoolExecutor(READERS) as pool:
        return list(pool.map(lambda f: _read(root, f, data_dir, quick), batch))


def _read_images(root: Path, items: list[Found], data_dir: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        try:
            data = (root / item.path).read_bytes()
        except OSError as exc:
            out.append({"sha1": None, "width": None, "height": None, "error": str(exc)})
            continue
        described = picture_info(data)
        if described.width is None:
            out.append(
                {
                    "sha1": described.sha1,
                    "width": None,
                    "height": None,
                    "error": "Not a picture Humpback can read.",
                }
            )
            continue
        thumbnail(data_dir, data, described.sha1)
        out.append(
            {
                "sha1": described.sha1,
                "width": described.width,
                "height": described.height,
                "error": None,
            }
        )
    return out


async def _scan_images(
    db: AsyncSession,
    server: Library,
    root: Path,
    images: list[Found],
    report: Report = None,
    folder_id: int | None = None,
    scope: Scope | None = None,
    tally: dict[str, int] | None = None,
) -> int:
    """Describe new and changed folder images (cover.jpg, artist.jpg...); forget gone ones.
    A picture written again as it was (the same content, a new date) is kept up to date here
    but isn't counted as a change: the library shows it as it did, so it isn't built again."""
    data_dir = get_settings().data_dir
    rows_known = (
        await db.execute(
            select(
                FolderImage.path,
                FolderImage.size,
                FolderImage.mtime,
                FolderImage.sha1,
                FolderImage.error,
            ).where(within(FolderImage, server.id, folder_id))
        )
    ).all()
    known = {
        path: (size, mtime)
        for path, size, mtime, _, _ in rows_known
        if scope is None or scope.has(path)
    }
    content = {path: (sha1, error) for path, _, _, sha1, error in rows_known if path in known}
    changed = [f for f in images if known.get(f.path) != (f.size, f.mtime)]
    same = 0
    for start in range(0, len(changed), BATCH):
        if report:
            await report(start, len(changed))
        batch = changed[start : start + BATCH]
        read = await asyncio.to_thread(_read_images, root, batch, data_dir)
        rows = [
            {
                "library_id": server.id,
                "folder_id": folder_id,
                "path": f.path,
                "kind": image_kind(PurePosixPath(f.path).name) or "cover",
                "size": f.size,
                "mtime": f.mtime,
                **info,
            }
            for f, info in zip(batch, read, strict=True)
        ]
        same += sum(
            1
            for f, info in zip(batch, read, strict=True)
            if f.path in content and content[f.path] == (info["sha1"], info["error"])
        )
        stmt = insert(FolderImage).values(rows)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[FolderImage.library_id, FolderImage.folder_id, FolderImage.path],
                set_={
                    c: stmt.excluded[c]
                    for c in rows[0]
                    if c not in ("library_id", "folder_id", "path")
                },
            )
        )
        await db.commit()
    present = {f.path for f in images}
    gone = [path for path in known if path not in present]
    _count(tally, len(changed) - same + len(gone))
    for start in range(0, len(gone), 1000):
        await db.execute(
            delete(FolderImage).where(
                within(FolderImage, server.id, folder_id),
                FolderImage.path.in_(gone[start : start + 1000]),
            )
        )
    await db.commit()
    return len(images)


VIDEO_MAX = 80 * 1024 * 1024  # bytes: bigger video covers aren't kept (or shown)


def video_folder(data_dir: Path, library_id: int) -> Path:
    return data_dir / "video-covers" / str(library_id)


def _stored_name(path: str, folder_id: int | None = None) -> str:
    """The copy's name: from the path (a new file there replaces it) and the folder it's
    under, with its extension."""
    named = path if folder_id is None else f"{folder_id}:{path}"
    digest = hashlib.sha1(named.encode(), usedforsecurity=False).hexdigest()
    return f"{digest}{PurePosixPath(path).suffix.lower()}"


def _copy_videos(
    root: Path, folder: Path, items: list[Found], folder_id: int | None = None
) -> list[dict[str, Any]]:
    folder.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for item in items:
        if item.size > VIDEO_MAX:
            out.append({"stored": None, "error": "Too big to show (over 80 MB)."})
            continue
        name = _stored_name(item.path, folder_id)
        part = folder / f"{name}.part"
        try:
            shutil.copyfile(root / item.path, part)
            part.replace(folder / name)
        except OSError as exc:
            part.unlink(missing_ok=True)
            out.append({"stored": None, "error": str(exc)})
            continue
        out.append({"stored": name, "error": None})
    return out


async def scan_videos(
    db: AsyncSession,
    server: Library,
    root: Path,
    videos: list[Found],
    folder_id: int | None = None,
    scope: Scope | None = None,
    tally: dict[str, int] | None = None,
) -> int:
    """Copy new and changed video covers to DATA_DIR (where the web app can stream them from);
    forget gone ones (and their copies)."""
    folder = video_folder(get_settings().data_dir, server.id)
    known = {
        v.path: v
        for v in await db.scalars(
            select(FolderVideo).where(within(FolderVideo, server.id, folder_id))
        )
        if scope is None or scope.has(v.path)
    }
    changed = [
        f
        for f in videos
        if f.path not in known or (known[f.path].size, known[f.path].mtime) != (f.size, f.mtime)
    ]
    copied = await asyncio.to_thread(_copy_videos, root, folder, changed, folder_id)
    for f, info in zip(changed, copied, strict=True):
        stmt = insert(FolderVideo).values(
            library_id=server.id,
            folder_id=folder_id,
            path=f.path,
            size=f.size,
            mtime=f.mtime,
            **info,
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[FolderVideo.library_id, FolderVideo.folder_id, FolderVideo.path],
                set_={"size": f.size, "mtime": f.mtime, **info},
            )
        )
    present = {f.path for f in videos}
    _count(tally, len(changed) + sum(1 for path in known if path not in present))
    for path, video in known.items():
        if path not in present:
            if video.stored:
                (folder / video.stored).unlink(missing_ok=True)
            await db.delete(video)
    await db.commit()
    return len(videos)


async def _scan_lyrics(
    db: AsyncSession,
    server: Library,
    root: Path,
    songs: list[str],
    lyrics: dict[str, tuple[int, float]],
    folder_id: int | None = None,
    scope: Scope | None = None,
    tally: dict[str, int] | None = None,
) -> int:
    """Each song's kind of lyrics: the best of its tags' and the files next to it (looked at
    on every scan: a .lrc added next to a song doesn't change the song; but only a lyrics
    file that's new or changed is opened). Returns how many have lyrics."""
    rows = (
        await db.execute(
            select(
                MediaFile.id, MediaFile.path, MediaFile.embedded_lyrics, MediaFile.lyrics,
                MediaFile.lyrics_seen,
            ).where(within(MediaFile, server.id, folder_id))
        )
    ).all()  # fmt: skip
    if scope is not None:
        rows = [row for row in rows if scope.has(row[1])]
    before = {path: seen for _, path, _, _, seen in rows}
    beside = await asyncio.to_thread(lyrics_seen, root, songs, lyrics, before)
    changed = []
    with_lyrics = 0
    for file_id, path, embedded, current, seen_before in rows:
        seen = beside.get(path)
        found = [one[2] for one in (seen or {}).values()]
        kind = best(*found, embedded)
        with_lyrics += kind is not None
        if kind != current or seen != seen_before:
            changed.append({"id": file_id, "lyrics": kind, "lyrics_seen": seen})
    for start in range(0, len(changed), 1000):
        await db.execute(update(MediaFile), changed[start : start + 1000])
    await db.commit()
    _count(tally, len(changed))
    return with_lyrics


def _count(tally: dict[str, int] | None, more: int) -> None:
    if tally is not None:
        tally["changed"] = tally.get("changed", 0) + more


def _reporter(
    db: AsyncSession, scan: FileScan, folder_id: int | None, step: str
) -> Callable[[int, int], Awaitable[None]]:
    """`folder`, in the progress: the music folder being read (none for a Plex server's)."""

    async def report(done: int, total: int) -> None:
        await check_stop(db, FileScan, scan.id)
        progress: dict[str, int | str] = {"step": step, "done": done, "total": total}
        if folder_id is not None:
            progress["folder"] = folder_id
        scan.progress = progress
        scan.updated_at = dt.datetime.now(dt.UTC)
        await db.commit()

    return report


@dataclass
class Place:
    """One folder to scan: its files' rows' folder (None: a Plex server's one), where it is
    for the worker, and the path its tracks' files are under in the library (Plex's path to
    it; for a folder of our own, the folder's own)."""

    folder_id: int | None
    root: str
    shown: str

    def track_path(self, relative: str) -> str:
        return str(PurePosixPath(self.shown) / relative)


async def places(db: AsyncSession, server: Library, only: int | None = None) -> list[Place]:
    """The folders a scan of a server reads: its music folders (or the one asked for), or a
    Plex server's mapped one."""
    if server.kind != own_library.KIND:
        if not (server.library_path_prefix and server.local_path_prefix):
            return []
        return [Place(None, server.local_path_prefix, server.library_path_prefix)]
    return [
        Place(folder.id, folder.path, folder.path)
        for folder in await music_folders.of(db, server.id)
        if only is None or folder.id == only
    ]


def _summed(all_stats: list[dict[str, int]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for stats in all_stats:
        for key, value in stats.items():
            out[key] = value if key == "matched" else out.get(key, 0) + value
    return out


class _Took:
    """How long each step of a scan took, in whole seconds, kept with its numbers
    (`took_walk`, `took_library`...): where a slow scan's time goes."""

    def __init__(self) -> None:
        self.at = time.monotonic()
        self.steps: dict[str, int] = {}

    def step(self, name: str) -> None:
        now = time.monotonic()
        self.steps[f"took_{name}"] = self.steps.get(f"took_{name}", 0) + round(now - self.at)
        self.at = now


async def run_scan(db: AsyncSession, scan_id: int) -> None:
    scan = await db.get(FileScan, scan_id)
    if scan is None or scan.status != "queued":
        return
    server = await db.get(Library, scan.library_id)
    now = dt.datetime.now(dt.UTC)
    scan.status = "running"
    scan.started_at = now
    scan.updated_at = now
    await db.commit()
    write_after = False
    try:
        todo = await places(db, server, scan.folder_id) if server else []
        if server is None or not todo:
            raise ScanError("Set up the music folder first (Settings → Library).")
        # (Every folder is looked at before any is read: one that isn't mounted would
        # otherwise take its tracks out of the library.)
        for place in todo:
            root = Path(place.root)
            if not await asyncio.to_thread(root.is_dir):
                raise ScanError(f"{root} doesn't exist in the worker container. {MOUNT_HINT}")
            if await asyncio.to_thread(is_empty, root):
                raise ScanError(f"{root} is empty in the worker container. {MOUNT_HINT}")
        scope = Scope.of(scan.params) if scan.kind == look.KIND else None
        # (A first read can be quick: the tags alone, to build the library from.)
        quick = scope is None and bool(scan.params.get("quick"))
        stats = _summed(
            [await _scan(db, scan, server, place, scope, quick=quick) for place in todo]
        )
        if server.kind == own_library.KIND and (scope is None or stats.get("changed")):
            took = _Took()
            from humpback import take_in

            # (Settings changed while this ran are applied again, once.)
            for _ in range(2):
                settings = await own_library.applied(db)
                # A library of our own: the files just read are the library.
                built = await own_library.build(db, server)
                stats |= {f"library_{k}": v for k, v in built.items()}
                took.step("library")
                # (What's taken in from lookups and paired servers lies on top of the tags.)
                await take_in.settle(db, server)
                took.step("metadata")
                if not quick:
                    stats["covers_kept"] = await own_library.keep_covers(
                        db, server, get_settings().data_dir
                    )
                    took.step("covers")
                if await own_library.applied(db) == settings:
                    break
            stats |= took.steps
            if stats.get("library_removed"):
                # A track that's gone from the folder may be one a paired server shares:
                # their catalogues are gone through again, so it's played from there.
                from humpback.db.models import PeerLibrary
                from humpback.worker import enqueue_shared_library

                for peer_id in list(await db.scalars(select(PeerLibrary.peer_id))):
                    await enqueue_shared_library(peer_id, always=True)
        scan.stats = stats
        scan.status = "succeeded"
        # (What the library knows, written into the files when that's what's chosen: once
        # this scan is saved.)
        write_after = (
            server.kind == own_library.KIND
            and not quick
            and bool(scope is None or stats.get("changed"))
        )
    except JobStopped:
        await db.rollback()
        scan = await db.get(FileScan, scan_id, populate_existing=True) or scan
        scan.status = "failed"
        scan.error = "Stopped. The files read so far are kept; the next scan reads the rest."
    except Exception as exc:
        if not isinstance(exc, ScanError):
            log.exception("scan %s failed", scan_id)
        await db.rollback()
        failed = await db.get(FileScan, scan_id, populate_existing=True)
        if failed is None:
            return
        scan = failed
        scan.status = "failed"
        scan.error = (
            str(exc) if isinstance(exc, ScanError) else "Unexpected error; see the worker log."
        )
        # (Not asked for again by itself the same way: the look waits for something else to
        # change, the first full read for the schedule. The admins are told.)
        scan.params = {**scan.params, "gave_up": scan.params.get("looked", True)}
        await _tell_stuck(db, scan)
    else:
        await notifications.unstuck(db, _stuck_key(scan.folder_id))
    finished = dt.datetime.now(dt.UTC)
    scan.finished_at = finished
    scan.updated_at = finished
    await db.commit()
    if write_after:
        from humpback.worker import enqueue_write_known_tags

        await enqueue_write_known_tags("after")


def _stuck_key(folder_id: int | None) -> str:
    """The notification for a folder's scans (a scan of them all fixes every folder's)."""
    return f"scan:{folder_id}" if folder_id is not None else "scan:"


async def _tell_stuck(db: AsyncSession, scan: FileScan) -> None:
    """A scan of the library's own folders failed: the admins are told, and when it's tried
    again."""
    server = await db.get(Library, scan.library_id)
    if server is None or server.kind != own_library.KIND:
        return
    folder = await db.get(MusicFolder, scan.folder_id) if scan.folder_id is not None else None
    name = (folder.name or folder.path) if folder is not None else "the music folders"
    again = (
        "Humpback reads it again once something in it changes, or at the next full scan."
        if scan.params.get("by") == "look"
        else "Humpback tries again at the next scheduled scan, or when you scan it."
    )
    await notifications.stuck(
        db,
        f"scan:{scan.folder_id}" if scan.folder_id is not None else "scan:all",
        f"Scanning {name} failed",
        f"{scan.error} {again}",
        "/settings/common/library/folders",
    )


async def _scan(
    db: AsyncSession,
    scan: FileScan,
    server: Library,
    place: Place,
    scope: Scope | None = None,
    *,
    quick: bool = False,
) -> dict[str, int]:
    """Read a folder's files: all of them, or a `scope`'s (what's outside it is left as it
    is). `changed` in the numbers is how much was found new, changed or gone. `quick`: the
    music files' tags alone (marked -READER, so the next full scan reads them again); no
    lyrics, .nfo files, pictures or videos."""
    reader = -READER if quick else READER
    folder_id = place.folder_id
    took = _Took()
    # (A folder read for the first time: its files were there already, none has arrived.)
    had = select(MediaFile.id).where(within(MediaFile, server.id, folder_id)).limit(1)
    first = await db.scalar(had) is None
    root = await asyncio.to_thread(Path(place.root).resolve)
    walked = await asyncio.to_thread(walk_all, root, scope)
    took.step("walk")
    files, nfos, images, lyrics = walked.audio, walked.nfos, walked.images, walked.lyrics
    known = {
        path: (size, mtime, reader)
        for path, size, mtime, reader in (
            await db.execute(
                select(MediaFile.path, MediaFile.size, MediaFile.mtime, MediaFile.reader).where(
                    within(MediaFile, server.id, folder_id)
                )
            )
        ).all()
        if scope is None or scope.has(path)
    }
    # Plex's tracks by file path, to match files to them.
    tracks = {
        path: key
        for path, key in (
            await db.execute(
                select(Track.file_path, Track.item_key).where(
                    Track.library_id == server.id, Track.file_path.is_not(None)
                )
            )
        ).all()
    }
    stats = {"files": len(files), "read": 0, "unchanged": 0, "removed": 0, "errors": 0}
    report = _reporter(db, scan, folder_id, STEPS["files"])
    await report(0, len(files))

    # (Read quickly before: read again, unless this read is quick too.)
    changed = [
        f
        for f in files
        if (k := known.get(f.path)) is None
        or k[:2] != (f.size, f.mtime)
        or k[2] not in (READER, reader)
    ]
    stats["unchanged"] = len(files) - len(changed)
    arrived = [f.path for f in changed if f.path not in known]
    for start in range(0, len(changed), BATCH):
        await report(stats["unchanged"] + stats["read"], len(files))
        batch = changed[start : start + BATCH]
        read = await asyncio.to_thread(_read_all, root, batch, get_settings().data_dir, quick)
        rows = [
            {
                "library_id": server.id,
                "folder_id": folder_id,
                "path": f.path,
                "size": f.size,
                "mtime": f.mtime,
                "format": info["format"],
                "duration_ms": info["duration_ms"],
                "audio": info["audio"],
                "tags": info["tags"],
                "all_tags": info["all_tags"],
                "has_cover": info["has_cover"],
                "cover": info["cover"],
                "embedded_lyrics": info["embedded_lyrics"],
                "reader": reader,
                "error": info["error"],
                # (Read again because it changed: an error ignored before counts again.)
                "error_ignored": False,
                "item_key": tracks.get(place.track_path(f.path)),
            }
            for f, info in zip(batch, read, strict=True)
        ]
        stmt = insert(MediaFile).values(rows)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[MediaFile.library_id, MediaFile.folder_id, MediaFile.path],
                set_={
                    c: stmt.excluded[c]
                    for c in rows[0]
                    if c not in ("library_id", "folder_id", "path")
                },
            )
        )
        stats["read"] += len(batch)
        stats["errors"] += sum(1 for info in read if info["error"])
        await db.commit()

    # Files that are gone, and matches for unchanged files (Plex may have new tracks).
    present = {f.path for f in files}
    gone = [path for path in known if path not in present]
    for start in range(0, len(gone), 1000):
        await db.execute(
            delete(MediaFile).where(
                within(MediaFile, server.id, folder_id),
                MediaFile.path.in_(gone[start : start + 1000]),
            )
        )
    stats["removed"] = len(gone)
    tally = {"changed": stats["read"] + len(gone)}
    if arrived and not first and not quick and folder_id is not None:
        folder = await db.get(MusicFolder, folder_id)
        if folder is not None and (noted := await arrivals.record(db, folder, arrived)):
            stats["arrived"] = noted
    took.step("files")
    if quick:
        if folder_id is not None:
            await look.keep(db, folder_id, walked.dirs)
        await _match(db, scan, server, place, tracks, stats)
        took.step("matching")
        return stats | took.steps
    # The steps after the tags (on a first scan, the pictures can take a while).
    await _reporter(db, scan, folder_id, STEPS["lyrics"])(0, 0)
    stats["lyrics"] = await _scan_lyrics(
        db, server, root, [f.path for f in files], lyrics, folder_id, scope, tally
    )
    took.step("lyrics")
    stats["nfo"] = await _scan_nfos(
        db,
        server,
        root,
        nfos,
        _reporter(db, scan, folder_id, STEPS["nfo"]),
        folder_id,
        scope,
        tally,
    )
    stats["images"] = await _scan_images(
        db,
        server,
        root,
        images,
        _reporter(db, scan, folder_id, STEPS["images"]),
        folder_id,
        scope,
        tally,
    )
    took.step("pictures")
    stats["videos"] = await scan_videos(db, server, root, walked.videos, folder_id, scope, tally)
    if folder_id is not None:
        if scope is None:
            await look.keep(db, folder_id, walked.dirs)
        elif not tally["changed"]:
            # Read and found as the library has it: these folders are settled. (After a
            # change they're read once more first, in case files were still arriving.)
            await look.settle(db, folder_id, scan.params)
    await _match(db, scan, server, place, tracks, stats)
    took.step("matching")
    return stats | took.steps | ({"changed": tally["changed"]} if scope is not None else {})


async def _match(
    db: AsyncSession,
    scan: FileScan,
    server: Library,
    place: Place,
    tracks: Mapping[str | None, int],
    stats: dict[str, int],
) -> None:
    """Matches for the files not matched to Plex's tracks yet (Plex may have new ones)."""
    folder_id = place.folder_id
    await _reporter(db, scan, folder_id, STEPS["matching"])(0, 0)
    unmatched = (
        await db.execute(
            select(MediaFile.id, MediaFile.path).where(
                within(MediaFile, server.id, folder_id), MediaFile.item_key.is_(None)
            )
        )
    ).all()
    matches = [
        {"id": file_id, "item_key": key}
        for file_id, path in unmatched
        if (key := tracks.get(place.track_path(path))) is not None
    ]
    for start in range(0, len(matches), 1000):
        await db.execute(update(MediaFile), matches[start : start + 1000])
    await db.commit()
    stats["matched"] = (
        await db.scalar(
            select(func.count()).where(
                MediaFile.library_id == server.id, MediaFile.item_key.is_not(None)
            )
        )
        or 0
    )
