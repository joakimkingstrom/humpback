"""Tailscale in its own container: its status (read through its socket), the serve config the
web app writes for it (Serve and Funnel), and its address let through."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from plekstender import origins, tailscale
from plekstender.config import get_settings
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

RUNNING: dict[str, Any] = {
    "BackendState": "Running",
    "AuthURL": "",
    "CertDomains": ["plekstender.example.ts.net"],
    "Self": {
        "DNSName": "plekstender.example.ts.net.",
        "CapMap": {
            "https://tailscale.com/cap/funnel": None,
            "https://tailscale.com/cap/https": None,
        },
    },
}


def test_status_is_read_from_tailscales_answer() -> None:
    found = tailscale.parse_status(RUNNING)
    assert (found.state, found.url, found.https, found.funnel_allowed) == (
        "Running",
        "https://plekstender.example.ts.net",
        True,
        True,
    )
    login = tailscale.parse_status(
        {"BackendState": "NeedsLogin", "AuthURL": "https://login.tailscale.com/a/x", "Self": {}}
    )
    assert (login.state, login.url, login.login_url, login.funnel_allowed) == (
        "NeedsLogin",
        None,
        "https://login.tailscale.com/a/x",
        False,
    )


def test_https_needs_certificate_domains() -> None:
    """The "https" capability alone isn't enough: without certificate domains (MagicDNS and
    HTTPS certificates both on), Tailscale can't get a certificate, and Serve can't work."""
    no_certs = {**RUNNING, "CertDomains": None}
    found = tailscale.parse_status(no_certs)
    assert found.https is False
    state, detail = tailscale.health(found, serve=True, funnel=False)
    assert state == "error" and "MagicDNS and HTTPS certificates" in detail
    # Not serving: nothing wrong yet.
    assert tailscale.health(found, serve=False, funnel=False)[0] == "ok"


def test_health() -> None:
    running = tailscale.parse_status(RUNNING)
    assert tailscale.health(running, serve=True, funnel=True) == (
        "ok",
        "https://plekstender.example.ts.net",
    )
    login = tailscale.parse_status({"BackendState": "NeedsLogin", "Self": {}})
    assert tailscale.health(login, serve=True, funnel=False)[0] == "warning"
    no_funnel = tailscale.Status("Running", "plekstender.example.ts.net", None, True, False)
    assert tailscale.health(no_funnel, serve=True, funnel=True)[0] == "warning"


async def test_status_through_the_socket() -> None:
    asked: list[str] = []

    def localapi(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json=RUNNING)

    found = await tailscale.status(get_settings(), httpx.MockTransport(localapi))
    assert asked == ["/localapi/v0/status"] and found.name == "plekstender.example.ts.net"

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no socket")

    with pytest.raises(tailscale.TailscaleError, match="doesn't answer"):
        await tailscale.status(get_settings(), httpx.MockTransport(down))


async def test_the_serve_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "tailscale_config_dir", tmp_path)
    assert tailscale.read_serve(settings) == (True, False)  # on until changed
    await tailscale.write_serve(settings, serve=True, funnel=True)
    written = json.loads((tmp_path / "serve.json").read_text())
    assert written == {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {"${TS_CERT_DOMAIN}:443": {"Handlers": {"/": {"Proxy": "http://frontend:8080"}}}},
        "AllowFunnel": {"${TS_CERT_DOMAIN}:443": True},
    }
    assert tailscale.read_serve(settings) == (True, True)
    await tailscale.write_serve(settings, serve=False, funnel=True)  # no Funnel without Serve
    assert json.loads((tmp_path / "serve.json").read_text()) == {}
    assert tailscale.read_serve(settings) == (False, False)


async def test_the_settings_page(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    owner, _ = await owner_with_library(app, plex)
    origins.forget()

    # Without the container: how to add it.
    monkeypatch.setattr(tailscale, "available", lambda _s: False)
    off = (await owner.get("/api/admin/tailscale")).json()
    assert (off["available"], off["state"]) == (False, None)
    assert (
        await owner.put("/api/admin/tailscale", json={"serve": True}, headers=CSRF)
    ).status_code == 409

    # With it: its state and address, which is let through from now on.
    allowed = {"funnel": False}

    async def status(_settings: Any, _transport: Any = None) -> tailscale.Status:
        found = tailscale.parse_status(RUNNING)
        return tailscale.Status(found.state, found.name, None, True, allowed["funnel"])

    monkeypatch.setattr(tailscale, "available", lambda _s: True)
    monkeypatch.setattr(tailscale, "status", status)
    monkeypatch.setattr(settings, "tailscale_config_dir", tmp_path)
    on = (await owner.get("/api/admin/tailscale")).json()
    assert (on["state"], on["url"], on["serve"], on["funnel"]) == (
        "Running",
        "https://plekstender.example.ts.net",
        True,
        False,
    )
    assert origins.allowed(settings) >= {"https://plekstender.example.ts.net"}

    # Funnel only once the tailnet allows it.
    refused = await owner.put(
        "/api/admin/tailscale", json={"serve": True, "funnel": True}, headers=CSRF
    )
    assert refused.status_code == 409 and "funnel attribute" in refused.json()["detail"]
    allowed["funnel"] = True
    funnel = (
        await owner.put("/api/admin/tailscale", json={"serve": True, "funnel": True}, headers=CSRF)
    ).json()
    assert (funnel["serve"], funnel["funnel"]) == (True, True)
    # Home → Status (and admins' notifications): Tailscale, and how it's doing.
    statuses = (await owner.get("/api/status/connections")).json()
    [line] = [c for c in statuses if c["name"] == "Tailscale"]
    assert (line["state"], line["detail"]) == ("ok", "https://plekstender.example.ts.net")
    origins.forget()


async def test_disconnect_connect_and_sign_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Disconnect: off the tailnet, still signed in, and kept so (a file); connect: back on;
    sign out: off for good. Through the LocalAPI, as tailscaled's own user."""
    settings = get_settings()
    monkeypatch.setattr(settings, "tailscale_config_dir", tmp_path)
    asked: list[tuple[str, str, Any]] = []

    def localapi(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        asked.append((request.method, request.url.path, body))
        return httpx.Response(200, json={})

    mock = httpx.MockTransport(localapi)
    await tailscale.disconnect(settings, mock)
    assert asked[-1] == (
        "PATCH",
        "/localapi/v0/prefs",
        {"WantRunningSet": True, "WantRunning": False},
    )
    assert tailscale.disconnected(settings)

    # Its container came back up connected (a restart): off again.
    running = tailscale.parse_status(RUNNING)
    kept = await tailscale.keep_down(settings, running, mock)
    assert kept.state == "Stopped" and asked[-1][2] == {
        "WantRunningSet": True,
        "WantRunning": False,
    }
    assert tailscale.health(kept, serve=True, funnel=False)[0] == "off"

    await tailscale.connect(settings, mock)
    assert asked[-1] == (
        "PATCH",
        "/localapi/v0/prefs",
        {"WantRunningSet": True, "WantRunning": True},
    )
    assert not tailscale.disconnected(settings)
    calls = len(asked)
    assert await tailscale.keep_down(settings, running, mock) == running  # connected: left so
    assert len(asked) == calls

    await tailscale.disconnect(settings, mock)
    await tailscale.sign_out(settings, mock)
    assert asked[-1][:2] == ("POST", "/localapi/v0/logout")
    assert not tailscale.disconnected(settings)

    # Its container running as another user: it says what to change.
    refused = httpx.MockTransport(lambda _r: httpx.Response(403, text="access denied"))
    with pytest.raises(tailscale.TailscaleError, match='user: "1000:1000"'):
        await tailscale.disconnect(settings, refused)


async def test_the_settings_page_disconnects_and_connects(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    owner, _ = await owner_with_library(app, plex)
    origins.forget()
    state = {"running": True}

    async def status(_settings: Any, _transport: Any = None) -> tailscale.Status:
        found = tailscale.parse_status(RUNNING)
        return tailscale.Status(
            "Running" if state["running"] else "Stopped", found.name, None, True, True
        )

    async def running(_settings: Any, on: bool, _transport: Any = None) -> None:
        state["running"] = on

    monkeypatch.setattr(tailscale, "available", lambda _s: True)
    monkeypatch.setattr(tailscale, "status", status)
    monkeypatch.setattr(tailscale, "_running", running)
    monkeypatch.setattr(settings, "tailscale_config_dir", tmp_path)
    off = (await owner.post("/api/admin/tailscale/disconnect", headers=CSRF)).json()
    assert (off["state"], off["disconnected"]) == ("Stopped", True)
    # Home → Status: not a problem, just off.
    [line] = [
        c for c in (await owner.get("/api/status/connections")).json() if c["name"] == "Tailscale"
    ]
    assert line["state"] == "off"
    # Something turned it on again behind Plekstender's back: off again when it's next looked at.
    state["running"] = True
    assert (await owner.get("/api/admin/tailscale")).json()["state"] == "Stopped"
    on = (await owner.post("/api/admin/tailscale/connect", headers=CSRF)).json()
    assert (on["state"], on["disconnected"]) == ("Running", False)
    assert (await owner.post("/api/admin/tailscale/reboot", headers=CSRF)).status_code == 422
    origins.forget()


async def test_waits_for_its_container_to_come_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """A disconnect restarts Tailscale's container (it exits on leaving the running state):
    the answer waits for it, so the page doesn't say it isn't running."""
    settings = get_settings()
    looks = {"n": 0}

    def available(_s: Any) -> bool:
        looks["n"] += 1
        return looks["n"] > 3  # gone for a few looks, then back

    async def status(_s: Any, _t: Any = None) -> tailscale.Status:
        return tailscale.parse_status(RUNNING)

    monkeypatch.setattr(tailscale, "available", available)
    monkeypatch.setattr(tailscale, "status", status)
    await tailscale.back_up(settings, wait=5, every=0.01)
    assert looks["n"] == 4
    # Not back at all: it gives up after a while (the page then asks again by itself).
    monkeypatch.setattr(tailscale, "available", lambda _s: False)
    await tailscale.back_up(settings, wait=0.05, every=0.01)
