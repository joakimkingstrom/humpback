"""Where plays were heard (the listens map) and the IP location database."""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Listen, PlexServer
from humpback.history import geo, places
from tests.fakes import FakePlex
from tests.own import owner_with_own_library, signed_in
from tests.test_listenbrainz_send import add
from tests.test_sync import owner_with_library

PLACES = {
    "81.2.69.142": geo.Place("London", "United Kingdom", "GB", "EU"),
    "81.2.69.200": geo.Place("Oslo", "Norway", "NO", "EU"),  # the server's public address
    "203.0.113.9": geo.Place("Tokyo", "Japan", "JP", "AS"),
}


class FixedGeo:
    def available(self) -> bool:
        return True

    def place(self, address: str | None) -> geo.Place | None:
        return PLACES.get(address or "")

    def lookup(self, address: str | None) -> str | None:
        if address and address.startswith("192.168."):
            return "Local network"
        place = self.place(address)
        return place.text if place else None


@pytest.fixture(autouse=True)
def fixed_geo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(places, "geo_lookup", lambda _settings: FixedGeo())


def test_local_addresses_need_no_database(tmp_path: Any) -> None:
    lookup = geo.GeoLookup(tmp_path / "missing.mmdb")
    assert lookup.lookup("192.168.1.20") == "Local network"
    assert lookup.lookup("81.2.69.142") is None  # no database yet
    assert lookup.lookup("not an ip") is None


async def test_database_download_falls_back_and_never_raises(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import datetime as dt

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    now = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    with respx.mock() as router:
        current = router.get("https://download.db-ip.com/free/dbip-city-lite-2026-12.mmdb.gz").mock(
            return_value=httpx.Response(404)
        )
        previous = router.get(
            "https://download.db-ip.com/free/dbip-city-lite-2026-11.mmdb.gz"
        ).mock(return_value=httpx.Response(200, content=b"not gzip"))
        async with httpx.AsyncClient() as http:
            assert await geo.update_database(http, get_settings(), now) is False
    assert current.called and previous.called
    assert not (tmp_path / "geoip" / geo.FILE).exists()


@pytest.mark.db
async def test_listens_map(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    ids = [(await who.get("/api/auth/me")).json()["id"] for who in (owner, friend)]
    now = int(time.time())
    # The owner plays at home (placed where the server is), the friend in London.
    await add(ids[0], "own", [(now - 60, "Radiohead", "Paranoid Android")])
    await add(ids[1], "own", [(now - 60, "Portishead", "Glory Box")])
    async with get_sessionmaker()() as db:
        library = await db.scalar(select(PlexServer.id).where(PlexServer.kind == "own"))
        await db.execute(update(PlexServer).values(public_address="81.2.69.200"))
        for user_id, address, network, location in (
            (ids[0], "192.168.1.20", "lan", "Local network"),
            (ids[1], "81.2.69.142", "wan", "London, United Kingdom"),
        ):
            await db.execute(
                update(Listen)
                .where(Listen.user_id == user_id)
                .values(address=address, network=network, location=location, server_id=library)
            )
        await db.commit()
        assert await places.fill_places(db, get_settings()) == 2

    mine = (await owner.get("/api/stats/places", params={"range": "7d"})).json()
    assert [(c["country_code"], c["continent_code"], c["listens"]) for c in mine["countries"]] == [
        ("NO", "EU", 1)
    ]
    assert (mine["located"], mine["total"]) == (1, 1)
    assert mine["attribution"] == "IP geolocation by DB-IP"
    theirs = (await friend.get("/api/stats/places", params={"range": "7d"})).json()
    assert [c["country_code"] for c in theirs["countries"]] == ["GB"]

    europe = (
        await owner.get("/api/stats/places/detail", params={"range": "7d", "continent": "eu"})
    ).json()
    assert europe["listens"] == 1
    assert [a["name"] for a in europe["top_artists"]] == ["Radiohead"]
    assert [t["name"] for t in europe["top_tracks"]] == ["Paranoid Android"]
    assert europe["top_artists"][0]["rating_key"] is None  # no library asked for
    linked = (
        await owner.get(
            "/api/stats/places/detail", params={"range": "7d", "continent": "eu", "server_id": sid}
        )
    ).json()
    # Linked to the library: pictures and links.
    assert linked["top_artists"][0]["rating_key"] == 100
    assert linked["top_tracks"][0]["rating_key"] is not None
    norway = (
        await owner.get("/api/stats/places/detail", params={"range": "7d", "country": "NO"})
    ).json()
    assert norway["cities"] == [{"name": "Local network", "listens": 1}]
    asia = (
        await owner.get("/api/stats/places/detail", params={"range": "7d", "continent": "AS"})
    ).json()
    assert (asia["listens"], asia["top_artists"]) == (0, [])
    bad = await owner.get("/api/stats/places/detail", params={"country": "N0R"})
    assert bad.status_code == 422


@pytest.mark.db
async def test_places_are_filled_in_later(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_library(app, plex)
    user_id = (await owner.get("/api/auth/me")).json()["id"]
    async with get_sessionmaker()() as db:
        # A server connected before public addresses were stored.
        await db.execute(update(PlexServer).values(public_address=None))
        await db.commit()
        async with httpx.AsyncClient() as http:
            assert await places.refresh_public_addresses(db, http, get_settings()) == 1
        server = await db.scalar(select(PlexServer))
        assert server is not None and server.public_address == "81.2.69.200"

    await add(user_id, "plex", [(1_790_000_000 + i * 600, "Radiohead", "Lucky") for i in range(4)])
    async with get_sessionmaker()() as db:
        ids = list(await db.scalars(select(Listen.id).order_by(Listen.id)))
        sid = (await db.scalar(select(PlexServer))).id  # type: ignore[union-attr]
        for listen_id, (address, network) in zip(
            ids,
            [("203.0.113.9", "wan"), ("192.168.1.5", "lan"), ("8.8.8.8", "wan"), (None, None)],
            strict=True,
        ):
            await db.execute(
                update(Listen)
                .where(Listen.id == listen_id)
                .values(address=address, network=network, server_id=sid)
            )
        await db.commit()
        assert await places.fill_places(db, get_settings()) == 3
        rows = (
            await db.execute(
                select(Listen.country_code, Listen.continent_code, Listen.location).order_by(
                    Listen.id
                )
            )
        ).all()
    assert [tuple(r) for r in rows] == [
        ("JP", "AS", "Tokyo, Japan"),
        ("NO", "EU", None),  # at home: the server's place
        ("", None, None),  # unknown to the database: not looked up again
        (None, None, None),  # no address (e.g. an imported scrobble)
    ]
    async with get_sessionmaker()() as db:
        assert await places.fill_places(db, get_settings()) == 0
