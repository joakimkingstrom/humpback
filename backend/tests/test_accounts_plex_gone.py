"""Signing in with a Plex account has gone; connecting one to an account (for the import)
stays."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from humpback.config import get_settings
from tests.fakes import CSRF, FakePlex, client_for

pytestmark = pytest.mark.db


async def test_no_signing_in_with_plex(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "plex_sign_in", False)
    client = client_for(app)
    resp = await client.post("/api/auth/plex/pin", json={}, headers=CSRF)
    assert resp.status_code == 410
    assert "name and password" in resp.json()["detail"]
