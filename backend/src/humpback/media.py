"""The media service (`humpback media`): the music folder's files, handed to the web app.

The web app never opens a music file: its container doesn't have the music folder. To play a
track of a library of Humpback's own, it asks this service for the file, and passes it on
(as it is, or through ffmpeg). The service is small on purpose, so its container can be shut
in: the music folder read-only, no database, and a network of its own with the web app as its
only neighbour, without a way out to the internet.

It hands over a file only for an address the web app signed (with a key from APP_SECRET_KEY,
which both have), good for a short while: who may hear what is the web app's to decide, and
nothing else that finds its way onto that network can ask for files. A file is given in byte
ranges, as a player's seeking asks for them.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, Response
from starlette.routing import Route

from humpback import watchdog
from humpback.config import Settings, get_settings

# How long a signed address is good for: asked at once, so only the clocks' difference and a
# slow start count (a file being sent is past the check).
VALID_SECONDS = 120


def _signature(settings: Settings, path: str, expires: int) -> str:
    key = settings.derive_key("media-files")
    return hmac.new(key, f"{expires}\n{path}".encode(), hashlib.sha256).hexdigest()


def signed_url(settings: Settings, path: str) -> str:
    """Where the web app asks for the file at `path` (as the service sees it: under /music)."""
    expires = int(time.time()) + VALID_SECONDS
    query = urlencode(
        {"path": path, "expires": expires, "sig": _signature(settings, path, expires)}
    )
    return f"{settings.media_url.rstrip('/')}/file?{query}"


def _inside(path: str, root: Path) -> Path | None:
    """The file at `path`, when that's a plain path to something inside the music folder."""
    if not path.startswith("/") or "\x00" in path or os.path.normpath(path) != path:
        return None
    file = Path(path)
    return file if file.is_relative_to(root) and file != root else None


async def _file(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    path = request.query_params.get("path", "")
    try:
        expires = int(request.query_params.get("expires", ""))
    except ValueError:
        return PlainTextResponse("Not signed", status_code=403)
    signature = request.query_params.get("sig", "")
    if not hmac.compare_digest(signature, _signature(settings, path, expires)):
        return PlainTextResponse("Not signed", status_code=403)
    if expires < time.time():
        return PlainTextResponse("Too late", status_code=403)
    roots = [settings.media_root, *(Path(r) for r in settings.media_roots.split(":") if r)]
    file = next((found for root in roots if (found := _inside(path, root)) is not None), None)
    if file is None or not file.is_file():
        return PlainTextResponse("No such file", status_code=404)
    # (Starlette's own: one byte range, or the whole file.)
    return FileResponse(file, media_type="application/octet-stream")


async def _health(_: Request) -> Response:
    # Files are read in threads: none free means every file hangs.
    if watchdog.threads_late():
        return PlainTextResponse("no free thread", status_code=503)
    return PlainTextResponse("ok")


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with watchdog.watching("media", settings.watchdog_seconds, threads=True):
            yield

    app = Starlette(routes=[Route("/file", _file), Route("/health", _health)], lifespan=lifespan)
    app.state.settings = settings
    return app
