"""Health endpoint used by Docker healthchecks, the UI's status indicator, and the iPhone app
(which reads the API level from it before signing in)."""

from __future__ import annotations

import datetime as dt
import logging

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from humpback import __commit__, __version__, watchdog
from humpback.api.app_api import API_LEVEL, API_OLDEST
from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.schemas import HealthOut, WorkerHealth
from humpback.db.instance import get_worker_heartbeat
from humpback.player import dj_log

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["health"])

WORKER_STALE_AFTER = dt.timedelta(minutes=3)


def worker_is_healthy(last: dt.datetime | None, now: dt.datetime | None = None) -> bool:
    if last is None:
        return False
    return (now or dt.datetime.now(dt.UTC)) - last < WORKER_STALE_AFTER


@router.get("/health", response_model=HealthOut)
async def health(db: DbDep, response: Response) -> HealthOut:
    database = True
    heartbeat = None
    try:
        await db.execute(text("SELECT 1"))
        heartbeat = await get_worker_heartbeat(db)
    except SQLAlchemyError:
        log.exception("health check: database unavailable")
        database = False
    worker = WorkerHealth(healthy=worker_is_healthy(heartbeat), last_heartbeat=heartbeat)
    # Routes written as plain functions wait for a thread: none free means they hang.
    threads = not watchdog.threads_late()
    if not threads:
        log.warning("health check: no free thread for %.0f s", watchdog.threads_waiting_s())
    if not database or not threads:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(
        status="ok" if database and threads and worker.healthy else "degraded",
        version=__version__,
        commit=__commit__,
        database=database,
        worker=worker,
        api_level=API_LEVEL,
        api_oldest=API_OLDEST,
    )


@router.get("/dev", include_in_schema=False)
async def dev_mode(settings: SettingsDep) -> dict[str, bool]:
    """Whether this server runs in dev mode (MODE=dev): settings still being tried out are
    shown. Left out of the API's description on purpose."""
    return {"dev": settings.mode.strip().lower() == "dev"}


@router.get("/dev/dj-log", include_in_schema=False)
async def dev_dj_log(settings: SettingsDep, user: UserDep) -> list[dict[str, object]]:
    """Dev mode: why the DJs picked what they picked for the person, oldest first (`at`: ms
    since the epoch). Left out of the API's description on purpose; not there outside dev mode."""
    if settings.mode.strip().lower() != "dev":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return [{"at": round(at * 1000), "text": text} for at, text in dj_log.read(user.id)]
