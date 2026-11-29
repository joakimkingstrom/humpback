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
