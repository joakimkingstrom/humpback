"""The network container (`humpback network`): everything for humpback.network leaves from
here, not from the web app or the worker, so that it's easy to see and pick out on the home
network (the container can have an address of its own there).

It runs humpback.network's jobs (the rounds: the worker's `network` queue, which the worker
itself leaves alone), and while this server takes part it keeps it connected to an echo
(humpback.federation.echo, `ECHO_URL`) with the network key, answering what comes through:

- `/.well-known/humpback` is answered here, with the network key alone: never the server's
  name, address or own key, which would tie it to the server its paired servers know.
- Paths in `ROUTES` are handed to the app's own routes in this process, as a request from
  "echo", with cookies, sign-in and forwarding headers dropped, so nothing that came
  through an echo can pass for a person or for the home network: humpback.network's own
  routes, which answer as the network key.
- Never music.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import signal
from collections.abc import Awaitable, Callable

import httpx
from fastapi import FastAPI

from humpback import __version__
from humpback.config import Settings
from humpback.federation import echo, signing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

WELL_KNOWN = "/.well-known/humpback"
ROUTES: tuple[str, ...] = ("/federation/open/",)  # the app's paths that answer as the network key
CLIENT = ("echo", 0)  # what a request through an echo comes from, as the app sees it
JSON = {"content-type": "application/json"}
DROPPED = {"cookie", "authorization", "forwarded", "x-real-ip", "host", "content-length"}
NOTHING = b'{"detail":"Nothing here."}'
LOOK_EVERY = 60  # seconds between looks at whether this server takes part


def itself(me: OurKey) -> bytes:
    """What this server says of itself through an echo (spec page 13): the network key, and
    that it takes part (it's connected only while it does)."""
    return json.dumps(
        {
            "humpback": __version__,
            "key": signing.b64(me.public),
            "key_id": me.id,
            "supports": ["echo", "open"],
        }
    ).encode()


def serving(http: httpx.AsyncClient, me: OurKey, routes: tuple[str, ...] = ROUTES) -> echo.Serve:
    """Answers a request that came through an echo (`http` is a client on the app's ASGI
    transport)."""

    async def serve(asked: echo.Asked) -> echo.Answer:
        if asked.path == WELL_KNOWN and asked.method == "GET":
            return echo.Answer(200, JSON, itself(me))
        if not routes or not asked.path.startswith(routes) or ".." in asked.path:
            return echo.Answer(404, JSON, NOTHING)
        if asked.path.startswith("/federation/play/"):  # music never goes through an echo
            return echo.Answer(404, JSON, NOTHING)
        headers = {
            name: value
            for name, value in asked.headers.items()
            if name not in DROPPED and not name.startswith("x-forwarded-")
        }
        got = await http.request(
            asked.method,
            asked.path,
            params=asked.query or None,
            headers=headers,
            content=asked.body or None,
        )
        kept = {
            name: value
            for name, value in got.headers.items()
            if name in ("content-type", "retry-after", "cache-control")
        }
        return echo.Answer(got.status_code, kept, got.content)

    return serve


def app_client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=CLIENT),
        base_url="http://network.invalid",
        timeout=echo.ASK_TIMEOUT,
    )


async def _wait(event: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(event.wait(), seconds)


async def while_on(
    stop: asyncio.Event,
    on: Callable[[], Awaitable[bool]],
    linked: Callable[[asyncio.Event], Awaitable[None]],
    every: float = LOOK_EVERY,
) -> None:
    """Connected (`linked`, until the event it's given is set) while this server takes part
    in humpback.network (`on`, looked at every so often), and only then; until `stop`."""
    while not stop.is_set():
        if not await on():
            await _wait(stop, every)
            continue
        off = asyncio.Event()

        async def watch(off: asyncio.Event = off) -> None:
            while not stop.is_set():
                await _wait(stop, every)
                if stop.is_set() or not await on():
                    break
            off.set()

        watcher = asyncio.create_task(watch())
        try:
            await linked(off)
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher


async def _taking_part() -> bool:
    """Whether this server takes part, said each time it's looked at (the container's
    heartbeat, for the admin's page: humpback.federation.open_network.container_seen)."""
    from humpback.db import get_sessionmaker
    from humpback.federation import open_network

    async with get_sessionmaker()() as db:
        await open_network.container_seen(db)
        on = await open_network.is_on(db)
        await db.commit()
    return on


async def _linked(settings: Settings, off: asyncio.Event) -> None:
    """Connected to the echo, answering what comes through it, until `off`."""
    from humpback.api.app import create_app
    from humpback.db import get_sessionmaker
    from humpback.federation import keys
    from humpback.security.crypto import token_cipher

    assert settings.echo_url
    async with get_sessionmaker()() as db:
        me = await keys.network(db, token_cipher(settings))
        await db.commit()
    app = create_app(settings)
    agent = {"User-Agent": f"Humpback/{__version__}"}
    # What the routes need of the app's start-up, without the rest of it (which belongs to
    # the web app: Tailscale's serving, the setup code).
    async with (
        httpx.AsyncClient(headers=agent) as http,
        httpx.AsyncClient(headers=agent) as stream_http,
        app_client(app) as inner,
    ):
        app.state.http = http
        app.state.stream_http = stream_http
        log.info("network: this server is %s on the network", me.id)
        link = echo.Link(settings.echo_url, me, serving(inner, me))
        echo.connected = link  # (the rounds ask servers at echo addresses through it)
        try:
            await link.run(off)
        finally:
            echo.connected = None


async def run(settings: Settings) -> None:
    from humpback.cli import SHUTDOWN_GRACE_SECONDS
    from humpback.db import get_engine
    from humpback.worker import app as jobs
    from humpback.worker import queues

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    if not settings.echo_url:
        log.warning("network: no ECHO_URL, so no echo is connected to")
    async with jobs.open_async():
        # humpback.network's jobs (the rounds): this container's alone.
        worker = asyncio.create_task(
            jobs.run_worker_async(
                queues=queues(network=True),
                concurrency=2,
                install_signal_handlers=False,
                shutdown_graceful_timeout=SHUTDOWN_GRACE_SECONDS,
            )
        )
        worker.add_done_callback(lambda _: stop.set())  # (it stopping stops the container)
        try:
            if settings.echo_url:
                await while_on(stop, _taking_part, lambda off: _linked(settings, off))
            else:
                while not stop.is_set():
                    await _taking_part()
                    await _wait(stop, LOOK_EVERY)
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
    await get_engine().dispose()
