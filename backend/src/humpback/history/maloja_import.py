"""Background job: import the scrobbles on a Maloja server into `listens`.

Maloja (self-hosted) answers its scrobbles a page at a time, newest first, on
`/apis/mlj_1/scrobbles`. A server that keeps them private wants its API key (`key`). Each
scrobble has its time, the track's artists, title and album, and how long was listened to.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.db.models import ListenImport
from humpback.history.duplicates import mark_duplicates
from humpback.history.lastfm import Scrobble
from humpback.history.lastfm_import import Sleep, utcnow
from humpback.history.store import add_listens, scrobble_row, stopped_import
from humpback.jobs import JobStopped, check_stop
from humpback.security.crypto import TokenCipher

log = logging.getLogger(__name__)

PAGE = 500
MAX_ATTEMPTS = 5
RETRY_DELAY = 2.0
REQUEST_INTERVAL = 0.2  # a server of someone's own: still, gently
KEY_PURPOSE = "listen_import.secret"  # the encryption purpose of the key kept for the run


class MalojaError(Exception):
    def __init__(self, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


def server_address(typed: str) -> str:
    """The server's address as it's kept: http(s), no trailing slash, no query. Raises
    MalojaError for something that isn't one."""
    text = typed.strip().rstrip("/")
    if "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise MalojaError("That isn't a Maloja server's address (like http://maloja.local:42010).")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


async def maloja_get(
    http: httpx.AsyncClient, server: str, key: str | None, **params: Any
) -> dict[str, Any]:
    if key:
        params["key"] = key
    try:
        resp = await http.get(
            f"{server}/apis/mlj_1/scrobbles",
            params=params,
            timeout=60,
            headers={"User-Agent": f"Humpback/{__version__}"},
        )
    except httpx.HTTPError as exc:
        raise MalojaError(
            f"Could not reach the Maloja server at {server}.", transient=True
        ) from exc
    if resp.status_code in (401, 403):
        raise MalojaError("The Maloja server wants an API key (or a different one).")
    if resp.status_code == 404:
        raise MalojaError(f"There's no Maloja server at {server}.")
    if resp.status_code >= 500 or resp.status_code == 429:
        raise MalojaError(
            f"The Maloja server is unavailable (HTTP {resp.status_code}).", transient=True
        )
    try:
        data = resp.json()
    except ValueError:
        data = None
    if (
        resp.status_code != 200
        or not isinstance(data, dict)
        or not isinstance(data.get("list"), list)
    ):
        raise MalojaError(f"That doesn't answer like a Maloja server (HTTP {resp.status_code}).")
    return data


async def check_server(http: httpx.AsyncClient, server: str, key: str | None) -> None:
    """Raises MalojaError when the server can't be read from."""
    await maloja_get(http, server, key, page=0, perpage=1)


def parse_scrobble(item: dict[str, Any]) -> tuple[Scrobble, int | None] | None:
    """A scrobble as a Scrobble and how long it was listened to (ms); None if incomplete."""
    track = item.get("track") or {}
    when = item.get("time")
    artists = [str(a).strip() for a in (track.get("artists") or []) if str(a).strip()]
    title = str(track.get("title") or "").strip()
    if not isinstance(when, int) or not artists or not title:
        return None
    album = track.get("album")
    album_title = album.get("albumtitle") if isinstance(album, dict) else None
    duration = item.get("duration")
    scrobble = Scrobble(
        listened_at=dt.datetime.fromtimestamp(when, dt.UTC),
        artist=artists[0],
        album=str(album_title).strip() or None if album_title else None,
        track=title,
        artist_mbid=None,
        release_mbid=None,
        recording_mbid=None,
    )
    ms = duration * 1000 if isinstance(duration, int) and duration > 0 else None
    return scrobble, ms


async def _fetch(
    http: httpx.AsyncClient, server: str, key: str | None, page: int, sleep: Sleep
) -> dict[str, Any]:
    error: MalojaError | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return await maloja_get(http, server, key, page=page, perpage=PAGE)
        except MalojaError as exc:
            if not exc.transient:
                raise
            error = exc
            if attempt < MAX_ATTEMPTS:
                await sleep(RETRY_DELAY * 2 ** (attempt - 1))
    assert error is not None
    raise error


async def run_maloja_import(
    db: AsyncSession,
    http: httpx.AsyncClient,
    cipher: TokenCipher,
    import_id: int,
    *,
    sleep: Sleep = asyncio.sleep,
) -> None:
    """Walk the server's scrobbles a page at a time, keeping those in the import's window.

    The page reached is saved after each, so a failed import resumes there. (Pages are
    counted from the newest, so scrobbles made meanwhile shift them a little: the overlap is
    ignored on insert.)
    """
    job = await db.get(ListenImport, import_id)
    if job is None or job.status != "queued":
        return
    now = utcnow()
    job.status = "running"
    job.started_at = job.started_at or now
    job.updated_at = now
    job.error = None
    await db.commit()

    try:
        key = cipher.decrypt(job.secret_enc, purpose=KEY_PURPOSE) if job.secret_enc else None
        progress = dict(job.progress)
        stats = {"added": 0, "existing": 0, **job.stats}
        page = int(progress.get("page", -1)) + 1
        while True:
            await check_stop(db, ListenImport, job.id)
            data = await _fetch(http, job.username, key, page, sleep)
            items = [i for i in data["list"] if isinstance(i, dict)]
            rows = []
            for parsed in (parse_scrobble(i) for i in items):
                if parsed is None:
                    continue
                scrobble, duration = parsed
                if scrobble.listened_at > job.window_to or (
                    job.window_from is not None and scrobble.listened_at <= job.window_from
                ):
                    continue
                row = scrobble_row(job.user_id, job.id, "maloja", scrobble)
                row["duration_ms"] = duration
                rows.append(row)
            added = await add_listens(db, job.user_id, rows)
            stats["added"] += added
            stats["existing"] += len(rows) - added
            times = [i["time"] for i in items if isinstance(i.get("time"), int)]
            # Newest first: once a page is older than the window, the rest are too.
            past = (
                job.window_from is not None
                and bool(times)
                and max(times) <= job.window_from.timestamp()
            )
            next_page = (data.get("pagination") or {}).get("next_page")
            finished = not items or past or (len(items) < PAGE and not next_page)
            progress = {
                "page": page,
                "done": int(progress.get("done", 0)) + len(rows),
                "total": progress.get("total", 0),
            }
            job.progress = progress
            job.stats = dict(stats)
            job.updated_at = utcnow()
            await db.commit()
            if finished:
                break
            page += 1
            await sleep(REQUEST_INTERVAL)
        # Each page was compared as it was stored; once more over the whole history, for
        # plays stored before that.
        await mark_duplicates(db, job.user_id)
        job.status = "succeeded"
        job.secret_enc = None  # (done with: a new import asks again)
    except JobStopped as stopped:
        await db.rollback()
        job = await db.get(ListenImport, import_id, populate_existing=True) or job
        job.status = "failed"
        job.error = await stopped_import(db, job, stopped.cancel)
    except Exception as exc:
        if not isinstance(exc, MalojaError):
            log.exception("listen import %s failed", import_id)
        await db.rollback()
        failed = await db.get(ListenImport, import_id, populate_existing=True)
        if failed is None:
            return
        job = failed
        job.status = "failed"
        job.error = (
            str(exc) if isinstance(exc, MalojaError) else "Unexpected error; see the worker log."
        )
    finished_at = utcnow()
    job.finished_at = finished_at
    job.updated_at = finished_at
    await db.commit()
