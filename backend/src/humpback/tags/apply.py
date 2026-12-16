"""Applying a change set (worker only): moves first (a file's "path" changing), then tags
(snapshot, write, re-read)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections import defaultdict
from pathlib import Path, PurePosixPath

import httpx
from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders
from humpback.config import Settings, get_settings
from humpback.db.models import (
    Library,
    MediaFile,
    TagChange,
    TagChangeSet,
    TagSnapshot,
    Track,
)
from humpback.jobs import JobStopped, check_stop
from humpback.music_folders import Roots
from humpback.tags.lyrics import FIELDS as LYRICS_FIELDS
from humpback.tags.lyrics import apply_lyrics, undo_edit
from humpback.tags.picture_changes import apply_pictures
from humpback.tags.pictures import cover_of
from humpback.tags.read import (
    LIST_FIELDS,
    READER,
    TEXT_FIELDS,
    TagReadError,
    read_file,
    unread_fields,
)
from humpback.tags.rename import MoveError, move, remove_empty_folders
from humpback.tags.write import Planned, TagWriteError, apply, snapshot

log = logging.getLogger(__name__)

FILE_BATCH = 200
# Changes handled apart from tags: moves first, then pictures and lyrics.
SPECIAL = ("path", "picture", "image", *LYRICS_FIELDS)


def _inside(root: Path, relative: str) -> Path | None:
    """The file, if it's a real file inside the music folder (no symlinks out)."""
    path = root / relative
    try:
        resolved = path.resolve(strict=True)
    except OSError, RuntimeError:
        return None
    if not resolved.is_relative_to(root) or path.is_symlink() or not resolved.is_file():
        return None
    return resolved


async def run_change_set(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, set_id: int
) -> None:
    change_set = await db.get(TagChangeSet, set_id)
    if change_set is None or change_set.status != "queued":
        return
    change_set.status = "running"
    change_set.updated_at = dt.datetime.now(dt.UTC)
    await db.commit()
    server = await db.get(Library, change_set.library_id)
    if server is None or not server.local_path_prefix or not server.tag_editing:
        await db.execute(
            update(TagChange)
            .where(TagChange.change_set_id == set_id)
            .values(status="failed", error="Tag editing is off or the folder isn't set up.")
        )
        change_set.status = "failed"
        change_set.error = "Tag editing is off, or the music folder isn't set up."
        await db.commit()
        return
    roots = await music_folders.resolved(db, server)
    await music_folders.refuse_locked(db, set_id, roots.locked)
    await db.commit()
    touched: set[tuple[int | None, str]] = set()  # (track, folder): what changed
    stopped: JobStopped | None = None
    try:
        await _apply_moves(db, roots, server, set_id)
        await apply_pictures(db, http, settings, roots, server, set_id, touched)
        await apply_lyrics(db, roots, server, set_id, touched)
        await _apply_files(db, roots, set_id, change_set, touched)
    except JobStopped as exc:
        stopped = exc
        await db.rollback()
        change_set = await db.get(TagChangeSet, set_id, populate_existing=True) or change_set
        await db.refresh(server)  # expired by the rollback
        left = await db.execute(
            update(TagChange)
            .where(TagChange.change_set_id == set_id, TagChange.status == "pending")
            .values(status="failed", error="The edit was stopped first.")
        )
        unwritten = int(getattr(left, "rowcount", 0) or 0)
        change_set.error = (
            f"Stopped: {unwritten} {'change was' if unwritten == 1 else 'changes were'} "
            "not written." + (" What was written is being undone." if stopped.cancel else "")
        )
    await finish(db, change_set, set_id)
    if stopped is not None and stopped.cancel:
        await undo_edit(db, set_id, change_set.user_id, why="a cancelled edit")


async def _apply_files(
    db: AsyncSession,
    roots: Roots,
    set_id: int,
    change_set: TagChangeSet,
    touched: set[tuple[int | None, str]],
) -> None:
    """The tag changes, file by file, a batch of files at a time (a library-wide edit can be
    very big)."""
    file_ids = list(
        await db.scalars(
            select(TagChange.media_file_id)
            .where(
                TagChange.change_set_id == set_id,
                TagChange.status == "pending",
                TagChange.field.not_in(SPECIAL),
            )
            .group_by(TagChange.media_file_id)
            .order_by(func.min(TagChange.id))
        )
    )
    for start in range(0, len(file_ids), FILE_BATCH):
        await check_stop(db, TagChangeSet, set_id)
        batch = file_ids[start : start + FILE_BATCH]
        ids = [f for f in batch if f is not None]
        in_batch: ColumnElement[bool] = TagChange.media_file_id.in_(ids)
        if None in batch:  # changes whose file was forgotten since
            in_batch = or_(in_batch, TagChange.media_file_id.is_(None))
        changes = list(
            await db.scalars(
                select(TagChange)
                .where(
                    TagChange.change_set_id == set_id,
                    TagChange.status == "pending",
                    TagChange.field.not_in(SPECIAL),
                    in_batch,
                )
                .order_by(TagChange.id)
            )
        )
        by_file: dict[int | None, list[TagChange]] = defaultdict(list)
        for change in changes:
            by_file[change.media_file_id].append(change)
        for file_id, file_changes in by_file.items():
            await _apply_file(db, roots, file_id, file_changes, touched)
        change_set.updated_at = dt.datetime.now(dt.UTC)
        await db.commit()


async def finish(db: AsyncSession, change_set: TagChangeSet, set_id: int) -> None:
    """The edit's status from its changes'."""
    counts = dict(
        (
            await db.execute(
                select(TagChange.status, func.count())
                .where(TagChange.change_set_id == set_id)
                .group_by(TagChange.status)
            )
        ).all()
    )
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


async def _apply_moves(db: AsyncSession, roots: Roots, server: Library, set_id: int) -> set[int]:
    """Move files (renames): each one only if it's still where it was and nothing is where it
    goes. Returns the tracks moved."""
    changes = list(
        await db.scalars(
            select(TagChange)
            .where(
                TagChange.change_set_id == set_id,
                TagChange.status == "pending",
                TagChange.field == "path",
            )
            .order_by(TagChange.id)
        )
    )
    moved: set[int] = set()
    left: dict[Path, set[str]] = defaultdict(set)
    for change in changes:
        await check_stop(db, TagChangeSet, set_id)
        source, target = str(change.old_value), str(change.new_value)
        # (A file moves within its own music folder, never to another.)
        media = await db.get(MediaFile, change.media_file_id) if change.media_file_id else None
        folder_id = music_folders.folder_of(change, media)
        root = roots.of(folder_id)
        try:
            await asyncio.to_thread(move, root, source, target)
        except MoveError as exc:
            change.status, change.error = exc.status, str(exc)
            await db.commit()
            continue
        change.status, change.error = "applied", None
        left[root].add(str(PurePosixPath(source).parent))
        if change.media_file_id is not None:
            # A row for a file that was at the target before is out of date (it isn't there).
            await db.execute(
                delete(MediaFile).where(
                    music_folders.within(MediaFile, server.id, folder_id),
                    MediaFile.path == target,
                    MediaFile.id != change.media_file_id,
                )
            )
            await db.execute(
                update(MediaFile).where(MediaFile.id == change.media_file_id).values(path=target)
            )
        now_at = roots.track_path(folder_id, target)
        if change.item_key is not None and now_at:
            moved.add(change.item_key)
            await db.execute(  # what Plex will call it (the next library sync confirms)
                update(Track)
                .where(Track.library_id == server.id, Track.item_key == change.item_key)
                .values(file_path=now_at)
            )
        await db.commit()
    for root, folders in left.items():
        await asyncio.to_thread(remove_empty_folders, root, folders)
    return moved


async def _apply_file(
    db: AsyncSession,
    roots: Roots,
    file_id: int | None,
    file_changes: list[TagChange],
    touched: set[tuple[int | None, str]],
) -> None:
    media = await db.get(MediaFile, file_id) if file_id else None
    path = (
        await asyncio.to_thread(_inside, roots.of(media.folder_id), media.path) if media else None
    )
    if media is None or path is None:
        for change in file_changes:
            change.status, change.error = "failed", "The file isn't in the music folder any more."
        return
    try:
        if await db.get(TagSnapshot, media.id) is None:
            db.add(
                TagSnapshot(
                    media_file_id=media.id,
                    path=media.path,
                    tags=await asyncio.to_thread(snapshot, path),
                )
            )
    except TagWriteError as exc:
        log.warning("no snapshot of %s: %s", media.path, exc)
    unknown = unread_fields(media.reader)
    # (A field the scan doesn't read is known when every tag was read: tags/native.py.)
    planned = [
        Planned(
            c.id,
            c.field,
            c.old_value,
            c.new_value,
            known=c.field not in unknown
            if c.field in TEXT_FIELDS or c.field in LIST_FIELDS
            else media.all_tags is not None,
        )
        for c in file_changes
    ]
    outcomes = {o.id: o for o in await asyncio.to_thread(apply, path, planned)}
    for change in file_changes:
        outcome = outcomes[change.id]
        change.status, change.error = outcome.status, outcome.error
        if outcome.replaced:
            change.old_value = outcome.found  # what undo puts back
    if any(o.status == "applied" for o in outcomes.values()):
        await _reread(media, path)
        touched.add((media.item_key, str(PurePosixPath(media.path).parent)))


async def _reread(media: MediaFile, path: Path) -> None:
    try:
        info = await asyncio.to_thread(read_file, path)
        st = await asyncio.to_thread(path.stat)
    except (TagReadError, OSError) as exc:
        media.error, media.error_ignored = str(exc), False
        return
    media.tags = info["tags"]
    media.all_tags = info["all_tags"]
    media.audio = info["audio"]
    media.has_cover = info["has_cover"]
    media.cover = (
        await asyncio.to_thread(cover_of, path, get_settings().data_dir)
        if info["has_cover"]
        else None
    )
    media.reader = READER
    media.size, media.mtime = st.st_size, st.st_mtime
    media.error = None
