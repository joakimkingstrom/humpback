"""CSRF protection, and a clear message when APP_URL's http/https doesn't match the page's."""

from __future__ import annotations

import logging

import httpx
import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from plekstender import origins
from plekstender.api.middleware import CSRFMiddleware
from plekstender.config import Settings


def settings(app_url: str, extra: str = "") -> Settings:
    return Settings(app_url=app_url, app_secret_key="k" * 40, extra_origins=extra)  # type: ignore[call-arg]


def client(app_url: str, extra: str = "") -> httpx.AsyncClient:
    async def ok(request: object) -> JSONResponse:
        return JSONResponse({"ok": True})

    app = Starlette(routes=[Route("/api/thing", ok, methods=["POST"])])
    wrapped = CSRFMiddleware(app, settings=settings(app_url, extra))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=wrapped), base_url="http://test")


async def test_requests_from_the_app_itself_only() -> None:
    async with client("https://plekstender.example") as http:
        same = {"X-Plekstender": "1", "Origin": "https://plekstender.example"}
        assert (await http.post("/api/thing", headers=same)).status_code == 200
        assert (await http.post("/api/thing")).json() == {"detail": "Missing CSRF header"}
        other = {"X-Plekstender": "1", "Origin": "https://evil.example"}
        resp = await http.post("/api/thing", headers=other)
        assert resp.status_code == 403
        assert resp.json() == {"detail": "Cross-origin request blocked"}


async def test_app_url_with_the_wrong_scheme_says_how_to_fix_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Behind a proxy that serves https, with APP_URL=http://...: sign-in was refused with a
    bare 403. Now the page and the log say what to change (the log only once)."""
    page = "https://plekstender-staging.example"
    async with client("http://plekstender-staging.example") as http:
        with caplog.at_level(logging.WARNING, logger="plekstender.api.middleware"):
            for _ in range(2):
                resp = await http.post("/api/thing", headers={"X-Plekstender": "1", "Origin": page})
                assert resp.status_code == 403
    assert resp.json()["detail"] == (
        "Plekstender's APP_URL starts with http://, but this page is at "
        f"{page}. Set APP_URL to {page} and restart."
    )
    [warning] = caplog.records
    assert "APP_URL is http://plekstender-staging.example" in warning.getMessage()


async def test_other_addresses_plekstender_is_opened_at() -> None:
    """EXTRA_ORIGINS, and the Tailscale address once it's known, are let through too."""
    origins.forget()
    tailnet = "https://plekstender.example.ts.net"
    async with client(
        "http://192.168.1.10:8080", extra="https://music.example.org/, nonsense"
    ) as http:
        for page in ("http://192.168.1.10:8080", "https://music.example.org"):
            resp = await http.post("/api/thing", headers={"X-Plekstender": "1", "Origin": page})
            assert resp.status_code == 200, page
        blocked = await http.post("/api/thing", headers={"X-Plekstender": "1", "Origin": tailnet})
        assert blocked.status_code == 403
        origins.add(tailnet + "/")
        allowed = await http.post("/api/thing", headers={"X-Plekstender": "1", "Origin": tailnet})
        assert allowed.status_code == 200
    origins.forget()


def test_sign_in_comes_back_to_the_address_in_use() -> None:
    from starlette.requests import Request

    origins.forget()
    conf = settings("http://192.168.1.10:8080", extra="https://music.example.org")

    def request(headers: dict[str, str]) -> Request:
        raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        return Request(
            {
                "type": "http",
                "headers": raw,
                "scheme": "http",
                "server": ("frontend", 8080),
                "path": "/",
                "root_path": "",
            }
        )

    assert (
        origins.base_url(request({"Origin": "https://music.example.org"}), conf)
        == "https://music.example.org"
    )
    assert (
        origins.base_url(request({"Referer": "https://music.example.org/settings"}), conf)
        == "https://music.example.org"
    )
    # Anywhere else: APP_URL.
    assert (
        origins.base_url(request({"Origin": "https://evil.example"}), conf)
        == "http://192.168.1.10:8080"
    )
    assert origins.base_url(request({}), conf) == "http://192.168.1.10:8080"
