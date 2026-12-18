"""Where you're signed in: every session of the account, by device, and signing one out."""

from __future__ import annotations

import secrets

import httpx
import pytest
from fastapi import FastAPI

from humpback.auth.app_sign_in import challenge_for
from humpback.auth.sessions import device_name
from tests.fakes import CSRF, client_for
from tests.own import signed_in

URL = "/api/auth/sessions"
IPHONE = "Humpback/1 CFNetwork/3826 Darwin/26.2.0 HumpbackiPhone/0.1"


async def a_phone(app: FastAPI, browser: httpx.AsyncClient) -> httpx.AsyncClient:
    """The iPhone app, signed in as the browser's person the way it will be: the browser says
    yes, and the app swaps the code and its secret for a session."""
    secret = secrets.token_urlsafe(48)
    code = (
        await browser.post(
            "/api/auth/app-sign-in", json={"challenge": challenge_for(secret)}, headers=CSRF
        )
    ).json()["code"]
    phone = client_for(app)
    phone.headers["user-agent"] = IPHONE
    redeemed = await phone.post(
        "/api/auth/app-sign-in/redeem", json={"code": code, "secret": secret}, headers=CSRF
    )
    assert redeemed.status_code == 200, redeemed.text
    return phone


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        (IPHONE, "The iPhone app"),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"
            " humpback-desktop/0.2.0 Chrome/140.0 Electron/38.1 Safari/537.36"
            " HumpbackDesktop/0.2.0",
            "The desktop app on Mac",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X) AppleWebKit/605.1.15"
            " (KHTML, like Gecko) Version/26.2 Mobile/15E148 Safari/604.1",
            "Safari on iPhone",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:146.0) Gecko/20100101 Firefox/146.0",
            "Firefox on Windows",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
            " Chrome/143.0 Safari/537.36 Edg/143.0",
            "Edge on Windows",
        ),
        (
            "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko)"
            " Chrome/143.0 Mobile Safari/537.36",
            "Chrome on Android",
        ),
        ("curl/8.12.1", "Unknown device"),
        (None, "Unknown device"),
    ],
)
def test_a_device_is_named_from_its_user_agent(agent: str | None, name: str) -> None:
    assert device_name(agent) == name


async def test_the_list_shows_this_browser_first_and_the_phone(app: FastAPI) -> None:
    browser = await signed_in(app)
    await a_phone(app, browser)
    listed = await browser.get(URL)
    assert listed.status_code == 200, listed.text
    sessions = listed.json()
    assert [s["current"] for s in sessions] == [True, False]
    assert sessions[1]["device"] == "The iPhone app"
    assert all(len(s["key"]) == 16 for s in sessions)


async def test_the_browser_signs_the_phone_out(app: FastAPI) -> None:
    browser = await signed_in(app)
    phone = await a_phone(app, browser)
    assert (await phone.get("/api/auth/me")).status_code == 200
    key = next(s["key"] for s in (await browser.get(URL)).json() if not s["current"])
    gone = await browser.delete(f"{URL}/{key}", headers=CSRF)
    assert gone.status_code == 204, gone.text
    assert (await phone.get("/api/auth/me")).status_code == 401
    assert [s["current"] for s in (await browser.get(URL)).json()] == [True]


async def test_the_session_in_use_signs_out_from_the_menu(app: FastAPI) -> None:
    browser = await signed_in(app)
    here = (await browser.get(URL)).json()[0]["key"]
    refused = await browser.delete(f"{URL}/{here}", headers=CSRF)
    assert refused.status_code == 409
    assert (await browser.get("/api/auth/me")).status_code == 200


async def test_nobody_signs_out_someone_else(app: FastAPI) -> None:
    owner = await signed_in(app)
    friend = await signed_in(app, "friend", admin=owner)
    theirs = (await friend.get(URL)).json()[0]["key"]
    assert (await owner.delete(f"{URL}/{theirs}", headers=CSRF)).status_code == 404
    assert (await owner.delete(f"{URL}/not-a-key", headers=CSRF)).status_code == 404
    assert (await friend.get("/api/auth/me")).status_code == 200
