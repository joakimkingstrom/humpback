"""The echo's web app: humpback.network's routes alone (humpback.api.routes.network), for
what comes through the buoy. Nothing else of the server's app is in it, so the echo needs
none of what the rest of the app does (pictures, music files, the web app's own pages)."""

from __future__ import annotations

from fastapi import FastAPI

from humpback.api.routes import network
from humpback.config import Settings
from humpback.db import limit_statements
from humpback.federation import open_network


def create(settings: Settings) -> FastAPI:
    """The app the buoy's requests are handed to (humpback.echo.app_client). Its `http` and
    `stream_http` are set by whoever runs it (humpback.echo._linked)."""
    limit_statements(settings.db_statement_timeout)
    open_network.trial_pace(settings)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(network.router)
    return app
