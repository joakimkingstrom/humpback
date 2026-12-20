"""Tagging what arrives (worker): files that turn up in a music folder with "Tag new arrivals"
on get the tags of their MusicBrainz release, as Lidarr or Picard would write them, so only
one tool writes the files.

A scan notes each file it finds at a path it hadn't seen (never on a folder's first scan: those
files were there already). Once nothing new has turned up in a file's folder for a while
(`SETTLE`: downloads arrive a file at a time), its album's release is found
(humpback.tags.release_match): Lidarr's, when Lidarr is connected and imported the files,
then the release ID in the files, by sound, by searching. A clear match is written into the
files that arrived as one edit, undoable from the history like any other, with the folder's
cover embedded in files that have none. Anything less is left for someone to check in the tag
editor (Edit → Tags). An album someone has already rated or played is left as it is, and
nobody is asked: its new files are most often Lidarr's upgrades or renames of files it had.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Literal

import httpx
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import lidarr as lidarr_
from humpback import music_folders, musicbrainz, notifications
from humpback.config import Settings
from humpback.db.instance import get_acoustid_api_key
from humpback.db.models import (
    FileScan,
    FolderImage,
    Library,
    MediaFile,
    MusicFolder,
    TagArrival,
    TagChange,
    TagChangeSet,
    Track,
    UserItemState,
)
from humpback.tags import release_match
from humpback.tags.pictures import EMBEDDABLE, MAX_PX

log = logging.getLogger(__name__)

# How long a folder has to be quiet (nothing new in it) before what arrived there is tagged.
SETTLE = dt.timedelta(minutes=3)
# A file that the library still hasn't put on an album by then is left to check.
UNPLACED = dt.timedelta(hours=6)
# Tagged and checked arrivals are forgotten after this.
KEEP = dt.timedelta(days=30)
# Lidarr's history is read from this long before the oldest arrival.
LIDARR_BEFORE = dt.timedelta(days=1)
# Albums looked up a run at most (MusicBrainz answers about one question a second).
MOST = 40

Outcome = Literal["tagged", "check", "left", "waiting"]
# An arrival whose files were sent to be identified by sound (its `source` meanwhile).
ASKED = "asked"
# How long an album waits for that at most.
IDENTIFYING = dt.timedelta(hours=1)
# How long an album waits for MusicBrainz to answer at most: then it's left to check.
UNANSWERED = dt.timedelta(hours=6)

# (Kept for an album someone has played or rated: left as it is, not shown.)
PLAYED = "Played or rated here: left as it is."
NOTES = {
    "unreadable": "The file couldn't be read.",
    "unplaced": "The library couldn't put it on an album.",
    "not_found": "MusicBrainz doesn't have the release it was matched to.",
    "unanswered": "MusicBrainz didn't answer for six hours.",
    "error": "Something went wrong tagging it. The worker log says what.",
}


def is_on(folder: MusicFolder) -> bool:
    return folder.tag_arrivals and folder.tag_editing


async def record(db: AsyncSession, folder: MusicFolder, paths: list[str]) -> int:
    """Note files found at paths the folder's scans hadn't seen (a file at a path noted
    before is a new file: it waits again)."""
    if not paths or not is_on(folder):
        return 0
    for start in range(0, len(paths), 1000):
        stmt = insert(TagArrival).values(
            [
                {
                    "library_id": folder.library_id,
                    "folder_id": folder.id,
                    "path": path,
                    "state": "waiting",
                }
                for path in paths[start : start + 1000]
            ]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[TagArrival.folder_id, TagArrival.path],
                set_={
                    "state": "waiting",
                    "found_at": func.now(),
                    "updated_at": func.now(),
                    "album_key": None,
                    "release_id": None,
                    "source": None,
                    "note": None,
                    "change_set_id": None,
                },
            )
        )
    await db.commit()
    return len(paths)


def _dir(path: str) -> str:
    return str(PurePosixPath(path).parent)


@dataclass
class _Arrived:
    row: TagArrival
    media: MediaFile
    album_key: int | None = None


async def run(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict[str, int]:
    """Tag what's arrived and settled. Returns how many albums were tagged, left to check,
    and left as they were, and how many files are still waiting."""
    from humpback import own_library

    stats = {"tagged": 0, "check": 0, "left": 0, "waiting": 0}
    server = await own_library.find(db)
    if server is None:
        return stats
    library_id = server.id
    await _forget_old(db, library_id)
    folders = {f.id: f for f in await music_folders.of(db, server.id) if is_on(f)}
    rows = list(
        await db.scalars(
            select(TagArrival)
            .where(
                TagArrival.library_id == server.id,
                TagArrival.state == "waiting",
                TagArrival.folder_id.in_(list(folders)),
            )
            .order_by(TagArrival.id)
        )
    )
    now = dt.datetime.now(dt.UTC)
    newest: dict[tuple[int, str], dt.datetime] = {}
    for row in rows:
        key = (row.folder_id, _dir(row.path))
        newest[key] = max(newest.get(key, row.found_at), row.found_at)
    ready = [r for r in rows if now - newest[(r.folder_id, _dir(r.path))] >= SETTLE]
    stats["waiting"] = len(rows) - len(ready)
    albums = await _albums(db, server, ready, now)
    stats["waiting"] += len(albums.pop(None, []))
    given = await _from_lidarr(db, http, settings, [a for album in albums.values() for a in album])
    for done, (album_key, arrived) in enumerate(albums.items()):
        if done >= MOST:
            stats["waiting"] += len(arrived)
            continue
        assert album_key is not None
        # (Taken now: after a rollback, the rows would have to be read again.)
        ids = [a.row.id for a in arrived]
        first = min(a.row.found_at for a in arrived)
        try:
            outcome = await _tag_album(
                db, http, settings, server, album_key, arrived, given.get(album_key)
            )
        except (musicbrainz.NotFound, musicbrainz.NoContact) as exc:
            # (Asking again won't change the answer: left to check, and the rest go on.)
            await db.rollback()
            note = musicbrainz.NO_CONTACT if isinstance(exc, musicbrainz.NoContact) else None
            await _left_to_check(db, ids, note or NOTES["not_found"])
        except musicbrainz.MusicBrainzError as exc:
            await db.rollback()
            if now - first < UNANSWERED:
                # (MusicBrainz is away or busy: the next run tries again, from this album.)
                log.info("new arrivals: MusicBrainz didn't answer (%s); trying again later", exc)
                stats["waiting"] += sum(len(a) for a in list(albums.values())[done:])
                break
            await _left_to_check(db, ids, NOTES["unanswered"])
        except Exception:
            # (Not tried again and again: left to check, and the rest go on.)
            log.exception("new arrivals: tagging album %s failed", album_key)
            await db.rollback()
            await _left_to_check(db, ids, NOTES["error"])
        else:
            stats[outcome] += 1 if outcome != "waiting" else len(arrived)
            continue
        stats["check"] += 1
        # (The rollback forgot what was read: the albums still to do are read again.)
        await db.refresh(server)
        for later in list(albums.values())[done + 1 : MOST]:
            for a in later:
                await db.refresh(a.row)
                await db.refresh(a.media)
    await tell(db, library_id)
    return stats


async def _left_to_check(db: AsyncSession, ids: list[int], note: str) -> None:
    await db.execute(
        update(TagArrival)
        .where(TagArrival.id.in_(ids))
        .values(state="check", note=note, updated_at=func.now())
    )
    await db.commit()


async def tell(db: AsyncSession, library_id: int) -> None:
    """The admins are told how many albums of new arrivals are left to check (Edit → Tags),
    until none is."""
    albums = (
        await db.execute(
            select(TagArrival.album_key, TagArrival.folder_id, TagArrival.path).where(
                TagArrival.library_id == library_id, TagArrival.state == "check"
            )
        )
    ).all()
    count = len(
        {(key,) if key is not None else (folder, _dir(path)) for key, folder, path in albums}
    )
    if not count:
        await notifications.unstuck(db, "arrivals")
    else:
        await notifications.stuck(
            db,
            "arrivals",
            f"New arrivals to check ({count})",
            f"{count} {'album' if count == 1 else 'albums'} of new arrivals weren't tagged by "
            "themselves. Edit → Tags says why, and has a link to each.",
            "/library/edit/tags",
            level="warning",
        )
    await db.commit()


async def _forget_old(db: AsyncSession, library_id: int) -> None:
    await db.execute(
        delete(TagArrival).where(
            TagArrival.library_id == library_id,
            TagArrival.state.in_(("tagged", "done", "left")),
            TagArrival.updated_at < dt.datetime.now(dt.UTC) - KEEP,
        )
    )
    await db.commit()


async def _set(
    db: AsyncSession, rows: list[TagArrival], state: str, note: str | None = None, **more: Any
) -> None:
    await db.execute(
        update(TagArrival)
        .where(TagArrival.id.in_([r.id for r in rows]))
        .values(state=state, note=note, updated_at=func.now(), **more)
    )


async def _albums(
    db: AsyncSession, server: Library, ready: list[TagArrival], now: dt.datetime
) -> dict[int | None, list[_Arrived]]:
    """The settled arrivals by album (None: not on one yet). Files that are gone are forgotten
    (moved or renamed: where they went is an arrival of its own)."""
    if not ready:
        return {}
    media = {
        (m.folder_id, m.path): m
        for m in await db.scalars(
            select(MediaFile).where(
                MediaFile.library_id == server.id,
                or_(
                    *(
                        (MediaFile.folder_id == folder) & MediaFile.path.in_(paths)
                        for folder, paths in _paths_by_folder(ready).items()
                    )
                ),
            )
        )
    }
    gone = [r for r in ready if (r.folder_id, r.path) not in media]
    if gone:
        await db.execute(delete(TagArrival).where(TagArrival.id.in_([r.id for r in gone])))
    unreadable = [r for r in ready if (m := media.get((r.folder_id, r.path))) and m.error]
    if unreadable:
        await _set(db, unreadable, "check", NOTES["unreadable"])
    found = [
        _Arrived(r, m) for r in ready if (m := media.get((r.folder_id, r.path))) and not m.error
    ]
    keys = {a.media.item_key for a in found if a.media.item_key is not None}
    on_album: dict[int, int | None] = dict(
        (
            await db.execute(
                select(Track.item_key, Track.album_item_key).where(
                    Track.library_id == server.id, Track.item_key.in_(keys)
                )
            )
        ).all()
    )
    out: dict[int | None, list[_Arrived]] = defaultdict(list)
    unplaced = []
    for a in found:
        a.album_key = on_album.get(a.media.item_key) if a.media.item_key is not None else None
        if a.album_key is None and now - a.row.found_at >= UNPLACED:
            unplaced.append(a.row)
        else:
            out[a.album_key].append(a)
    if unplaced:
        await _set(db, unplaced, "check", NOTES["unplaced"])
    await db.commit()
    return dict(out)


def _paths_by_folder(rows: list[TagArrival]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = defaultdict(list)
    for r in rows:
        out[r.folder_id].append(r.path)
    return out


async def _played(db: AsyncSession, library_id: int, album_key: int) -> bool:
    """Whether anyone has rated or played the album or one of its tracks here."""
    tracks = select(Track.item_key).where(
        Track.library_id == library_id, Track.album_item_key == album_key
    )
    found = await db.scalar(
        select(UserItemState.item_key)
        .where(
            UserItemState.library_id == library_id,
            or_(UserItemState.item_key == album_key, UserItemState.item_key.in_(tracks)),
            or_(
                UserItemState.user_rating.is_not(None),
                UserItemState.view_count > 0,
                UserItemState.listens > 0,
            ),
        )
        .limit(1)
    )
    return found is not None


async def _tag_album(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    server: Library,
    album_key: int,
    arrived: list[_Arrived],
    given: release_match.Given | None,
) -> Outcome:
    """Tag one album's arrivals with its release if it's a clear match; else leave them to
    check (or, while they're identified by sound, waiting). An album someone has played or
    rated is left as it is."""
    rows = [a.row for a in arrived]
    if await _played(db, server.id, album_key):
        await _set(db, rows, "left", PLAYED, album_key=album_key)
        await db.commit()
        return "left"
    if given is None and await _identifying(db, settings, server.id, arrived):
        return "waiting"
    try:
        best = await release_match.best(db, http, server.id, album_key, given)
    except release_match.NoFiles:
        await _set(db, rows, "check", NOTES["unplaced"], album_key=album_key)
        await db.commit()
        return "check"
    found = {
        "album_key": album_key,
        "release_id": best.release.id if best.release else None,
        "source": best.source,
    }
    if not best.clear or best.plan is None:
        await _set(db, rows, "check", best.note or "Not a certain match: check it.", **found)
        await db.commit()
        return "check"
    ids = {a.media.id for a in arrived}
    changes = [
        TagChange(
            media_file_id=p.media_file_id,
            path=p.path,
            item_key=p.item_key or None,
            field=p.field,
            old_value=p.old_value,
            new_value=p.new_value,
        )
        for p in best.plan.planned
        if p.media_file_id in ids
    ]
    changes += await _covers(db, server.id, [a.media for a in arrived])
    if not changes:
        await _set(db, rows, "tagged", None, **found)
        await db.commit()
        return "tagged"
    release = best.plan.release
    count = len({c.media_file_id for c in changes})
    by = {"lidarr": " (from Lidarr)", "tags": "", "sound": " (by sound)", "search": ""}
    description = (
        f"New arrivals: MusicBrainz release {release.title}{by.get(best.source or '', '')}"
    )
    change_set = TagChangeSet(
        library_id=server.id,
        user_id=None,
        kind="edit",
        description=f"{description[:180]} to {count} {'file' if count == 1 else 'files'}",
    )
    db.add(change_set)
    await db.flush()
    folders = {a.media.id: a.media.folder_id for a in arrived}
    for change in changes:
        change.change_set_id = change_set.id
        change.folder_id = folders.get(change.media_file_id or 0)
        db.add(change)
    await _set(db, rows, "tagged", None, change_set_id=change_set.id, **found)
    await db.commit()
    from humpback.worker import enqueue_tag_changes

    await enqueue_tag_changes(change_set)
    return "tagged"


async def _identifying(
    db: AsyncSession, settings: Settings, library_id: int, arrived: list[_Arrived]
) -> bool:
    """When nothing surer says what the files are (Lidarr, or a release ID in their tags) and
    an AcoustID key is set up: whether they're waiting to be identified by sound. The first
    time, that's asked for."""
    from humpback.tags.identify import file_key

    if {a.media.tags.get("musicbrainz_albumid") for a in arrived} - {None, ""}:
        return False
    unknown = [
        a
        for a in arrived
        if not (
            (identity := a.media.identity)
            and identity.get("key") == file_key(a.media)
            and ("results" in identity or identity.get("error"))
        )
    ]
    if not unknown:
        return False
    key, _ = await get_acoustid_api_key(db, settings)
    if not key:
        return False
    active = await db.scalar(
        select(FileScan.id)
        .where(
            FileScan.library_id == library_id,
            FileScan.kind == "identify",
            FileScan.status.in_(("queued", "running")),
        )
        .limit(1)
    )
    if all(a.row.source == ASKED for a in unknown):
        # Asked already: waiting while it runs (and not for ever).
        oldest = min(a.row.updated_at for a in unknown)
        return active is not None and dt.datetime.now(dt.UTC) - oldest < IDENTIFYING
    if active is not None:
        return True  # (one at a time: asked once that's done)
    job = FileScan(
        library_id=library_id,
        kind="identify",
        params={"file_ids": [a.media.id for a in unknown], "again": False},
        status="queued",
    )
    db.add(job)
    await _set(db, [a.row for a in arrived], "waiting", None, source=ASKED)
    await db.commit()
    from humpback.worker import enqueue_identify

    await enqueue_identify(job)
    return True


async def _covers(db: AsyncSession, library_id: int, files: list[MediaFile]) -> list[TagChange]:
    """The folder's cover (cover.jpg, folder.jpg...) embedded in arrived files that have no
    cover of their own."""
    bare = [
        f for f in files if not f.has_cover and PurePosixPath(f.path).suffix.lower() in EMBEDDABLE
    ]
    if not bare:
        return []
    dirs = {(f.folder_id, _dir(f.path)) for f in bare}
    images = list(
        await db.scalars(
            select(FolderImage).where(
                FolderImage.library_id == library_id,
                FolderImage.kind == "cover",
                FolderImage.sha1.is_not(None),
                FolderImage.error.is_(None),
                FolderImage.folder_id.in_({d[0] for d in dirs}),
            )
        )
    )
    covers: dict[tuple[int | None, str], FolderImage] = {}
    for image in sorted(images, key=lambda i: _rank(i.path)):
        covers.setdefault((image.folder_id, _dir(image.path)), image)
    out = []
    for f in bare:
        cover = covers.get((f.folder_id, _dir(f.path)))
        if cover is None:
            continue
        out.append(
            TagChange(
                media_file_id=f.id,
                path=f.path,
                item_key=f.item_key,
                field="picture",
                old_value=None,
                new_value={
                    "from": "folder",
                    "path": cover.path,
                    "sha1": cover.sha1,
                    "max_px": MAX_PX,
                },
            )
        )
    return out


def _rank(path: str) -> int:
    """cover.* before folder.* before front.* before album.*."""
    stem = PurePosixPath(path).stem.lower()
    return {"cover": 0, "folder": 1, "front": 2, "album": 3}.get(stem, 4)


def _ends_with(full: str, relative: str) -> bool:
    full = full.replace("\\", "/")
    return full == relative or full.endswith("/" + relative)


async def _from_lidarr(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, arrived: list[_Arrived]
) -> dict[int, release_match.Given]:
    """The release Lidarr downloaded for each album it imported the arrivals of, with which
    file is which of its tracks. Lidarr's paths aren't ours (each has the music where it's
    mounted), so a file is Lidarr's when Lidarr's path ends with its path in the folder."""
    if not arrived:
        return {}
    found = await lidarr_.connected(db, settings, http)
    if found is None:
        return {}
    client = found.client
    since = min(a.row.found_at for a in arrived) - LIDARR_BEFORE
    out: dict[int, release_match.Given] = {}
    try:
        history = await client.imported_since(since)
        lidarr_albums: dict[int, set[int]] = defaultdict(set)  # ours -> Lidarr's
        for a in arrived:
            if a.album_key is None:
                continue
            for h in history:
                path = str((h.get("data") or {}).get("importedPath") or "")
                if h.get("albumId") and path and _ends_with(path, a.media.path):
                    lidarr_albums[a.album_key].add(int(h["albumId"]))
                    break
        for album_key, ids in lidarr_albums.items():
            if len(ids) != 1:
                continue  # (two of Lidarr's albums in one of ours: not sure which)
            lidarr_id = ids.pop()
            album = await client.album_by_id(lidarr_id)
            release = next(
                (r for r in (album or {}).get("releases") or [] if r.get("monitored")), None
            )
            if not release or not release.get("foreignReleaseId"):
                continue
            by_file = {
                int(t["trackFileId"]): str(t["foreignTrackId"])
                for t in await client.tracks(lidarr_id)
                if t.get("trackFileId") and t.get("foreignTrackId")
            }
            paths = {
                str(f.get("path") or ""): int(f["id"])
                for f in await client.track_files(lidarr_id)
                if f.get("id")
            }
            mapping = {}
            for a in arrived:
                if a.album_key != album_key:
                    continue
                file_id = next((i for p, i in paths.items() if _ends_with(p, a.media.path)), None)
                if file_id is not None and file_id in by_file:
                    mapping[a.media.id] = by_file[file_id]
            out[album_key] = release_match.Given(
                str(release["foreignReleaseId"]), "lidarr", mapping
            )
    except lidarr_.LidarrError as exc:
        log.info("new arrivals: Lidarr didn't answer (%s); going on without it", exc)
    return out
