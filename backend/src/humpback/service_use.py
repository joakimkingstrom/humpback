"""How much this server asks of each outside service: its requests, what came back and when
the last was, day by day for 30 days, for the services' cards (Settings → Services).

Counted where every request leaves (httpx's transport), by the host asked, so nothing that
asks has to say so. Each process counts in memory and adds what it counted to the database
every minute (`counting`), and once more as it stops; the cards add what this process
hasn't written yet.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import ServiceUse

log = logging.getLogger(__name__)

DAYS = 30  # kept
EVERY = 60.0  # seconds between writes

# The hosts each service answers on (and those under them), as its card names it.
HOSTS: dict[str, str] = {
    "musicbrainz.org": "musicbrainz",
    "acoustid.org": "acoustid",
    "secondhandsongs.com": "secondhandsongs",
    "wikipedia.org": "wikipedia",
    "wikidata.org": "wikipedia",
    "wikimedia.org": "wikipedia",
    "last.fm": "lastfm",
    "audioscrobbler.com": "lastfm",
    "lastfm.freetls.fastly.net": "lastfm",
    "critiquebrainz.org": "critiquebrainz",
    "discogs.com": "discogs",
    "deezer.com": "deezer",
    "dzcdn.net": "deezer",
    "itunes.apple.com": "itunes",
    "mzstatic.com": "itunes",
    "coverartarchive.org": "coverartarchive",
    "archive.org": "coverartarchive",
    "fanart.tv": "fanart",
    "tidal.com": "tidal",
    "spotify.com": "spotify",
    "scdn.co": "spotify",
    "setlist.fm": "setlistfm",
    "ticketmaster.com": "ticketmaster",
    "jambase.com": "jambase",
    "datathistle.com": "datathistle",
    "unsplash.com": "unsplash",
    "ipify.org": "ipify",
    "lrclib.net": "lrclib",
    "listenbrainz.org": "listenbrainz",
}


def service_of(host: str) -> str | None:
    """Which service a host is (None: none of them)."""
    host = host.lower().rstrip(".")
    parts = host.split(".")
    for n in range(len(parts) - 1):
        found = HOSTS.get(".".join(parts[n:]))
        if found is not None:
            return found
    return None


@dataclass
class Used:
    requests: int = 0
    bytes: int = 0
    last_at: dt.datetime | None = None


# What this process has counted and not written yet, by (day, service).
_counted: dict[tuple[dt.date, str], Used] = {}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _asked(service: str) -> tuple[dt.date, str]:
    now = _now()
    key = (now.date(), service)
    used = _counted.setdefault(key, Used())
    used.requests += 1
    used.last_at = now
    return key


class _Counting(httpx.AsyncByteStream):
    """A response's body, counted as it's read."""

    def __init__(self, inner: httpx.AsyncByteStream, key: tuple[dt.date, str]) -> None:
        self._inner, self._key = inner, key

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._inner:
            _counted.setdefault(self._key, Used()).bytes += len(chunk)
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()


_sending = httpx.AsyncHTTPTransport.handle_async_request


async def _counted_request(
    self: httpx.AsyncHTTPTransport, request: httpx.Request
) -> httpx.Response:
    service = service_of(request.url.host)
    if service is None:
        return await _sending(self, request)
    key = _asked(service)
    response = await _sending(self, request)
    if isinstance(response.stream, httpx.AsyncByteStream):
        response.stream = _Counting(response.stream, key)
    return response


def install() -> None:
    """Count every request this process sends to the services (once is enough)."""
    httpx.AsyncHTTPTransport.handle_async_request = _counted_request  # type: ignore[method-assign]


async def write(db: AsyncSession) -> None:
    """Add what this process counted to the database, and forget days past keeping."""
    counted = dict(_counted)
    _counted.clear()
    for (day, service), used in counted.items():
        if used.last_at is None:
            continue
        stmt = insert(ServiceUse).values(
            day=day,
            service=service,
            requests=used.requests,
            bytes=used.bytes,
            last_at=used.last_at,
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["day", "service"],
                set_={
                    "requests": ServiceUse.requests + stmt.excluded.requests,
                    "bytes": ServiceUse.bytes + stmt.excluded.bytes,
                    "last_at": func.greatest(ServiceUse.last_at, stmt.excluded.last_at),
                },
            )
        )
    await db.execute(delete(ServiceUse).where(ServiceUse.day < _now().date() - dt.timedelta(DAYS)))
    await db.commit()


async def _write_now() -> None:
    from humpback.db import get_sessionmaker

    try:
        async with get_sessionmaker()() as db:
            await write(db)
    except Exception:  # (counting never stops anything else)
        log.warning("Couldn't write how much the services were asked", exc_info=True)


@contextlib.asynccontextmanager
async def counting() -> AsyncIterator[None]:
    """While a process runs: count, and write every minute and as it stops."""
    install()

    async def every_minute() -> None:
        while True:
            await asyncio.sleep(EVERY)
            await _write_now()

    task = asyncio.create_task(every_minute())
    try:
        yield
    finally:
        task.cancel()
        await _write_now()


async def overview(db: AsyncSession) -> dict[str, Used]:
    """Each service's last 30 days: requests, what came back, and the last request (with
    what this process hasn't written yet)."""
    table = ServiceUse
    since = _now().date() - dt.timedelta(DAYS)
    out: dict[str, Used] = {}
    rows = await db.execute(
        select(
            table.service,
            func.sum(table.requests),
            func.sum(table.bytes),
            func.max(table.last_at),
        )
        .where(table.day >= since)
        .group_by(table.service)
    )
    for service, requests, size, last_at in rows:
        out[service] = Used(int(requests or 0), int(size or 0), last_at)
    for (day, service), used in _counted.items():
        if day < since:
            continue
        now = out.setdefault(service, Used())
        now.requests += used.requests
        now.bytes += used.bytes
        if used.last_at and (now.last_at is None or used.last_at > now.last_at):
            now.last_at = used.last_at
    return out
