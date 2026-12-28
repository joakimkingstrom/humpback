"""HSTS over https, the most a request may send, and claiming a new instance with the setup
code from the log."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request
from starlette.responses import HTMLResponse, PlainTextResponse
from starlette.types import Receive, Scope, Send

from humpback.api.middleware import BodyLimitMiddleware, SecurityHeadersMiddleware
from humpback.auth import setup
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, SETUP_CODE, client_for
from tests.own import signed_in

ACCOUNT = {"username": "owner", "password": "correct horse battery"}


async def _ok(scope: Scope, receive: Receive, send: Send) -> None:
    await PlainTextResponse("ok")(scope, receive, send)


@pytest.mark.parametrize(("hsts", "expected"), [(True, "max-age=31536000"), (False, None)])
async def test_hsts_only_over_https(hsts: bool, expected: str | None) -> None:
    app = SecurityHeadersMiddleware(_ok, hsts=hsts)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        resp = await c.get("/")
    assert resp.headers.get("strict-transport-security") == expected
    assert resp.headers["x-frame-options"] == "DENY"


async def test_only_the_mini_window_can_be_in_a_frame_and_only_in_the_apps_own() -> None:
    app = SecurityHeadersMiddleware(HTMLResponse("<p>ok</p>"), hsts=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        mini, page = await c.get("/mini?with=abc"), await c.get("/library")
    assert mini.headers["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in mini.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def _limited() -> httpx.AsyncClient:
    """An app that reads JSON and a stream, allowed 100 bytes under /small/ and 1,000 else."""
    inner = FastAPI()

    @inner.post("/small/json")
    async def json_body(body: dict[str, str]) -> dict[str, int]:
        return {"keys": len(body)}

    @inner.post("/stream")
    async def streamed(request: Request) -> dict[str, int]:
        return {"bytes": sum([len(chunk) async for chunk in request.stream()])}

    app = BodyLimitMiddleware(inner, limits=(("/small/", 100), ("", 1000)))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_a_body_too_big_for_its_path_is_refused() -> None:
    async with _limited() as c:
        assert (await c.post("/small/json", json={"a": "b"})).status_code == 200
        too_big = await c.post("/small/json", json={"a": "b" * 200})
        assert too_big.status_code == 413
        assert (await c.post("/stream", content=b"x" * 900)).json() == {"bytes": 900}
        assert (await c.post("/stream", content=b"x" * 1001)).status_code == 413


async def test_a_body_without_its_length_is_stopped_once_too_much_has_come() -> None:
    async def chunks(n: int):  # type: ignore[no-untyped-def]
        for _ in range(n):
            yield b"x" * 100

    async with _limited() as c:
        assert (await c.post("/stream", content=chunks(10))).json() == {"bytes": 1000}
        assert (await c.post("/stream", content=chunks(11))).status_code == 413
        assert (await c.post("/small/json", content=chunks(2))).status_code == 413


@pytest.mark.db
async def test_claiming_needs_the_setup_code_from_the_log(
    clean_db: None, caplog: pytest.LogCaptureFixture
) -> None:
    """Whoever makes the first account becomes the admin, so they need the code only the log
    shows."""
    from humpback.api.app import create_app

    application: FastAPI = create_app(get_settings())
    with caplog.at_level(logging.WARNING, logger="humpback.auth.setup"):
        async with application.router.lifespan_context(application):
            logged = "\n".join(r.getMessage() for r in caplog.records)
            assert SETUP_CODE in logged and "hasn't been set up yet" in logged
            client = client_for(application)
            assert (await client.get("/api/auth/setup")).json() == {"claimed": False}

            # The wrong one: no account.
            refused = await client.post(
                "/api/auth/setup/account",
                json=ACCOUNT | {"setup_code": "WRNG-CODE-0000"},
                headers=CSRF,
            )
            assert refused.status_code == 403
            assert "setup code" in refused.json()["detail"]

            # Right (spacing and case don't matter): the admin's account.
            made = await client.post(
                "/api/auth/setup/account",
                json=ACCOUNT | {"setup_code": " test code 2468 "},
                headers=CSRF,
            )
            assert made.status_code == 200, made.text
            assert made.json()["is_admin"] is True
            assert (await client.get("/api/auth/setup")).json() == {"claimed": True}
            async with get_sessionmaker()() as db:
                assert await setup.current_hash(db) is None  # done with


@pytest.mark.db
async def test_a_new_setup_code_replaces_the_old_one(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restart before anyone has an account makes a new code; the old one stops working."""
    from humpback.api.app import create_app

    application: FastAPI = create_app(get_settings())
    async with application.router.lifespan_context(application):
        client = client_for(application)
        monkeypatch.setattr(setup, "new_code", lambda: "NEWC-ODE0-1357")
        async with get_sessionmaker()() as db:
            await setup.issue(db, "http://testserver")  # as a restart would
        old = await client.post(
            "/api/auth/setup/account", json=ACCOUNT | {"setup_code": SETUP_CODE}, headers=CSRF
        )
        assert old.status_code == 403 and "setup code" in old.json()["detail"]
        assert (await client.get("/api/auth/setup")).json() == {"claimed": False}
        new = await client.post(
            "/api/auth/setup/account", json=ACCOUNT | {"setup_code": "NEWC-ODE0-1357"}, headers=CSRF
        )
        assert new.status_code == 200, new.text


@pytest.mark.db
async def test_a_code_is_made_if_start_up_couldnt(clean_db: None, app: FastAPI) -> None:
    """No code yet (the database wasn't ready at start-up): the first try makes and logs one."""
    async with get_sessionmaker()() as db:
        await setup.clear(db)
        await db.commit()
    client = client_for(app)
    first = await client.post(
        "/api/auth/setup/account", json=ACCOUNT | {"setup_code": "x"}, headers=CSRF
    )
    assert first.status_code == 409 and "written to the web app's log" in first.json()["detail"]
    again = await client.post(
        "/api/auth/setup/account", json=ACCOUNT | {"setup_code": SETUP_CODE}, headers=CSRF
    )
    assert again.status_code == 200


@pytest.mark.parametrize("built", [True, False])
async def test_the_api_docs_load_from_the_app(built: bool, tmp_path: Path) -> None:
    """FastAPI's own docs page loads Swagger UI from a CDN, which the CSP blocks (a blank page):
    ours is the frontend's api-docs.html; in development, Vite's copy."""
    from humpback.api.app import create_app

    (tmp_path / "index.html").write_text("<p>app</p>")
    if built:
        page = '<script type="module" src="/assets/apiDocs.js"></script>'
        (tmp_path / "api-docs.html").write_text(page)
    app = create_app(get_settings().model_copy(update={"static_dir": tmp_path}))
    async with client_for(app) as client:
        resp = await client.get("/api/docs")
    if built:
        assert resp.status_code == 200
        assert "apiDocs.js" in resp.text
        assert "script-src 'self'" in resp.headers["content-security-policy"]
    else:
        assert resp.status_code == 307
        assert resp.headers["location"] == "/api-docs.html"


@pytest.mark.db
async def test_the_api_description_is_for_people_signed_in(app: FastAPI) -> None:
    """It lists every route the server has: nobody signed out reads it."""
    assert (await client_for(app).get("/api/openapi.json")).status_code == 401
    owner = await signed_in(app)
    schema = await owner.get("/api/openapi.json")
    assert schema.status_code == 200 and schema.json()["info"]["title"] == "Humpback"
