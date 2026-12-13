"""The network container (`humpback network`): everything for humpback.network leaves from
here, not from the web app or the worker, so that it's easy to see and pick out on the home
network (the container can have an address of its own there).

For now it keeps this server connected to an echo (humpback.federation.echo, `ECHO_URL`)
with the network key, and answers what comes through it:

- `/.well-known/humpback` is answered here, with the network key alone: never the server's
  name, address or own key, which would tie it to the server its paired servers know.
- Paths in `ROUTES` are handed to the app's own routes in this process, as a request from
  "echo", with cookies, sign-in and forwarding headers dropped, so nothing that came
  through an echo can pass for a person or for the home network. None yet: the app's routes
  still answer as the server its paired servers know, until humpback.network's are moved
  to the network key.
- Never music.
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal

import httpx
from fastapi import FastAPI

from humpback import __version__
from humpback.config import Settings
from humpback.federation import echo, signing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

WELL_KNOWN = "/.well-known/humpback"
ROUTES: tuple[str, ...] = ()  # the app's paths that answer as the network key (none yet)
CLIENT = ("echo", 0)  # what a request through an echo comes from, as the app sees it
JSON = {"content-type": "application/json"}
DROPPED = {"cookie", "authorization", "forwarded", "x-real-ip", "host", "content-length"}
NOTHING = b'{"detail":"Nothing here."}'


def itself(me: OurKey) -> bytes:
    """What this server says of itself through an echo (spec page 1, as the network key)."""
    return json.dumps(
        {
            "humpback": __version__,
            "key": signing.b64(me.public),
            "key_id": me.id,
            "supports": ["echo"],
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


async def run(settings: Settings) -> None:
    from humpback.api.app import create_app
    from humpback.db import get_engine, get_sessionmaker
    from humpback.federation import keys
    from humpback.security.crypto import token_cipher
    from humpback.worker import app as jobs

    if not settings.echo_url:
        log.warning("network: no ECHO_URL, so nothing to connect to")
        return
    async with get_sessionmaker()() as db:
        me = await keys.network(db, token_cipher(settings))
        await db.commit()
    app = create_app(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    agent = {"User-Agent": f"Humpback/{__version__}"}
    # What the routes need of the app's start-up, without the rest of it (which belongs to
    # the web app: Tailscale's serving, the setup code).
    async with (
        httpx.AsyncClient(headers=agent) as http,
        httpx.AsyncClient(headers=agent) as stream_http,
        jobs.open_async(),
        app_client(app) as inner,
    ):
        app.state.http = http
        app.state.stream_http = stream_http
        log.info("network: this server is %s on the network", me.id)
        await echo.Link(settings.echo_url, me, serving(inner, me)).run(stop)
    await get_engine().dispose()
