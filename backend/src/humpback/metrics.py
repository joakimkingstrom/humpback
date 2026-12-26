"""/metrics: Humpback's numbers for Prometheus, in its text format. For admins: an API token that
can read the server's settings (humpback.api_tokens), or an admin's session.

- The web app's requests, counted as they're answered: by method, route and status, and how
  long each took to start answering. Also the audio sent, as it's sent. With more than one web
  process (WEB_WORKERS), each writes its counts to a folder `humpback web` makes for them
  (PROMETHEUS_MULTIPROC_DIR), and they're added together here.
- The server's parts, as Server stats has them (humpback.server_stats.overview): the machine,
  each container, the database, the media service, Cloudflare and Tailscale.
- What's happening now: streams playing, public links' listeners, jobs waiting, running and
  failed, and the analyser's tracks left.
- The libraries' size: tracks, albums, artists, files and length; people and scrobbles.

Nothing about one person.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Histogram,
    disable_created_metrics,
    generate_latest,
)
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, InfoMetricFamily
from prometheus_client.multiprocess import MultiProcessCollector
from prometheus_client.registry import Collector
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __commit__, __version__
from humpback.config import Settings

MULTIPROCESS_DIR = "PROMETHEUS_MULTIPROC_DIR"
LIBRARIES_EVERY = 600.0  # seconds: the libraries' size is counted again at most this often
JOB_STATES = ("todo", "doing", "failed")

# (Each series' start time: noise here.)
disable_created_metrics()  # type: ignore[no-untyped-call]
_registry = CollectorRegistry()
REQUESTS = Counter(
    "humpback_http_requests",
    "The web app's requests, as answered.",
    ["method", "route", "status"],
    registry=_registry,
)
STARTED = Histogram(
    "humpback_http_request_duration_seconds",
    "How long the web app took to start answering.",
    ["method", "route"],
    registry=_registry,
)
SENT = Counter(
    "humpback_audio_sent_bytes",
    "Audio sent: to people's players and public links' listeners.",
    registry=_registry,
)

_libraries: tuple[float, list[Any]] | None = None  # (when, the families)


def answered(scope: dict[str, Any], status: int, seconds: float) -> None:
    """A request answered: by its route as declared (`/api/libraries/{library_id}/…`), so
    each route is one series however many ids it's asked with."""
    route = getattr(scope.get("route"), "path", None) or "none"
    method = str(scope.get("method", ""))
    REQUESTS.labels(method, route, str(status)).inc()
    STARTED.labels(method, route).observe(seconds)


class RequestMetrics:
    """Counts the web app's requests for /metrics (pure ASGI middleware)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        counted = False

        async def sending(message: dict[str, Any]) -> None:
            nonlocal counted
            if message["type"] == "http.response.start" and not counted:
                counted = True
                answered(scope, int(message["status"]), time.perf_counter() - start)
            await send(message)

        try:
            await self.app(scope, receive, sending)
        finally:
            if not counted:  # (it failed before answering: the server answers 500)
                answered(scope, 500, time.perf_counter() - start)


class _Families:
    """Gauges and counters as they're read, by name: each made at its first value."""

    def __init__(self) -> None:
        self.made: dict[str, Any] = {}

    def _add(
        self, kind: type[Any], name: str, doc: str, value: float | None, labels: dict[str, str]
    ) -> None:
        if value is None:
            return
        family = self.made.get(name)
        if family is None:
            family = self.made[name] = kind(name, doc, labels=list(labels))
        family.add_metric(list(labels.values()), float(value))

    def gauge(self, name: str, doc: str, value: float | None, **labels: str) -> None:
        self._add(GaugeMetricFamily, name, doc, value, labels)

    def counter(self, name: str, doc: str, value: float | None, **labels: str) -> None:
        self._add(CounterMetricFamily, name, doc, value, labels)

    def __iter__(self) -> Iterator[Any]:
        return iter(self.made.values())


async def _server(db: AsyncSession, settings: Settings, out: _Families) -> None:
    from humpback.server_stats import overview

    s = await overview.stats(db, settings)
    out.gauge("humpback_machine_cores", "The machine's CPU cores.", s.cores)
    out.gauge("humpback_machine_cpu_percent", "The machine's CPU in use (the last minute).", s.cpu)
    out.gauge("humpback_machine_memory_bytes", "The machine's memory in use.", s.memory)
    out.gauge("humpback_machine_memory_total_bytes", "The machine's memory.", s.memory_total)
    out.gauge("humpback_streams", "Playing now: people's players and links' listeners.", s.streams)
    out.gauge("humpback_streams_kbps", "About what the streams playing now take.", s.kbps)
    out.gauge(
        "humpback_audio_sent_today_bytes", "Audio sent today (the server's time).", s.sent_today
    )
    states = {"playing": 0, "paused": 0, "buffering": 0}
    for p in s.playing:
        states[p.state] += 1
    for state, count in states.items():
        out.gauge(
            "humpback_players", "People's players, by what they're doing.", count, state=state
        )
    out.gauge("humpback_public_links_playing", "Public links being listened to.", len(s.links))
    out.gauge(
        "humpback_public_link_listeners",
        "Public links' listeners (a track started in the last 10 minutes).",
        sum(link.listening for link in s.links),
    )
    for part in s.parts:
        name = part.part
        if name in ("web", "worker", "analyser"):
            doc = "A container's CPU in use, percent of the whole machine."
            out.gauge("humpback_container_cpu_percent", doc, part.cpu, container=name)
            doc = "A container's memory in use."
            out.gauge("humpback_container_memory_bytes", doc, part.memory, container=name)
        if name == "analyser" and part.note is not None and part.note.isdigit():
            out.gauge(
                "humpback_analyser_tracks_left", "Tracks the analyser has left.", int(part.note)
            )
        if name in ("database", "media"):
            doc = "The database's answers, and the media service's first bytes (the last minute)."
            for quantile, ms in (("0.5", part.typical_ms), ("0.95", part.slow_ms)):
                if ms is not None:
                    out.gauge(
                        "humpback_response_seconds", doc, ms / 1000, part=name, quantile=quantile
                    )
        if name == "database":
            out.gauge("humpback_database_connections", "Connections in use.", part.connections)
            out.gauge(
                "humpback_database_connections_max", "Connections allowed.", part.connections_max
            )
        if name == "media":
            out.gauge("humpback_media_files_open", "Files being read now.", part.files_open)
        if name == "cloudflare":
            out.gauge(
                "humpback_cloudflare_requests_hour",
                "Requests through Cloudflare in the last hour.",
                part.requests,
            )
            if part.tunnel is not None:
                out.gauge(
                    "humpback_cloudflare_tunnel_up",
                    "cloudflared's tunnel is connected.",
                    part.tunnel,
                )
            out.gauge(
                "humpback_cloudflare_tunnel_connections",
                "cloudflared's tunnel connections.",
                part.connections,
            )
            out.gauge(
                "humpback_cloudflare_tunnel_today_bytes",
                "Bytes through cloudflared's tunnel since midnight, both ways.",
                part.through_today,
            )
    if (t := s.tailscale) is not None:
        out.gauge("humpback_tailscale_up", "Tailscale is running.", t.state == "Running")
        out.gauge("humpback_tailscale_devices", "The tailnet's other devices.", t.devices)
        out.gauge("humpback_tailscale_devices_online", "Of those, online now.", t.online)
        out.gauge("humpback_tailscale_funnel", "Funnel is on.", t.funnel)
        out.counter(
            "humpback_tailscale_sent_bytes",
            "Bytes sent to the tailnet's other devices since Tailscale started.",
            t.sent,
        )


async def _jobs(db: AsyncSession, out: _Families) -> None:
    rows = await db.execute(
        text(
            "SELECT queue_name, status::text, count(*) FROM procrastinate_jobs"
            " WHERE status::text = ANY(:states) GROUP BY 1, 2"
        ),
        {"states": list(JOB_STATES)},
    )
    found = {(queue, state): count for queue, state, count in rows}
    for queue in sorted({queue for queue, _ in found}):
        for state in JOB_STATES:
            out.gauge(
                "humpback_jobs",
                "Jobs by queue: waiting (todo), running (doing) and failed.",
                found.get((queue, state), 0),
                queue=queue,
                state=state,
            )


async def _library_sizes(db: AsyncSession) -> list[Any]:
    from humpback.db.models import Album, Artist, Library, Listen, MediaFile, Track, User

    out = _Families()
    names = {row.id: row.name for row in await db.execute(select(Library.id, Library.name))}
    counted = (
        ("humpback_library_tracks", "Tracks.", select(Track.library_id, func.count())),
        ("humpback_library_albums", "Albums.", select(Album.library_id, func.count())),
        ("humpback_library_artists", "Artists.", select(Artist.library_id, func.count())),
        ("humpback_library_files", "Music files.", select(MediaFile.library_id, func.count())),
        (
            "humpback_library_size_bytes",
            "Its music files' size.",
            select(MediaFile.library_id, func.coalesce(func.sum(MediaFile.size), 0)),
        ),
        (
            "humpback_library_duration_seconds",
            "Its tracks' length.",
            select(Track.library_id, func.coalesce(func.sum(Track.duration_ms), 0) / 1000.0),
        ),
    )
    for name, doc, query in counted:
        by_library = {row[0]: row[1] for row in await db.execute(query.group_by(text("1")))}
        for library_id, library in sorted(names.items()):
            value = by_library.get(library_id, 0)
            out.gauge(name, doc, value, library=library, library_id=str(library_id))
    out.gauge(
        "humpback_people",
        "People with an account.",
        await db.scalar(select(func.count()).select_from(User)),
    )
    out.gauge(
        "humpback_scrobbles",
        "Scrobbles, everyone's.",
        await db.scalar(select(func.count()).select_from(Listen)),
    )
    return list(out)


class _Snapshot(Collector):
    def __init__(self, families: list[Any]) -> None:
        self.families = families

    def collect(self) -> Iterator[Any]:
        return iter(self.families)


async def exposition(db: AsyncSession, settings: Settings) -> bytes:
    """Everything, in Prometheus's text format."""
    global _libraries
    out = _Families()
    build = InfoMetricFamily("humpback_build", "The version running.")
    build.add_metric([], {"version": __version__, "commit": __commit__ or ""})
    await _server(db, settings, out)
    await _jobs(db, out)
    if _libraries is None or time.monotonic() - _libraries[0] > LIBRARIES_EVERY:
        _libraries = (time.monotonic(), await _library_sizes(db))
    read = CollectorRegistry()
    read.register(_Snapshot([build, *out, *_libraries[1]]))
    counted = _registry
    if os.environ.get(MULTIPROCESS_DIR):
        counted = CollectorRegistry()
        MultiProcessCollector(counted)  # type: ignore[no-untyped-call]
    return generate_latest(counted) + generate_latest(read)
