"""Lyrics for music files (server owners): looked up on LRCLIB by the worker, then written as
an edit (previewed first, undoable) next to each song, as `.lrc` (synced to the music) or
`.txt` (plain), which Plex and Plexamp read, as a Lyricsfile (`.lyricsfile.yaml`, word-synced
when LRCLIB has that), and/or into the file's tags.

A lookup job (`FileScan`, kind "lyrics") covers the whole library or some albums. For each
file it records in `track_lyrics` what LRCLIB has and which lyrics the file already has, so
the preview and the edit can be worked out without touching the music folder.

Changes use four fields: "lrc", "txt" and "lyricsfile" (the file next to the song; the
change's `path` is that file) and "lyrics" (in the song's tags). Their old and new values
are the text (None: no lyrics), checked before anything is replaced, as for tags.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import httpx
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders
from humpback.config import Settings
from humpback.db.instance import get_services_off
from humpback.db.models import (
    FileScan,
    Library,
    MediaFile,
    TagChange,
    TagChangeSet,
    Track,
    TrackLyrics,
)
from humpback.jobs import JobStopped, check_stop
from humpback.music_folders import Roots
from humpback.plugins import asking as plugin_asking
from humpback.plugins import run as plugin_run
from humpback.plugins import store as plugin_store
from humpback.tags import embedded_lyrics, lrclib
from humpback.tags.lyrics_kinds import LYRICSFILE, SIDECARS, best, of_sidecar, of_text
from humpback.tags.lyrics_kinds import sidecar_path as sidecar
from humpback.tags.read import LYRICS_READER
from humpback.tags.rename import MoveError, _within

log = logging.getLogger(__name__)

FIELDS = ("lrc", "txt", "lyricsfile", "lyrics")
MAX_ERRORS = 5  # LRCLIB errors in a row before the job stops (the rest wait for next time)
LOOK_AGAIN_AFTER = dt.timedelta(days=30)  # songs LRCLIB didn't have
# Which songs a lookup asks LRCLIB about:
# - new: never looked up (and, after LOOK_AGAIN_AFTER, those it didn't have);
# - missing: songs without lyrics, in their files or found before, however recently tried;
# - unsynced: songs without synced lyrics (plain ones too: LRCLIB may have them synced now);
# - all: every song.
LookupMode = Literal["new", "missing", "unsynced", "all"]
FOUND = ("synced", "plain", "instrumental")  # TrackLyrics statuses with something to write
MAX_TEXT = 1_000_000  # a word-synced Lyricsfile is long


@dataclass(frozen=True)
class Destinations:
    """Where lyrics are written."""

    sidecar: bool = True  # .lrc (synced) or .txt (plain) next to the song
    lyricsfile: bool = False  # .lyricsfile.yaml next to the song
    embedded: bool = False  # the plain text in the song's tags


_TIME = re.compile(r"\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]")
_META = re.compile(r"^\[[a-z]+:[^\]]*\]$", re.IGNORECASE)


@dataclass(frozen=True)
class Sources:
    """Where lyrics are looked up: LRCLIB (unless it's switched off), then each lyrics plugin
    that's on, in turn, for a track LRCLIB has nothing for."""

    lrclib: bool = True
    plugins: tuple[plugin_store.Active, ...] = ()

    @property
    def any(self) -> bool:
        return self.lrclib or bool(self.plugins)


async def sources(db: AsyncSession, settings: Settings) -> Sources:
    return Sources(
        lrclib="lrclib" not in await get_services_off(db),
        plugins=tuple(await plugin_store.active(db, settings, "lyrics")),
    )


class LookupStopped(Exception):
    pass


class LookupCancelled(LookupStopped):
    """Stopped on request, throwing away what this lookup found (and, with `undo`, taking
    out what it wrote)."""

    def __init__(self, message: str, *, undo: bool) -> None:
        super().__init__(message)
        self.undo = undo


def normalise(text: str | None) -> str | None:
    """Lyrics as compared and written: Unix line ends, no space around them."""
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return cleaned[:MAX_TEXT] or None


def without_times(lrc: str | None) -> str | None:
    """Synced (LRC) lyrics as plain text: times and [ar:...] header lines removed."""
    lines = []
    for line in (lrc or "").splitlines():
        if _META.match(line.strip()):
            continue
        lines.append(_TIME.sub("", line).strip())
    return normalise("\n".join(lines))


# --- looking up (worker) ---------------------------------------------------------------------


def _read_text(root: Path, relative: str) -> str | None:
    path = root / relative
    if path.is_symlink() or not path.is_file():
        return None
    try:
        return normalise(path.read_text("utf-8", errors="replace"))
    except OSError:
        return None


def _existing(root: Path, media_path: str) -> dict[str, Any]:
    """The lyrics a song has (next to it and in its tags), and whether its tags can hold some."""
    path = root / media_path
    try:
        embedded = normalise(embedded_lyrics.read(path))
    except embedded_lyrics.LyricsError:
        embedded = None
    return {
        "existing_lrc": _read_text(root, sidecar(media_path, ".lrc")),
        "existing_txt": _read_text(root, sidecar(media_path, ".txt")),
        "existing_lyricsfile": _read_text(root, sidecar(media_path, LYRICSFILE)),
        "existing_embedded": embedded,
        "embeddable": embedded_lyrics.embeddable(path),
    }


def lyrics_kind(root: Path, media_path: str) -> tuple[str | None, str | None]:
    """(the best kind of lyrics a song has anywhere, the kind in its tags) - worker."""
    try:
        embedded = of_text(embedded_lyrics.read(root / media_path))
    except embedded_lyrics.LyricsError:
        embedded = None
    beside = [
        of_sidecar(root / sidecar(media_path, suffix))
        for suffix in SIDECARS
        if (root / sidecar(media_path, suffix)).is_file()
    ]
    return best(embedded, *beside), embedded


async def _scope(db: AsyncSession, library_id: int, params: dict[str, Any]) -> list[MediaFile]:
    query = select(MediaFile).where(MediaFile.library_id == library_id)
    albums = [int(k) for k in params.get("albums") or []]
    if albums:
        query = query.join(
            Track,
            (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
        ).where(Track.album_item_key.in_(albums))
    return list(await db.scalars(query.order_by(MediaFile.path)))


def _due(
    row: tuple[str, dt.datetime] | None,
    mode: LookupMode,
    now: dt.datetime,
    has: str | None = None,
) -> bool:
    """Whether to ask LRCLIB about a song: `row` is what an earlier lookup found (status,
    when), `has` the best lyrics the file has already (word, synced, plain, instrumental)."""
    status = row[0] if row else None
    if mode == "all":
        return True
    if mode == "missing":
        return has is None and status not in FOUND
    if mode == "unsynced":
        return has not in ("word", "synced", "instrumental") and status not in (
            "synced",
            "instrumental",
        )
    if row is None or status == "error":
        return True
    return status in ("none", "untagged") and now - row[1] > LOOK_AGAIN_AFTER


def lookup_mode(params: dict[str, Any]) -> LookupMode:
    """A job's mode (jobs from before modes had `again`: every song, or new ones)."""
    mode = params.get("mode")
    if mode in ("new", "missing", "unsynced", "all"):
        return mode  # type: ignore[no-any-return]
    return "all" if params.get("again") else "new"


async def _lyrics_had(root: Path, media: MediaFile) -> str | None:
    """The best lyrics a file has: as its last scan counted them, or (scanned before lyrics
    were counted) read now."""
    if media.reader >= LYRICS_READER:
        return media.lyrics
    best_kind, _embedded = await asyncio.to_thread(lyrics_kind, root, media.path)
    return best_kind


WRITE_BATCH = 50  # songs written at a time while looking up


async def run_lookup(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, job_id: int
) -> None:
    """Look up the job's songs on LRCLIB. With `params["write"]` (where to, whether to
    replace), also write what's found as it goes: one edit for the whole job, changes
    recorded and written 50 songs at a time, so a long lookup that stops has written what
    it found so far. Songs looked up before are written too (without asking LRCLIB again)."""
    job = await db.get(FileScan, job_id)
    if job is None or job.status != "queued" or job.kind != "lyrics":
        return
    now = dt.datetime.now(dt.UTC)
    job.status, job.started_at, job.updated_at = "running", now, now
    await db.commit()
    server: Library | None = None
    change_set: TagChangeSet | None = None
    undo = False  # cancelled, taking out what was written
    touched: set[tuple[int | None, str]] = set()
    try:
        server = await db.get(Library, job.library_id)
        if server is None or not server.local_path_prefix:
            raise LookupStopped("Set up the music folder first (Settings → Library).")
        roots = await music_folders.resolved(db, server)
        asked = await sources(db, settings)
        write = job.params.get("write")
        if write:
            if not server.tag_editing:
                raise LookupStopped('Turn on "Allow changing files" first (Settings → Library).')
            change_set = TagChangeSet(
                library_id=server.id,
                user_id=job.params.get("user_id"),
                kind="edit",
                description=describe(write, job.params.get("albums") or [], as_found=True),
                status="running",
            )
            db.add(change_set)
            await db.flush()
            job.params = {**job.params, "applied_set_id": change_set.id}
            await db.commit()
        files = await _scope(db, job.library_id, job.params)
        # By server, not by the files' ids: a library can have more files than a query can
        # take parameters (65,535).
        known = {
            file_id: (status, at)
            for file_id, status, at in (
                await db.execute(
                    select(
                        TrackLyrics.media_file_id, TrackLyrics.status, TrackLyrics.looked_up_at
                    ).where(TrackLyrics.library_id == job.library_id)
                )
            ).all()
        }
        mode = lookup_mode(job.params)
        due = set()
        for f in files:
            has = (
                await _lyrics_had(roots.of(f.folder_id), f)
                if mode in ("missing", "unsynced")
                else None
            )
            if _due(known.get(f.id), mode, now, has):
                due.add(f.id)
        # Writing: every song (those found before are written as they come); else the due ones.
        songs = files if change_set is not None else [f for f in files if f.id in due]
        progress = {"done": 0, "total": len(songs), "looked_up": 0, "written": 0}
        job.progress = dict(progress)
        await db.commit()
        errors = 0
        for start in range(0, len(songs), WRITE_BATCH if change_set is not None else 20):
            batch = songs[start : start + (WRITE_BATCH if change_set is not None else 20)]
            for media in batch:
                if media.id not in due:
                    continue
                await _check_stop(db, job.id)
                row, failed = await look_up(
                    http, settings, roots.of(media.folder_id), media, db=db, asked=asked
                )
                errors = errors + 1 if failed else 0
                await keep(db, row)
                progress["looked_up"] += 1
                if errors >= MAX_ERRORS:
                    raise LookupStopped(
                        f"Stopped: {row['error']} Tracks looked up so far are kept"
                        + (" and written" if change_set is not None else "")
                        + "; look again later for the rest."
                    )
            await _check_stop(db, job.id)
            if change_set is not None:
                assert write is not None
                if not await _still_editable(db, server.id):
                    raise LookupStopped(
                        "Stopped: writing to the files was turned off. What was found so far "
                        "is kept, and what was written is in the edit history."
                    )
                # (Read-only folders' tracks are looked up, and not written.)
                shut = await music_folders.locked(db, server)
                progress["written"] += await add_changes(
                    db,
                    change_set.id,
                    server.id,
                    list(job.params.get("albums") or []),
                    _destinations(write),
                    bool(write.get("overwrite")),
                    file_ids=[m.id for m in batch if m.folder_id not in shut],
                )
                await music_folders.refuse_locked(db, change_set.id, shut)
                await db.commit()
                await apply_lyrics(db, roots, server, change_set.id, touched)
            progress["done"] += len(batch)
            job.progress = dict(progress)
            job.updated_at = dt.datetime.now(dt.UTC)
            await db.commit()
        job.status = "succeeded"
    except Exception as exc:
        if isinstance(exc, JobStopped):  # its edit was stopped from the edit history
            exc = LookupStopped("Stopped from the edit history. What it found is kept.")
        if not isinstance(exc, LookupStopped):
            log.exception("lyrics lookup %s failed", job_id)
        try:
            await db.commit()  # keep what was found
        except Exception:
            await db.rollback()  # the database refused something: what was saved is kept
        failed_job = await db.get(FileScan, job_id, populate_existing=True)
        if failed_job is None:
            return
        job = failed_job
        job.status = "failed"
        job.error = (
            str(exc) if isinstance(exc, LookupStopped) else "Unexpected error; see the worker log."
        )
        if isinstance(exc, LookupCancelled):
            await discard(db, job)
            undo = exc.undo
    job.finished_at = job.updated_at = dt.datetime.now(dt.UTC)
    await db.commit()
    if change_set is not None and server is not None:
        await _finish_edit(db, http, settings, server, job, change_set.id, touched)
        if undo:
            await undo_edit(db, change_set.id, job.params.get("user_id"))


def _destinations(write: dict[str, Any]) -> Destinations:
    return Destinations(
        sidecar=bool(write.get("sidecar")),
        lyricsfile=bool(write.get("lyricsfile")),
        embedded=bool(write.get("embedded")),
    )


def describe(write: dict[str, Any], albums: list[Any], *, as_found: bool = False) -> str:
    to = _destinations(write)
    places = [
        name
        for name, chosen in (
            (".lrc / .txt", to.sidecar),
            (".lyricsfile.yaml", to.lyricsfile),
            ("tags", to.embedded),
        )
        if chosen
    ]
    scope = f"{len(albums)} {'album' if len(albums) == 1 else 'albums'}" if albums else "library"
    found = ", as found" if as_found else ""
    return f"Lyrics from LRCLIB ({', '.join(places)}; {scope}{found})"


async def _still_editable(db: AsyncSession, library_id: int) -> bool:
    return bool(await db.scalar(select(Library.tag_editing).where(Library.id == library_id)))


async def _finish_edit(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    server: Library,
    job: FileScan,
    set_id: int,
    touched: set[tuple[int | None, str]],
) -> None:
    """Close the edit written along the way (dropped if it wrote nothing)."""
    await close_edit(db, job, set_id)


async def close_edit(db: AsyncSession, job: FileScan, set_id: int) -> bool:
    """Set the status of the edit a lookup wrote along the way from its changes' (dropped
    when it wrote nothing). Returns whether it wrote anything."""
    change_set = await db.get(TagChangeSet, set_id)
    if change_set is None:
        return False
    rows = await db.execute(
        select(TagChange.status, func.count())
        .where(TagChange.change_set_id == set_id)
        .group_by(TagChange.status)
    )
    counts: dict[str, int] = {status: n for status, n in rows.all()}
    if not counts:
        await db.delete(change_set)
        job.params = {k: v for k, v in job.params.items() if k != "applied_set_id"}
        await db.commit()
        return False
    statuses = set(counts)
    change_set.status = (
        "applied"
        if statuses == {"applied"}
        else "failed"
        if "applied" not in statuses
        else "partial"
    )
    change_set.applied_at = change_set.updated_at = dt.datetime.now(dt.UTC)
    await db.commit()
    return True


# --- stopping and cancelling ----------------------------------------------------------------

STOP_MESSAGES = {
    "stop": "Stopped. What it found is kept, and what it wrote stays written.",
    "cancel": "Cancelled: the lyrics it found were thrown away.",
    "undo": "Cancelled: the lyrics it found were thrown away, and the ones it wrote are being "
    "taken out again.",
}


def stop_request(params: dict[str, Any]) -> str | None:
    """ "stop", "cancel" or "undo" (cancel, and take out what was written), if asked."""
    request = params.get("stop")
    return request if request in STOP_MESSAGES else None


async def _check_stop(db: AsyncSession, job_id: int) -> None:
    """Stop when asked to (from the page), checked before every song."""
    params = await db.scalar(select(FileScan.params).where(FileScan.id == job_id))
    request = stop_request(params or {})
    if request == "stop":
        raise LookupStopped(STOP_MESSAGES["stop"])
    if request in ("cancel", "undo"):
        raise LookupCancelled(STOP_MESSAGES[request], undo=request == "undo")


async def discard(db: AsyncSession, job: FileScan) -> int:
    """Throw away the lyrics a lookup found (looked up since it started; only one lookup
    runs on a server at a time). Returns how many. Caller commits."""
    if job.started_at is None:
        return 0
    result = await db.execute(
        delete(TrackLyrics).where(
            TrackLyrics.library_id == job.library_id, TrackLyrics.looked_up_at >= job.started_at
        )
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def undo_edit(
    db: AsyncSession, set_id: int, user_id: int | None, *, why: str = "a cancelled lyrics lookup"
) -> int | None:
    """Take out what an edit wrote: a new edit putting back what was there before (like
    undo in the history, but in one statement however big). Returns its id, if anything
    was written."""
    from humpback.worker import enqueue_tag_changes  # the worker imports this module

    original = await db.get(TagChangeSet, set_id)
    if original is None:
        return None
    applied = await db.scalar(
        select(func.count()).where(TagChange.change_set_id == set_id, TagChange.status == "applied")
    )
    if not applied:
        return None
    undo = TagChangeSet(
        library_id=original.library_id,
        user_id=user_id,
        kind="undo",
        description=f"Undid {applied} {'change' if applied == 1 else 'changes'} ({why})",
    )
    db.add(undo)
    await db.flush()
    await db.execute(
        text(
            """
            INSERT INTO tag_changes (change_set_id, media_file_id, folder_id, path, item_key,
                                     field, old_value, new_value, status, undoes_id)
            SELECT :undo_id, media_file_id, folder_id, path, item_key, field, new_value,
                   old_value, 'pending', id
            FROM tag_changes
            WHERE change_set_id = :set_id AND status = 'applied'
            ORDER BY id DESC
            """
        ),
        {"undo_id": undo.id, "set_id": set_id},
    )
    await db.commit()
    await enqueue_tag_changes(undo)
    return undo.id


async def keep(db: AsyncSession, row: dict[str, Any]) -> None:
    """Keep what a lookup found for a file (in place of what was found before)."""
    stmt = insert(TrackLyrics).values(row)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["media_file_id"],
            set_={k: stmt.excluded[k] for k in row if k != "media_file_id"},
        )
    )


async def look_up(
    http: httpx.AsyncClient,
    settings: Settings,
    root: Path,
    media: MediaFile,
    *,
    db: AsyncSession | None = None,
    asked: Sources | None = None,
) -> tuple[dict[str, Any], bool]:
    """One file's row for `track_lyrics`, and whether looking it up failed. LRCLIB first;
    then, for a track it has nothing for, each lyrics plugin in turn (`asked`, with `db` for
    their day's requests)."""
    asked = asked or Sources()
    row: dict[str, Any] = {
        "media_file_id": media.id,
        "library_id": media.library_id,
        "synced": None,
        "plain": None,
        "lyricsfile": None,
        "word_synced": False,
        "lrclib_id": None,
        "source": None,
        "error": None,
        "looked_up_at": dt.datetime.now(dt.UTC),
    }
    row |= await asyncio.to_thread(_existing, root, media.path)
    tags = media.tags or {}
    artist = tags.get("artist") or tags.get("albumartist")
    title = tags.get("title")
    if not artist or not title:
        return row | {"status": "untagged"}, False
    error: str | None = None
    if asked.lrclib:
        try:
            found = await lrclib.find(
                http,
                settings.lrclib_url,
                artist=str(artist),
                title=str(title),
                album=tags.get("album"),
                duration_ms=media.duration_ms,
            )
        except lrclib.LrclibError as exc:
            error, found = str(exc), None
        if found is not None:
            status = "synced" if found.synced else "plain" if found.plain else "instrumental"
            return row | {
                "status": status,
                "synced": normalise(found.synced),
                # Plain text too (from the synced lyrics when that's all there is), for the tags.
                "plain": normalise(found.plain) or without_times(found.synced),
                "lyricsfile": normalise(found.lyricsfile),
                "word_synced": found.word_synced,
                "lrclib_id": found.id,
            }, False
    if db is not None:
        values = {
            "track.title": str(title),
            "track.mbid": str(tags.get("musicbrainz_trackid") or ""),
            "track.duration_s": str(round((media.duration_ms or 0) / 1000)),
            "artist.name": str(artist),
            "artist.mbid": str(tags.get("musicbrainz_artistid") or ""),
            "album.title": str(tags.get("album") or ""),
        }
        for plugin in asked.plugins:
            if (got := await _from_plugin(db, plugin, values)) is not None:
                synced, plain = normalise(got["synced"]), normalise(got["plain"])
                return row | {
                    "status": "synced" if synced else "plain" if plain else "instrumental",
                    "synced": synced,
                    "plain": plain or without_times(synced),
                    "source": plugin.manifest.source,
                }, False
    if error is not None:
        return row | {"status": "error", "error": error}, True
    return row | {"status": "none"}, False


async def _from_plugin(
    db: AsyncSession, plugin: plugin_store.Active, values: dict[str, str]
) -> dict[str, Any] | None:
    """A lyrics plugin's lyrics for a track, within its day's requests. Committed."""
    if not await plugin_store.reserve(db, plugin, dt.date.today()):
        return None
    try:
        got = await plugin_run.lyrics(plugin, values)
    except plugin_asking.AskError as exc:
        await plugin_store.answered(db, plugin.row.id, str(exc))
        return None
    await plugin_store.answered(db, plugin.row.id, None)
    return got


# --- planning the edit (web app, in the database) ------------------------------------------

# The files a job covers: the server's, or some albums'.
_SCOPE = """
    m.library_id = :library_id
    AND (cardinality(CAST(:albums AS bigint[])) = 0 OR m.item_key IN (
        SELECT t.item_key FROM tracks t
        WHERE t.library_id = :library_id AND t.album_item_key = ANY(CAST(:albums AS bigint[]))
    ))
"""


def _sidecar_sql(suffix: str) -> str:
    """sidecar() in SQL: the song's path with its last extension replaced."""
    return f"regexp_replace(m.path, '\\.[^./]*$', '') || '{suffix}'"


# Per field: when it's written, what it held, what it gets, and the file changed. Synced
# lyrics go in a .lrc; plain ones in a .txt (not when there's a .lrc already); the plain text
# (also kept for synced lyrics) in the tags.
_WANT: dict[str, tuple[str, str, str, str]] = {
    "lrc": (
        "(:sidecar AND l.synced IS NOT NULL"
        " AND (l.existing_lrc IS NULL OR (:overwrite AND l.existing_lrc <> l.synced)))",
        "l.existing_lrc",
        "l.synced",
        _sidecar_sql(".lrc"),
    ),
    "txt": (
        "(:sidecar AND l.synced IS NULL AND l.plain IS NOT NULL AND l.existing_lrc IS NULL"
        " AND (l.existing_txt IS NULL OR (:overwrite AND l.existing_txt <> l.plain)))",
        "l.existing_txt",
        "l.plain",
        _sidecar_sql(".txt"),
    ),
    "lyricsfile": (
        "(:lyricsfile AND l.lyricsfile IS NOT NULL AND (l.existing_lyricsfile IS NULL"
        " OR (:overwrite AND l.existing_lyricsfile <> l.lyricsfile)))",
        "l.existing_lyricsfile",
        "l.lyricsfile",
        _sidecar_sql(LYRICSFILE),
    ),
    "lyrics": (
        "(:embedded AND l.embeddable AND l.plain IS NOT NULL"
        " AND (l.existing_embedded IS NULL OR (:overwrite AND l.existing_embedded <> l.plain)))",
        "l.existing_embedded",
        "l.plain",
        "m.path",
    ),
}
_ANY = " OR ".join(want for want, *_ in _WANT.values())

_SUMMARY = text(
    f"""
    SELECT count(*) AS files,
           count(l.media_file_id) AS looked_up,
           count(*) FILTER (WHERE l.status = 'synced') AS synced,
           count(*) FILTER (WHERE l.status = 'synced' AND l.word_synced) AS word_synced,
           count(*) FILTER (WHERE l.status = 'plain') AS plain,
           count(*) FILTER (WHERE l.status = 'instrumental') AS instrumental,
           count(*) FILTER (WHERE l.status = 'none') AS none,
           count(*) FILTER (WHERE l.status = 'untagged') AS untagged,
           count(*) FILTER (WHERE l.status = 'error') AS errors,
           count(*) FILTER (
               WHERE l.existing_lrc IS NOT NULL OR l.existing_txt IS NOT NULL
                  OR l.existing_lyricsfile IS NOT NULL OR l.existing_embedded IS NOT NULL
           ) AS had_lyrics,
           count(*) FILTER (WHERE {_WANT["lrc"][0]}) AS lrc,
           count(*) FILTER (WHERE {_WANT["txt"][0]}) AS txt,
           count(*) FILTER (WHERE {_WANT["lyricsfile"][0]}) AS lyricsfile,
           count(*) FILTER (WHERE {_WANT["lyrics"][0]}) AS lyrics,
           count(*) FILTER (WHERE {_ANY}) AS songs
    FROM media_files m
    LEFT JOIN track_lyrics l ON l.media_file_id = m.id
    WHERE {_SCOPE}
    """  # noqa: S608 - constant SQL fragments
)

_SAMPLE = text(
    f"""
    SELECT m.path, l.status,
           {_WANT["lrc"][0]} AS lrc, {_WANT["txt"][0]} AS txt,
           {_WANT["lyricsfile"][0]} AS lyricsfile, {_WANT["lyrics"][0]} AS lyrics,
           (l.existing_lrc IS NOT NULL OR l.existing_txt IS NOT NULL
            OR l.existing_lyricsfile IS NOT NULL OR l.existing_embedded IS NOT NULL) AS had_lyrics,
           l.word_synced,
           left(l.plain, 200) AS preview
    FROM media_files m
    JOIN track_lyrics l ON l.media_file_id = m.id
    WHERE {_SCOPE} AND ({_ANY})
    ORDER BY m.path
    LIMIT :limit
    """  # noqa: S608 - constant SQL fragments
)


def _insert(field: str) -> Any:
    want, old, new, path = _WANT[field]
    return text(
        f"""
        INSERT INTO tag_changes
            (change_set_id, media_file_id, folder_id, path, item_key, field, old_value,
             new_value, status)
        SELECT :set_id, m.id, m.folder_id, {path}, m.item_key, '{field}', to_jsonb({old}),
               to_jsonb({new}), 'pending'
        FROM media_files m
        JOIN track_lyrics l ON l.media_file_id = m.id
        WHERE {_SCOPE} AND {want}
          AND (CAST(:ids AS bigint[]) IS NULL OR m.id = ANY(CAST(:ids AS bigint[])))
        ORDER BY m.path
        """  # noqa: S608 - constant SQL fragments
    )


def _params(
    library_id: int, albums: list[int], to: Destinations, overwrite: bool
) -> dict[str, Any]:
    return {
        "library_id": library_id,
        "albums": albums,
        "sidecar": to.sidecar,
        "lyricsfile": to.lyricsfile,
        "embedded": to.embedded,
        "overwrite": overwrite,
    }


async def summary(
    db: AsyncSession, library_id: int, albums: list[int], to: Destinations, overwrite: bool
) -> tuple[dict[str, int], list[Any]]:
    """What was found for a job's files, what writing it would change (counts), and the
    first changes."""
    params = _params(library_id, albums, to, overwrite)
    counts = (await db.execute(_SUMMARY, params)).one()._asdict()
    sample = (await db.execute(_SAMPLE, params | {"limit": 100})).all()
    return {k: int(v or 0) for k, v in counts.items()}, list(sample)


async def add_changes(
    db: AsyncSession,
    set_id: int,
    library_id: int,
    albums: list[int],
    to: Destinations,
    overwrite: bool,
    file_ids: list[int] | None = None,
) -> int:
    """Record the edit's changes (straight from the found lyrics), for every song in scope or
    just these. Returns how many."""
    params = _params(library_id, albums, to, overwrite) | {"set_id": set_id, "ids": file_ids}
    added = 0
    for field in _WANT:
        result = await db.execute(_insert(field), params)
        added += int(getattr(result, "rowcount", 0) or 0)
    return added


# --- applying (worker) -----------------------------------------------------------------------


def write_sidecar(root: Path, relative: str, expected: str | None, new: str | None) -> None:
    """Write (or remove) the lyrics file next to a song, if it still holds what's expected."""
    target = _within(root, relative)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise embedded_lyrics.LyricsError("Something other than a lyrics file is there.")
    if not target.parent.is_dir():
        raise embedded_lyrics.LyricsError("The track's folder isn't there any more.")
    current = _read_text(root, relative) if target.exists() else None
    if current != normalise(expected):
        raise embedded_lyrics.LyricsConflict(
            f"Left as it was: {PurePosixPath(relative).name} changed since it was looked at."
        )
    text = normalise(new)
    if text is None:
        target.unlink(missing_ok=True)
        return
    temporary = target.with_name(f".{target.name}.humpback")
    temporary.write_text(text + "\n", "utf-8")
    os.replace(temporary, target)


async def apply_lyrics(
    db: AsyncSession,
    roots: Roots,
    server: Library,
    set_id: int,
    touched: set[tuple[int | None, str]],
) -> None:
    changes = list(
        await db.scalars(
            select(TagChange)
            .where(
                TagChange.change_set_id == set_id,
                TagChange.status == "pending",
                TagChange.field.in_(FIELDS),
            )
            .order_by(TagChange.id)
        )
    )
    for n, change in enumerate(changes, 1):
        await check_stop(db, TagChangeSet, set_id)
        try:
            if change.field == "lyrics":
                media = (
                    await db.get(MediaFile, change.media_file_id) if change.media_file_id else None
                )
                if media is None:
                    raise embedded_lyrics.LyricsError(
                        "The file isn't in the music folder any more."
                    )
                path = _within(roots.of(media.folder_id), media.path)
                await asyncio.to_thread(
                    embedded_lyrics.write, path, change.old_value, change.new_value
                )
                st = await asyncio.to_thread(path.stat)
                media.size, media.mtime = st.st_size, st.st_mtime  # no need to re-read it
                folder = str(PurePosixPath(media.path).parent)
            else:
                beside = (
                    await db.get(MediaFile, change.media_file_id) if change.media_file_id else None
                )
                await asyncio.to_thread(
                    write_sidecar,
                    roots.of(music_folders.folder_of(change, beside)),
                    change.path,
                    change.old_value,
                    change.new_value,
                )
                folder = str(PurePosixPath(change.path).parent)
            change.status, change.error = "applied", None
            touched.add((change.item_key, folder))
            if change.media_file_id is not None:
                column = {
                    "lrc": "existing_lrc",
                    "txt": "existing_txt",
                    "lyricsfile": "existing_lyricsfile",
                    "lyrics": "existing_embedded",
                }
                await db.execute(
                    update(TrackLyrics)
                    .where(TrackLyrics.media_file_id == change.media_file_id)
                    .values({column[change.field]: normalise(change.new_value)})
                )
        except embedded_lyrics.LyricsConflict as exc:
            change.status, change.error = "conflict", str(exc)
        except (embedded_lyrics.LyricsError, MoveError, OSError) as exc:
            change.status, change.error = "failed", f"Couldn't write it: {exc}"
        if n % 50 == 0:
            await db.commit()
    # What each song has now (Library -> Lyrics counts them).
    ids = sorted({c.media_file_id for c in changes if c.status == "applied" and c.media_file_id})
    for start in range(0, len(ids), 1000):
        batch = ids[start : start + 1000]
        for media in await db.scalars(select(MediaFile).where(MediaFile.id.in_(batch))):
            media.lyrics, media.embedded_lyrics = await asyncio.to_thread(
                lyrics_kind, roots.of(media.folder_id), media.path
            )
        await db.commit()
