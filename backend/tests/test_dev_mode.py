"""Dev mode (MODE=dev): settings still being tried out are shown (see private/dev-mode.md)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from humpback.config import get_settings
from tests.fakes import client_for
from tests.own import signed_in

pytestmark = pytest.mark.db


async def test_dev_mode_is_off_unless_the_server_is_started_in_it(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    anyone = client_for(app)
    assert (await anyone.get("/api/dev")).json() == {"dev": False}
    monkeypatch.setattr(get_settings(), "mode", "dev")
    assert (await anyone.get("/api/dev")).json() == {"dev": True}
    monkeypatch.setattr(get_settings(), "mode", "production")
    assert (await anyone.get("/api/dev")).json() == {"dev": False}
    # (Not in the API's description, so not in the published reference either.)
    schema = (await (await signed_in(app)).get("/api/openapi.json")).json()
    assert "/api/dev" not in schema["paths"]
