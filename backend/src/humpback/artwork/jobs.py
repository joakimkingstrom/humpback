"""Background artwork jobs."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import random
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.artwork import service as art
from humpback.artwork import sources, undo
from humpback.artwork.images import Transform
from humpback.artwork.text import TextLogo
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import Artist, ArtistArtwork, ArtworkJob, LibraryConnection, UserItemState
from humpback.jobs import JobStopped, check_stop
from humpback.plex.server import client_for

log = logging.getLogger(__name__)

Runner = Callable[
    [AsyncSession, httpx.AsyncClient, Settings, ArtworkJob, LibraryConnection], Awaitable[None]
]


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


async def job_artists(db: AsyncSession, job: ArtworkJob, conn: LibraryConnection) -> list[int]:
    """The artists a job covers: the given keys, or every artist with the given status
    ("all": any) whose name contains `q`, as the Artwork page lists them."""
    keys = job.params.get("item_keys")
    if keys:
        return [int(k) for k in keys]
    status = job.params.get("status", "none")
    q = str(job.params.get("q") or "").strip()
    current = func.coalesce(ArtistArtwork.status, "none")
    filters = [] if status == "all" else [current == status]
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(Artist.title.ilike(f"%{escaped}%", escape="\\"))
    rows = await db.scalars(
        select(Artist.item_key)
        .join(
            UserItemState,
            (UserItemState.user_id == conn.user_id)
            & (UserItemState.library_id == Artist.library_id)
            & (UserItemState.item_key == Artist.item_key),
        )
        .outerjoin(
            ArtistArtwork,
            (ArtistArtwork.library_id == Artist.library_id)
            & (ArtistArtwork.item_key == Artist.item_key),
        )
        .where(
            Artist.library_id == conn.library_id,
            Artist.section_key.in_(conn.music_section_keys),
            *filters,
        )
        .order_by(func.lower(func.coalesce(Artist.title_sort, Artist.title)))
    )
    return list(rows)


async def run_fanart(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    job: ArtworkJob,
    conn: LibraryConnection,
) -> None:
    """Apply each artist's most-liked fanart.tv logo with the job's transform."""
    api_key, _ = await get_fanart_api_key(db, settings)
    if not api_key:
        raise art.ArtworkError("fanart.tv isn't set up: an admin can add an API key in Settings.")
    client = client_for(settings, http, conn)
    transform = Transform.model_validate(job.params.get("transform") or {})
    keys = await job_artists(db, job, conn)
    stats = {"applied": 0, "no_mbid": 0, "no_logo": 0, "failed": 0, "folder_errors": 0, **job.stats}
    done = int(job.progress.get("done", 0))  # resume after a restart
    job.progress = {"done": done, "total": len(keys)}
    await db.commit()
    for key in keys[done:]:
        await check_stop(db, ArtworkJob, job.id)
        artist = await db.get(Artist, (conn.library_id, key))
        if artist is not None:
            try:
                mbid = await art.artist_mbid(db, http, settings, artist)
                logos = (
                    await sources.fanart_logos(http, settings.fanart_api_url, api_key, mbid)
                    if mbid
                    else []
                )
                if not mbid:
                    stats["no_mbid"] += 1
                elif not logos:
                    stats["no_logo"] += 1
                else:
                    spec = art.SourceSpec(
                        kind="candidate", token=art.sign_ref(settings, logos[0].url)
                    )
                    before = await undo.remember(db, client, job, "artists", key)
                    applied = await art.apply(
                        db,
                        http,
                        settings,
                        client,
                        artist,
                        spec,
                        transform,
                        conn.user_id,
                        fanart_id=str(logos[0].extra.get("id") or "") or None,
                        by_job=True,
                    )
                    undo.keep(job, "artists", key, before)
                    stats["applied"] += 1
                    if applied.folder_error:
                        stats["folder_errors"] += 1
            except (art.ArtworkError, sources.SourceError) as exc:
                log.info("fanart logo for %s failed: %s", artist.title, exc)
                stats["failed"] += 1
        done += 1
        job.progress = {"done": done, "total": len(keys)}
        job.stats = dict(stats)
        job.updated_at = utcnow()
        await db.commit()


async def run_text(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    job: ArtworkJob,
    conn: LibraryConnection,
) -> None:
    """Give each artist a text logo of their name: in the job's one font and colour, or one
    picked at random from its fonts and colours (the same pick if the job is run again)."""
    client = client_for(settings, http, conn)
    transform = Transform.model_validate(job.params.get("transform") or {})
    fonts = [str(f) for f in job.params.get("fonts") or []]
    colours = [str(c) for c in job.params.get("colours") or []]
    case = str(job.params.get("case") or "none")
    if not fonts or not colours:
        raise art.ArtworkError("Choose at least one font and one colour.")
    keys = await job_artists(db, job, conn)
    stats = {"applied": 0, "failed": 0, "folder_errors": 0, **job.stats}
    done = int(job.progress.get("done", 0))  # resume after a restart
    job.progress = {"done": done, "total": len(keys)}
    await db.commit()
    for key in keys[done:]:
        await check_stop(db, ArtworkJob, job.id)
        artist = await db.get(Artist, (conn.library_id, key))
        if artist is not None:
            pick = random.Random(f"{job.id}:{key}")  # noqa: S311 - not for security
            try:
                logo = TextLogo(
                    text=artist.title[:120],
                    font=pick.choice(fonts),
                    color=pick.choice(colours),
                    case=case,
                )
                spec = art.SourceSpec(kind="text", text=logo)
                before = await undo.remember(db, client, job, "artists", key)
                applied = await art.apply(
                    db, http, settings, client, artist, spec, transform, conn.user_id
                )
                undo.keep(job, "artists", key, before)
                stats["applied"] += 1
                if applied.folder_error:
                    stats["folder_errors"] += 1
            except (art.ArtworkError, ValueError) as exc:
                log.info("text logo for %s failed: %s", artist.title, exc)
                stats["failed"] += 1
        done += 1
        job.progress = {"done": done, "total": len(keys)}
        job.stats = dict(stats)
        job.updated_at = utcnow()
        await db.commit()


async def wind_up(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    job: ArtworkJob,
    conn: LibraryConnection | None,
    stopped: JobStopped,
) -> str:
    """Wind a stopped job up (the worker's, or the API's when no worker has it); what to
    tell the user."""
    if job.kind == "export":
        if job.result_path:
            await asyncio.to_thread(Path(job.result_path).unlink, missing_ok=True)
        job.result_path = None
        return "Stopped: nothing was exported."
    if not stopped.cancel or conn is None:
        return "Stopped. What it changed so far stays." if job.undo else "Stopped."
    put = await undo.put_back(db, client_for(settings, http, conn), job)
    job.undo = {}
    if not put:
        return "Cancelled. It hadn't changed anything yet."
    return (
        f"Cancelled: {put} {'picture was' if put == 1 else 'pictures were'} put back as they were."
    )


def _runners() -> dict[str, Runner]:
    from humpback.artwork import covers, packs

    return {
        "fanart": run_fanart,
        "text": run_text,
        "export": packs.run_export,
        "import": packs.run_import,
        "covers": covers.run_best_covers,
    }


async def run_job(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, job_id: int
) -> None:
    job = await db.get(ArtworkJob, job_id)
    if job is None or job.status != "queued":
        return
    conn = await db.get(LibraryConnection, job.connection_id)
    if conn is None:
        return
    now = utcnow()
    job.status = "running"
    job.started_at = job.started_at or now
    job.updated_at = now
    job.error = None
    await db.commit()
    try:
        await _runners()[job.kind](db, http, settings, job, conn)
        job.status = "succeeded"
    except JobStopped as stopped:
        await db.rollback()
        job = await db.get(ArtworkJob, job_id, populate_existing=True) or job
        job.status = "failed"
        owner = await db.get(LibraryConnection, job.connection_id, populate_existing=True)
        job.error = await wind_up(db, http, settings, job, owner, stopped)
    except Exception as exc:
        if not isinstance(exc, art.ArtworkError):
            log.exception("artwork job %s failed", job_id)
        await db.rollback()
        failed = await db.get(ArtworkJob, job_id, populate_existing=True)
        if failed is None:
            return
        job = failed
        job.status = "failed"
        job.error = (
            str(exc)
            if isinstance(exc, art.ArtworkError)
            else "Unexpected error; see the worker log."
        )
    finished = utcnow()
    job.finished_at = finished
    job.updated_at = finished
    await db.commit()
