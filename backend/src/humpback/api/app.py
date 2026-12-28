"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from humpback import __version__, origins, service_use, shared, tailscale, watchdog, work_pool
from humpback.api.deps import UserDep
from humpback.api.middleware import (
    BodyLimitMiddleware,
    CloudflareCounter,
    CSRFMiddleware,
    RateLimiter,
    SecurityHeadersMiddleware,
    SharedRateLimiter,
)
from humpback.api.routes import (
    about,
    achievements,
    admin,
    album_covers,
    api_tokens,
    app_passwords,
    artist_art,
    artwork,
    auth,
    backups,
    broadcasts,
    cast,
    discover,
    duplicates,
    export,
    federation,
    file_artwork,
    files,
    game,
    gigs,
    health,
    identify,
    identities,
    insights,
    libraries,
    library,
    library_stats,
    lidarr,
    listens,
    live,
    lyrics,
    merges,
    metadata,
    metrics,
    mixes,
    moar,
    music_requests,
    my_library,
    new_music,
    news,
    notifications,
    oidc,
    own_library,
    parties,
    passkeys,
    player,
    player_remote,
    playlist_art,
    playlists,
    plugins,
    previews,
    quiz,
    radio,
    ratings,
    releases,
    renames,
    rewind,
    saved_sessions,
    scrobblers,
    server_stats,
    shared_libraries,
    sharing,
    six_degrees,
    sonic,
    soniverse,
    stats,
    statuses,
    subsonic,
    sync,
    tag_editing,
    tag_editor,
    today,
    tracks,
)
from humpback.api.routes import jobs as job_stops
from humpback.api.routes import network as network_routes
from humpback.auth import setup
from humpback.config import Settings, get_settings
from humpback.db import get_engine, get_sessionmaker, limit_statements, share_pool
from humpback.db.instance import get_tailscale_url
from humpback.federation import open_network
from humpback.logs import setup_logging
from humpback.metrics import RequestMetrics
from humpback.player import commands as player_commands
from humpback.server_stats import busy
from humpback.server_stats.counting import counting
from humpback.worker import app as jobs

log = logging.getLogger(__name__)


async def _offer_setup_code(settings: Settings) -> None:
    """Nobody has signed in yet: make a setup code and write it to the log, for whoever
    claims the instance (see humpback.auth.setup)."""
    try:
        async with get_sessionmaker()() as db:
            if not await setup.is_claimed(db):
                await setup.issue(db, settings.app_url)
    except Exception:  # the database may not be up yet; sign-in makes a code then
        log.info("No setup code made at start-up (database not ready?)", exc_info=True)


async def _known_addresses() -> None:
    """The Tailscale address known from before is let through again."""
    try:
        async with get_sessionmaker()() as db:
            if url := await get_tailscale_url(db):
                origins.add(url)
    except Exception:  # the database may not be up yet: the settings page adds it again
        log.info("The Tailscale address wasn't read at start-up", exc_info=True)


async def _leads() -> bool:
    """Whether this is the web process that does the start-up chores (the only one, or the
    first of several to ask)."""
    try:
        return await shared.leading("web-start-up")
    except Exception:  # the database may not be up yet: it does them itself
        log.info("Couldn't ask who does the start-up chores", exc_info=True)
        return True


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # (Each web process is started on its own: it sets its logging up itself.)
    setup_logging(settings.log_level)
    limit_statements(settings.db_statement_timeout)
    share_pool(settings.web_workers)
    open_network.trial_pace(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        agent = {"User-Agent": f"Humpback/{__version__}"}
        async with (
            httpx.AsyncClient(
                headers=agent,
                limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
            ) as http,
            # Tracks being played: one connection each for as long as they play, so not
            # counted against the 50 above (see `StreamHttpDep`).
            httpx.AsyncClient(
                headers=agent,
                limits=httpx.Limits(max_connections=None, max_keepalive_connections=20),
            ) as stream_http,
            jobs.open_async(),
            service_use.counting(),
            counting("web"),
            watchdog.watching("web", settings.watchdog_seconds, threads=True),
        ):
            app.state.http = http
            app.state.stream_http = stream_http
            await _known_addresses()
            # What one web process does for all of them (with WEB_WORKERS there are several):
            # the setup code, Tailscale's serving, and watching that a disconnect stays.
            # And whether it needs another process (WEB_WORKERS), for the admins.
            watchers: list[asyncio.Task[None]] = []
            if await _leads():
                await _offer_setup_code(settings)
                await tailscale.ensure_serve(settings)
                watchers.append(asyncio.create_task(tailscale.watch_down(settings)))
                watchers.append(asyncio.create_task(busy.watch(settings.web_workers)))
            yield
            for watcher in watchers:
                watcher.cancel()
            await player_commands.hub.stop()
        await shared.stop_leading()
        await get_engine().dispose()
        work_pool.shutdown()

    app = FastAPI(
        title="Humpback",
        version=__version__,
        lifespan=lifespan,
        # Our own (below): FastAPI's loads Swagger UI from a CDN, which the CSP blocks.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,  # (our own, below: for people signed in only)
    )

    @app.exception_handler(work_pool.Unanswered)
    async def unanswered(_: Request, exc: work_pool.Unanswered) -> JSONResponse:
        # Heavy work that was stopped, as it took too long (humpback.work_pool): ask again.
        return JSONResponse(
            {"detail": "That took too long. Try again in a moment."},
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            headers={"Retry-After": "30"},
        )

    # With more than one web process, the limits are counted together (in a file every
    # process opens), so they mean the same however many there are.
    app.state.rate_limiter = (
        SharedRateLimiter(Path(tempfile.gettempdir()) / "humpback-rate-limits.sqlite")
        if settings.web_workers > 1
        else RateLimiter()
    )

    # The API's description, for people signed in only: it lists every route the server has.
    @app.get("/api/openapi.json", include_in_schema=False)
    async def openapi(_: UserDep) -> JSONResponse:
        return JSONResponse(app.openapi())

    # The API's interactive description: Swagger UI built into the frontend (api-docs.html),
    # so it loads from here. In development Vite serves that page itself. The page holds
    # nothing of the API: signed out, it says to sign in.
    @app.get("/api/docs", include_in_schema=False)
    async def api_docs() -> Response:
        page = settings.static_dir / "api-docs.html" if settings.static_dir else None
        if page is not None and page.is_file():
            return FileResponse(page)
        return RedirectResponse("/api-docs.html")

    app.add_middleware(CSRFMiddleware, settings=settings)
    # (Added after CSRF, so it runs first: a body too big is refused before anything else.)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.secure_cookies)
    app.add_middleware(CloudflareCounter)
    # Text answers (JSON above all) go compressed: a proxy such as Cloudflare does that at
    # its edge, but over Tailscale or the LAN nothing else does, and the big lists are
    # hundreds of kilobytes. Not audio, video, pictures or a part of a file (its defaults),
    # nor a file of unknown type.
    app.add_middleware(
        GZipMiddleware,
        minimum_size=1000,
        compresslevel=5,
        exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/octet-stream"),
    )
    # (Last, so it runs first: it counts every request, refused ones too.)
    app.add_middleware(RequestMetrics)

    for module in (
        health,
        about,
        auth,
        libraries,
        sync,
        library_stats,
        discover,
        library,
        tracks,
        listens,
        stats,
        insights,
        rewind,
        statuses,
        ratings,
        releases,
        playlists,
        playlist_art,
        player,
        player_remote,
        moar,
        saved_sessions,
        radio,
        previews,
        game,
        quiz,
        six_degrees,
        parties,
        gigs,
        files,
        file_artwork,
        identify,
        tag_editing,
        tag_editor,
        renames,
        lyrics,
        mixes,
        my_library,
        duplicates,
        scrobblers,
        album_covers,  # before artwork: /artwork/albums isn't an artist
        artist_art,
        artwork,
        export,
        live,
        news,
        own_library,
        app_passwords,
        api_tokens,
        subsonic,
        passkeys,
        identities,
        oidc,
        notifications,
        today,
        sonic,
        soniverse,
        job_stops,
        achievements,
        new_music,
        admin,
        server_stats,
        metrics,
    ):
        app.include_router(module.router)
    app.include_router(discover.art_router)
    app.include_router(sonic.analyser)
    app.include_router(duplicates.quality_router)
    app.include_router(music_requests.router)
    app.include_router(music_requests.admin_router)
    app.include_router(library.photos_router)
    app.include_router(artwork.fonts_router)
    app.include_router(game.stats_router)
    app.include_router(game.sample_router)
    app.include_router(quiz.games_router)
    app.include_router(six_degrees.games_router)
    app.include_router(releases.covers_router)
    app.include_router(lidarr.router)
    app.include_router(lidarr.admin_router)
    app.include_router(broadcasts.router)
    app.include_router(broadcasts.public_router)
    app.include_router(sharing.router)
    app.include_router(sharing.public_router)
    app.include_router(cast.router)
    app.include_router(cast.public_router)
    app.include_router(federation.router)
    app.include_router(federation.peers)
    app.include_router(network_routes.router)
    app.include_router(federation.well_known)
    app.include_router(shared_libraries.serve)
    app.include_router(shared_libraries.router)
    app.include_router(metadata.serve)
    app.include_router(metadata.router)
    app.include_router(merges.router)
    app.include_router(backups.router)
    app.include_router(plugins.router)
    app.include_router(plugins.in_use_router)

    if settings.static_dir:
        _mount_spa(app, settings.static_dir)
    return app


def _mount_spa(app: FastAPI, static_dir: Path) -> None:
    root = static_dir.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            # Vite puts content-hashed files under /assets; everything else may change.
            immutable = path.startswith("assets/")
            cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
