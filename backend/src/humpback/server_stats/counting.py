"""Each process counts as it goes, and writes what it counted every minute (and once more as it
stops), as humpback.service_use does:

- the audio it sends, in all and by person (`sent`);
- how long the database's answers take, and the media service's first bytes (`took`);
- the requests that came through Cloudflare, and the data centre they came through
  (`through_cloudflare`);
- the media service's files open now (`file_open`);
- in the web app (which can reach them): the bytes Tailscale has sent since it started, and
  how many connections cloudflared's tunnel has;
- its container's CPU and memory, and in the web app the longest anything waited for it
  (`busy`); the worker also the whole machine's, and the analyser's
  (from the file the analyser keeps beside its results: humpback_sonic's usage.json).

A minute's row is shared by every process that writes to it: counts are added together,
the rest is the highest any of them saw (each web process sees the same container).
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import logging
import statistics
import time
from collections import deque
from collections.abc import AsyncIterator, Iterator
from typing import Any

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import metrics
from humpback.server_stats import busy, machine

log = logging.getLogger(__name__)

EVERY = 60.0  # seconds between writes
KEEP = dt.timedelta(days=8)  # samples kept (Server stats shows up to seven days)
NOW_PLAYING_KEEP = dt.timedelta(days=1)
TIMINGS = 5000  # the most timings kept between two writes
ANALYSER_FRESH = dt.timedelta(minutes=3)  # an older usage.json: the analyser isn't running

_part: str | None = None  # this process's container: "web" or "worker"
_sent = 0
_by_person: dict[tuple[dt.date, int], int] = {}
_timings: dict[str, deque[float]] = {
    "database": deque(maxlen=TIMINGS),
    "media": deque(maxlen=TIMINGS),
}
_cloudflare = 0
_edge: str | None = None
_open = 0
_machine_before: tuple[int, int] | None = None
_own_before: tuple[int, float] | None = None


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def sent(user_id: int | None, size: int) -> None:
    """Audio sent: `size` bytes, to this person (None: a public link's listener)."""
    global _sent
    _sent += size
    metrics.SENT.inc(size)
    if user_id is not None:
        key = (_now().date(), user_id)
        _by_person[key] = _by_person.get(key, 0) + size


def took(part: str, ms: float) -> None:
    """How long the database's answer, or the media service's first bytes, took (kept in
    the web app only: the worker's long jobs aren't what a person waits for)."""
    if _part == "web":
        _timings[part].append(ms)


def through_cloudflare(ray: str) -> None:
    """A request that came through Cloudflare (its CF-Ray header ends in the data centre's
    code: "8f2c1a9b4e6d7f01-ARN")."""
    global _cloudflare, _edge
    _cloudflare += 1
    _, _, edge = ray.rpartition("-")
    if edge.isalpha() and len(edge) == 3:
        _edge = edge.upper()


@contextlib.contextmanager
def file_open() -> Iterator[None]:
    """While a file is read from the media service (streamed, or converted)."""
    global _open
    _open += 1
    try:
        yield
    finally:
        _open -= 1


def _percentiles(values: list[float]) -> tuple[float | None, float | None]:
    """The median and the 95th percentile (None: nothing timed)."""
    if not values:
        return None, None
    ordered = sorted(values)
    slow = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return round(statistics.median(ordered), 2), round(slow, 2)


def analyser_usage(sonic_dir: Any) -> dict[str, Any] | None:
    """What the analyser last said it uses (its usage.json), if it's still running."""
    try:
        data = json.loads((sonic_dir / "usage.json").read_text())
        at = dt.datetime.fromisoformat(data["at"])
    except OSError, ValueError, KeyError, TypeError:
        return None
    if _now() - at > ANALYSER_FRESH or not isinstance(data, dict):
        return None
    return dict(data)


def _readings() -> list[dict[str, Any]]:
    """This minute's rows (what's been counted since the last write is taken and forgotten)."""
    global _sent, _cloudflare, _edge, _machine_before, _own_before
    rows: list[dict[str, Any]] = []
    own = machine.own_cpu_usec()
    own_now = (own, time.monotonic()) if own is not None else None
    rows.append(
        {
            "part": _part,
            "cpu": machine.own_share(_own_before, own_now),
            "memory": machine.own_memory(),
            "sent": _sent,
            # (The web app: the longest a request could have waited, humpback.server_stats.busy.)
            "slow_ms": busy.taken_ms() if _part == "web" else None,
        }
    )
    _own_before, _sent = own_now, 0
    if _part == "worker":
        times = machine.cpu_times()
        used = machine.memory()
        rows.append(
            {
                "part": "machine",
                "cpu": machine.busy_share(_machine_before, times),
                "memory": used[0] if used else None,
                "memory_total": used[1] if used else None,
            }
        )
        _machine_before = times
        from humpback.config import get_settings

        usage = analyser_usage(get_settings().sonic_db.parent)
        if usage is not None:
            rows.append(
                {
                    "part": "analyser",
                    "cpu": usage.get("cpu"),
                    "memory": usage.get("memory"),
                    "note": str(usage["left"]) if isinstance(usage.get("left"), int) else None,
                }
            )
    for part, timings in _timings.items():
        typical, slow = _percentiles(list(timings))
        timings.clear()
        row: dict[str, Any] = {"part": part, "typical_ms": typical, "slow_ms": slow}
        if part == "media" and _part == "web":
            row["open"] = _open
        if typical is not None or "open" in row:
            rows.append(row)
    if _cloudflare:
        rows.append({"part": "cloudflare", "requests": _cloudflare, "note": _edge})
        _cloudflare = 0
    return [r for r in rows if r["part"]]


async def _tailscale() -> dict[str, Any] | None:
    """What Tailscale has sent since it started (its peers' TxBytes), if it's there."""
    from humpback import tailscale
    from humpback.config import get_settings

    settings = get_settings()
    if not tailscale.available(settings):
        return None
    try:
        data = await tailscale.raw_status(settings)
    except Exception:  # (not up just now: nothing this minute)
        return None
    peers = (data.get("Peer") or {}).values()
    return {"part": "tailscale", "total": sum(int(p.get("TxBytes") or 0) for p in peers)}


# cloudflared's own counts of what went through its tunnel (QUIC connections), by connection.
_TUNNEL_BYTES = ("quic_client_sent_bytes", "quic_client_receive_bytes")


def tunnel_bytes(metrics: str) -> int | None:
    """What has gone through cloudflared's tunnel both ways since it started, from its
    Prometheus metrics (None: it doesn't count them, as over HTTP/2)."""
    total = 0
    found = False
    for line in metrics.splitlines():
        name = line.split("{", 1)[0].split(" ", 1)[0]
        if name in _TUNNEL_BYTES:
            try:
                total += int(float(line.rsplit(" ", 1)[1]))
                found = True
            except ValueError:
                continue
    return total if found else None


async def _cloudflared() -> dict[str, Any] | None:
    """How many connections cloudflared's tunnel has (its /ready), and what has gone through
    it since it started (its /metrics), if it's there."""
    import httpx

    from humpback.config import get_settings

    url = get_settings().cloudflared_metrics_url.rstrip("/")
    if not url:
        return None
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            got = await http.get(f"{url}/ready")
            ready = int(got.json().get("readyConnections") or 0)
            try:
                metrics = await http.get(f"{url}/metrics")
                total = tunnel_bytes(metrics.text) if metrics.is_success else None
            except httpx.HTTPError:
                total = None
    except Exception:  # (not running: Cloudflare isn't in use, or not this way)
        return None
    return {"part": "cloudflared", "connections": ready, "total": total}


async def write(db: AsyncSession, now: dt.datetime | None = None) -> None:
    """Add what this process counted to the database, and forget what's past keeping."""
    from humpback.db.models import NowPlaying, ServerSample, StreamUse

    now = now or _now()
    minute = now.replace(second=0, microsecond=0)
    rows = _readings()
    if _part == "web":
        for outside in (await _tailscale(), await _cloudflared()):
            if outside is not None:
                rows.append(outside)
    for row in rows:
        stmt = insert(ServerSample).values(at=minute, **row)
        t = ServerSample
        x = stmt.excluded
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["at", "part"],
                set_={
                    "sent": t.sent + x.sent,
                    "requests": t.requests + x.requests,
                    "cpu": func.greatest(t.cpu, x.cpu),
                    "memory": func.greatest(t.memory, x.memory),
                    "memory_total": func.greatest(t.memory_total, x.memory_total),
                    "typical_ms": func.greatest(t.typical_ms, x.typical_ms),
                    "slow_ms": func.greatest(t.slow_ms, x.slow_ms),
                    "open": func.coalesce(t.open, 0) + func.coalesce(x.open, 0),
                    "connections": func.greatest(t.connections, x.connections),
                    "total": func.greatest(t.total, x.total),
                    "note": func.coalesce(x.note, t.note),
                },
            )
        )
    by_person = dict(_by_person)
    _by_person.clear()
    for (day, user_id), size in by_person.items():
        stmt = insert(StreamUse).values(day=day, user_id=user_id, bytes=size)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["day", "user_id"],
                set_={"bytes": StreamUse.bytes + stmt.excluded.bytes},
            )
        )
    await db.execute(delete(ServerSample).where(ServerSample.at < now - KEEP))
    await db.execute(delete(NowPlaying).where(NowPlaying.reported_at < now - NOW_PLAYING_KEEP))
    await db.commit()


async def _write_now() -> None:
    from humpback.db import get_sessionmaker

    try:
        async with get_sessionmaker()() as db:
            await write(db)
    except Exception:  # (counting never stops anything else)
        log.warning("Couldn't write the server stats", exc_info=True)


@contextlib.asynccontextmanager
async def counting(part: str) -> AsyncIterator[None]:
    """While a process runs (`part`: its container, "web" or "worker"): count, and write
    every minute and as it stops."""
    global _part, _machine_before, _own_before
    _part = part
    _machine_before = machine.cpu_times()
    own = machine.own_cpu_usec()
    _own_before = (own, time.monotonic()) if own is not None else None

    async def every_minute() -> None:
        while True:
            await asyncio.sleep(EVERY)
            await _write_now()

    task = asyncio.create_task(every_minute())
    measuring = asyncio.create_task(busy.measuring(), name="busy") if part == "web" else None
    try:
        yield
    finally:
        task.cancel()
        if measuring is not None:
            measuring.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await measuring
        await _write_now()
        _part = None
