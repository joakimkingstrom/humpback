"""Signing in with a Plex account has gone; connecting one to an account (for the import)
stays."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.fakes import CSRF, FakePlex, client_for

pytestmark = pytest.mark.db


async def test_no_signing_in_with_plex(app: FastAPI, plex: FakePlex) -> None:
    client = client_for(app)
    resp = await client.post("/api/auth/plex/pin", json={}, headers=CSRF)
    assert resp.status_code == 401
    assert (await client.post("/api/auth/plex/check", headers=CSRF)).json()["status"] != "ok"
    assert (await client.get("/api/auth/me")).status_code == 401
