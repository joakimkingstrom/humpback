"""Where this server is, for plays on the home network: looked up, or set by an admin."""

from __future__ import annotations

import httpx
from fastapi import FastAPI
from sqlalchemy import select

from humpback.db import get_sessionmaker
from humpback.db.models import Library
from humpback.history import home_address
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library

URL = "/api/own-library/home-address"


async def _used() -> str | None:
    async with get_sessionmaker()() as db:
        return await db.scalar(select(Library.public_address).where(Library.kind == "own"))


async def test_looked_up_once_a_day_unless_set_by_hand(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_own_library(app)
    asked = plex.router.get(url__startswith="https://api.ipify.org").mock(
        return_value=httpx.Response(200, json={"ip": "81.2.69.160"})
    )
    assert (await owner.get(URL)).json()["address"] is None

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await home_address.refresh(db, http)
        await home_address.refresh(db, http)  # (a day old at most: not again)
    assert asked.call_count == 1 and await _used() == "81.2.69.160"
    now = (await owner.get(URL)).json()
    assert now["address"] == "81.2.69.160" and now["manual"] is False and now["looked_up_at"]

    # Set by hand: used, and not looked up.
    for wrong in ("not an address", "192.168.1.10"):
        bad = await owner.put(URL, json={"address": wrong}, headers=CSRF)
        assert bad.status_code == 422
    put = await owner.put(URL, json={"address": " 2.125.160.216 "}, headers=CSRF)
    assert put.status_code == 200, put.text
    assert put.json()["address"] == "2.125.160.216" and put.json()["manual"] is True
    assert await _used() == "2.125.160.216"
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await home_address.refresh(db, http, now=True)
    assert asked.call_count == 1 and await _used() == "2.125.160.216"

    # Back to looking it up: straight away.
    back = await owner.put(URL, json={"address": None}, headers=CSRF)
    assert back.json()["address"] == "81.2.69.160" and back.json()["manual"] is False
    assert asked.call_count == 2 and await _used() == "81.2.69.160"
