"""Artwork, playlists, and the music folders (only the worker mounts them): scans, identifying,
renames, duplicates, lyrics, and tags."""

from __future__ import annotations

import datetime as dt
import logging

import httpx
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import select

from humpback import __version__
from humpback.artwork.folders import check_server as check_folder_mapping
from humpback.artwork.folders import write_queued as write_queued_folder
from humpback.artwork.jobs import run_job as run_artwork_job
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    ArtworkJob,
    FileScan,
    Library,
    Playlist,
    TagChangeSet,
)
from humpback.playlists.service import build as build_playlist_in_plex
from humpback.tags.apply import run_change_set as run_tag_change_set
from humpback.tags.scan import run_scan as run_file_scan
from humpback.worker.base import ACTIVE, app

log = logging.getLogger(__name__)

__all__ = [
    "apply_tag_changes",
    "artwork_job",
    "build_playlist",
    "check_artist_folders",
    "enqueue_album_covers",
    "enqueue_artist_pictures",
    "enqueue_artwork_job",
    "enqueue_duplicates",
    "enqueue_every_tag",
    "enqueue_file_scan",
    "enqueue_folder_check",
    "enqueue_folder_save",
    "enqueue_identify",
    "enqueue_lyrics_lookup",
    "enqueue_playlist_build",
    "enqueue_rename_plan",
    "enqueue_tag_changes",
    "enqueue_write_known_tags",
    "find_duplicates",
    "identify_music_files",
    "look_at_folders",
    "look_at_music_folders",
    "look_up_lyrics",
    "plan_renames",
    "put_quality_upgrades_in_place",
    "read_every_tag",
    "refresh_playlists",
    "save_artist_folder",
    "scan_music_files",
    "schedule_due_folder_scans",
    "schedule_due_playlists",
    "schedule_folder_scans",
    "tag_new_arrivals",
    "write_album_covers",
    "write_artist_pictures",
    "write_known_tags",
    "write_known_tags_on_schedule",
]


# --- artwork ------------------------------------------------------------------------------


@app.task(name="humpback.worker.artwork_job", queue="artwork")
async def artwork_job(job_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_artwork_job(db, http, get_settings(), job_id)


async def enqueue_artwork_job(job: ArtworkJob) -> None:
    """Queue an artwork job. One runs per server at a time."""
    try:
        await artwork_job.configure(
            lock=f"artwork-server-{job.library_id}", queueing_lock=f"artwork-job-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


# --- playlists ----------------------------------------------------------------------------


@app.task(name="humpback.worker.build_playlist", queue="playlists")
async def build_playlist(playlist_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await build_playlist_in_plex(db, http, get_settings(), playlist_id)


async def enqueue_playlist_build(playlist: Playlist) -> None:
    """Queue a rebuild. One build per user's server at a time, so the library isn't flooded."""
    try:
        await build_playlist.configure(
            lock=f"playlists-us-{playlist.connection_id}",
            queueing_lock=f"playlist-{playlist.id}",
        ).defer_async(playlist_id=playlist.id)
    except AlreadyEnqueued:
        pass


async def schedule_due_playlists(now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        due = list(
            await db.scalars(
                select(Playlist).where(
                    Playlist.schedule != "manual",
                    Playlist.next_run_at <= now,
                    Playlist.status.not_in(ACTIVE),
                )
            )
        )
        for playlist in due:
            playlist.status = "queued"
        await db.commit()
    for playlist in due:
        await enqueue_playlist_build(playlist)
    return len(due)


@app.periodic(cron="*/10 * * * *", periodic_id="refresh-playlists")
@app.task(
    name="humpback.worker.refresh_playlists", queue="maintenance", queueing_lock="refresh-playlists"
)
async def refresh_playlists(timestamp: int) -> None:
    await schedule_due_playlists()


# --- music folders (only the worker mounts them) -------------------------------------------


@app.task(name="humpback.worker.save_artist_folder", queue="artwork")
async def save_artist_folder(library_id: int, item_key: int) -> None:
    async with get_sessionmaker()() as db:
        await write_queued_folder(db, get_settings().data_dir, library_id, item_key)


@app.task(name="humpback.worker.write_artist_pictures", queue="artwork", queueing_lock="artist-jpg")
async def write_artist_pictures(library_id: int) -> None:
    """Every artist's current picture as artist.jpg in their folder (humpback.artist_jpg)."""
    from humpback import artist_jpg

    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await artist_jpg.write_all(db, server, get_settings().data_dir)


async def enqueue_artist_pictures(library_id: int) -> None:
    try:
        await write_artist_pictures.configure(lock=f"folders-{library_id}").defer_async(
            library_id=library_id
        )
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.write_album_covers", queue="artwork", queueing_lock="cover-jpg")
async def write_album_covers(library_id: int) -> None:
    """Every cover chosen here as cover.jpg in its album's folder (humpback.cover_jpg)."""
    from humpback import cover_jpg

    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await cover_jpg.write_all(db, server, get_settings().data_dir)


async def enqueue_album_covers(library_id: int) -> None:
    try:
        await write_album_covers.configure(lock=f"folders-{library_id}").defer_async(
            library_id=library_id
        )
    except AlreadyEnqueued:
        pass


async def enqueue_folder_save(library_id: int, item_key: int) -> None:
    """Write a queued image as artist.jpg (a newer image for the same artist replaces it)."""
    try:
        await save_artist_folder.configure(
            lock=f"folders-{library_id}", queueing_lock=f"folder-{library_id}-{item_key}"
        ).defer_async(library_id=library_id, item_key=item_key)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.check_artist_folders", queue="artwork")
async def check_artist_folders(library_id: int) -> None:
    async with get_sessionmaker()() as db:
        server = await db.get(Library, library_id)
        if server is not None:
            await check_folder_mapping(db, server)


async def enqueue_folder_check(library_id: int) -> None:
    try:
        await check_artist_folders.configure(
            lock=f"folders-{library_id}", queueing_lock=f"folder-check-{library_id}"
        ).defer_async(library_id=library_id)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.scan_music_files", queue="files")
async def scan_music_files(scan_id: int) -> None:
    async with get_sessionmaker()() as db:
        await run_file_scan(db, scan_id)
        scan = await db.get(FileScan, scan_id, populate_existing=True)
        server = await db.get(Library, scan.library_id) if scan else None
    if scan is not None and scan.status == "succeeded" and server and server.kind == "own":
        # (A library of our own: what the scan found new gets the actions on import.)
        from humpback.worker.metadata import enqueue_new_music  # (metadata imports this)

        await enqueue_new_music(server.id)


async def enqueue_file_scan(scan: FileScan) -> None:
    try:
        await scan_music_files.configure(
            lock=f"folders-{scan.library_id}", queueing_lock=f"file-scan-{scan.id}"
        ).defer_async(scan_id=scan.id)
    except AlreadyEnqueued:
        pass


async def schedule_due_folder_scans(now: dt.datetime | None = None) -> int | None:
    """Queue the scheduled scan of the library's own folders, when some are due: of them all
    when they all are, else of the first that is (the next follows at the next look).
    Nothing while a scan is waiting or under way. Returns the scan queued."""
    from humpback import music_folders, own_library

    now = now or dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return None
        busy = await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == own.id,
                FileScan.kind.in_(("scan", "quick")),
                FileScan.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if busy is not None:
            return None
        every = dt.timedelta(hours=await own_library.scan_every(db))
        due, everything = await music_folders.due(db, own, every, now)
        # (Read quickly at first, and Get started not closed for a while: the rest now. Not
        # again after that failed: then it waits for the schedule, and the admins are told.)
        quickly = await own_library.read_quickly(db, own.id)
        last = await db.scalar(
            select(FileScan.params)
            .where(FileScan.library_id == own.id, FileScan.kind == "scan")
            .order_by(FileScan.id.desc())
            .limit(1)
        )
        failed = bool((last or {}).get("gave_up"))
        if quickly is not None and now - quickly >= own_library.QUICK_WAIT and not failed:
            due, everything = [0], True
        if not due:
            return None
        scan = FileScan(
            library_id=own.id,
            folder_id=None if everything else due[0],
            status="queued",
            params={"by": "schedule"},
        )
        db.add(scan)
        await db.commit()
        await db.refresh(scan)
        await enqueue_file_scan(scan)
        return scan.id


@app.periodic(cron="3-59/5 * * * *", periodic_id="schedule-folder-scans")
@app.task(
    name="humpback.worker.schedule_folder_scans",
    queue="maintenance",
    queueing_lock="schedule-folder-scans",
)
async def schedule_folder_scans(timestamp: int) -> None:
    """Every 5 minutes: the scheduled scan of the music folders scanned automatically, when
    it's due (how often is set on Settings → Library → Folders)."""
    if (scan_id := await schedule_due_folder_scans()) is not None:
        log.info("queued the scheduled folder scan %d", scan_id)


async def look_at_music_folders() -> list[int]:
    """Look at the folders inside the library's own music folders (not at their files), and
    queue a small scan of those that have changed (humpback.tags.look). Nothing while a scan
    is waiting or under way. Returns the scans queued."""
    from humpback import own_library
    from humpback.tags import look

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return []
        busy = await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == own.id,
                FileScan.kind.in_(("scan", look.KIND)),
                FileScan.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if busy is not None:
            return []
        scans = await look.look(db, own)
        for scan in scans:
            await enqueue_file_scan(scan)
        return [scan.id for scan in scans]


@app.periodic(cron="* * * * *", periodic_id="look-at-music-folders")
@app.task(
    name="humpback.worker.look_at_folders",
    queue="maintenance",
    queueing_lock="look-at-music-folders",
)
async def look_at_folders(timestamp: int) -> None:
    """Every minute: which folders in the music folders have changed, told from the folders
    alone; those are read by a small scan."""
    if scans := await look_at_music_folders():
        log.info("queued a quick scan of what changed: %s", scans)


@app.task(name="humpback.worker.identify_music_files", queue="files")
async def identify_music_files(job_id: int) -> None:
    from humpback.tags.identify import run_identify

    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_identify(db, http, get_settings(), job_id)


async def enqueue_identify(job: FileScan) -> None:
    """Identify files by sound. Reads files only, so it may run beside scans and edits."""
    try:
        await identify_music_files.configure(
            lock=f"identify-{job.library_id}", queueing_lock=f"identify-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.plan_renames", queue="files")
async def plan_renames(job_id: int) -> None:
    from humpback.tags.rename import run_rename_plan

    async with get_sessionmaker()() as db:
        await run_rename_plan(db, job_id)


async def enqueue_rename_plan(job: FileScan) -> None:
    """A dry run of renaming files (reads folders; waits for scans and edits)."""
    try:
        await plan_renames.configure(
            lock=f"folders-{job.library_id}", queueing_lock=f"rename-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.find_duplicates", queue="files")
async def find_duplicates(job_id: int) -> None:
    from humpback.tags.duplicates import run_duplicates

    async with get_sessionmaker()() as db:
        await run_duplicates(db, get_settings(), job_id)


async def enqueue_duplicates(job: FileScan) -> None:
    """Finding duplicate files (fingerprints the candidates; waits for scans and edits)."""
    try:
        await find_duplicates.configure(
            lock=f"folders-{job.library_id}", queueing_lock=f"dupes-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.look_up_lyrics", queue="files")
async def look_up_lyrics(job_id: int) -> None:
    from humpback.tags.lyrics import run_lookup

    async with (
        httpx.AsyncClient() as http,
        get_sessionmaker()() as db,
    ):
        await run_lookup(db, http, get_settings(), job_id)


async def enqueue_lyrics_lookup(job: FileScan) -> None:
    """Looking up lyrics (mostly waiting on LRCLIB: its own lock, so scans aren't held up)."""
    try:
        await look_up_lyrics.configure(
            lock=f"lyrics-{job.library_id}", queueing_lock=f"lyrics-{job.id}"
        ).defer_async(job_id=job.id)
    except AlreadyEnqueued:
        pass


@app.task(name="humpback.worker.apply_tag_changes", queue="files")
async def apply_tag_changes(set_id: int) -> None:
    async with (
        httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http,
        get_sessionmaker()() as db,
    ):
        await run_tag_change_set(db, http, get_settings(), set_id)


@app.task(name="humpback.worker.read_every_tag", queue="files")
async def read_every_tag(library_id: int, file_ids: list[int]) -> None:
    from humpback.tags.editor import read_every_tag as read

    async with get_sessionmaker()() as db:
        await read(db, library_id, file_ids)


async def enqueue_every_tag(library_id: int, file_ids: list[int]) -> None:
    """Every tag of the files the tag editor has open, read for it (not a scan: no lock)."""
    await read_every_tag.defer_async(library_id=library_id, file_ids=file_ids)


async def enqueue_tag_changes(change_set: TagChangeSet) -> None:
    """Apply an edit. One file job per server at a time (scans and edits don't overlap)."""
    try:
        await apply_tag_changes.configure(
            lock=f"folders-{change_set.library_id}", queueing_lock=f"tag-set-{change_set.id}"
        ).defer_async(set_id=change_set.id)
    except AlreadyEnqueued:
        pass


@app.task(
    name="humpback.worker.write_known_tags", queue="maintenance", queueing_lock="write-known-tags"
)
async def write_known_tags(reason: str = "asked", user_id: int | None = None) -> None:
    """Write what the library knows into the files, by the settings (humpback.tags.writing):
    asked for ("Write now"), or after a scan or lookups when that's the choice."""
    from humpback import own_library
    from humpback.tags import writing

    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        if own is None:
            return
        chosen = await writing.settings(db)
        if reason != "asked" and chosen["when"] != reason:
            return
        change_set = await writing.write(
            db, own, user_id if reason == "asked" else None, get_settings().data_dir
        )
    if change_set is not None:
        log.info("Writing what the library knows (%s): change set %d", reason, change_set.id)
        await enqueue_tag_changes(change_set)


async def enqueue_write_known_tags(reason: str = "asked", user_id: int | None = None) -> bool:
    """(One at a time.) False: one is waiting already."""
    try:
        await write_known_tags.defer_async(reason=reason, user_id=user_id)
    except AlreadyEnqueued:
        return False
    return True


@app.periodic(cron="41 * * * *", periodic_id="write-known-tags")
@app.task(
    name="humpback.worker.write_known_tags_on_schedule",
    queue="maintenance",
    queueing_lock="write-known-tags-schedule",
)
async def write_known_tags_on_schedule(timestamp: int) -> None:
    """Hourly: on a schedule, at the hour (and day) chosen, what the library knows is written
    into the files."""
    from humpback.tags import writing

    async with get_sessionmaker()() as db:
        chosen = await writing.settings(db)
        last = await writing.last_run(db)
    at = dt.datetime.fromisoformat(last["at"]) if last and last.get("at") else None
    if writing.due(chosen, dt.datetime.now(dt.UTC), at):
        await enqueue_write_known_tags("schedule")


@app.periodic(cron="*/2 * * * *", periodic_id="quality-upgrades")
@app.task(
    name="humpback.worker.put_quality_upgrades_in_place",
    queue="maintenance",
    queueing_lock="quality-upgrades",
)
async def put_quality_upgrades_in_place(timestamp: int) -> None:
    """Every two minutes, while a copy chosen for a quality upgrade isn't in place yet: when
    Lidarr holds its download back (its profile doesn't rank it above the files), Lidarr is
    told to import it anyway (humpback.better_copy.finish)."""
    from humpback import better_copy, lidarr
    from humpback.db.models import QualityUpgrade

    async with get_sessionmaker()() as db:
        waiting = await db.scalar(
            select(QualityUpgrade.id)
            .where(QualityUpgrade.state.in_(("waiting", "importing")))
            .limit(1)
        )
        if waiting is None:
            return
        async with httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http:
            found = await lidarr.connected(db, get_settings(), http)
            if found is None:
                return
            stats = await better_copy.finish(db, found.client)
    if stats:
        log.info("quality upgrades: %s", dict(stats))


@app.periodic(cron="*/2 * * * *", periodic_id="tag-new-arrivals")
@app.task(
    name="humpback.worker.tag_new_arrivals", queue="maintenance", queueing_lock="tag-new-arrivals"
)
async def tag_new_arrivals(timestamp: int) -> None:
    """Every two minutes: what's arrived in the music folders whose arrivals are tagged, once
    its folder has settled, gets its MusicBrainz release's tags (humpback.tags.arrivals)."""
    from humpback.db.models import TagArrival
    from humpback.tags import arrivals

    async with get_sessionmaker()() as db:
        waiting = await db.scalar(
            select(TagArrival.id).where(TagArrival.state == "waiting").limit(1)
        )
        if waiting is None:
            return
        async with httpx.AsyncClient(headers={"User-Agent": f"Humpback/{__version__}"}) as http:
            stats = await arrivals.run(db, http, get_settings())
    if stats["tagged"] or stats["check"] or stats["left"]:
        log.info("new arrivals: %s", stats)
