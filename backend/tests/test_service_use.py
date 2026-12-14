"""How much this server asks of each outside service (humpback.service_use): counted where
requests leave, by the host, written day by day and kept for 30 days."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import service_use
from humpback.db import get_sessionmaker
from humpback.db.models import ServiceUse
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db


def test_a_host_is_known_by_its_service() -> None:
    assert service_use.service_of("musicbrainz.org") == "musicbrainz"
    assert service_use.service_of("beta.MusicBrainz.org.") == "musicbrainz"
    assert service_use.service_of("critiquebrainz.org") == "critiquebrainz"
    assert service_use.service_of("ia800.us.archive.org") == "coverartarchive"
    assert service_use.service_of("webservice.fanart.tv") == "fanart"
    assert service_use.service_of("i.scdn.co") == "spotify"
    assert service_use.service_of("notmusicbrainz.org") is None
    assert service_use.service_of("humpback.example") is None


async def test_what_was_asked_of_each_service_is_counted(app: FastAPI, plex: FakePlex) -> None:
    owner, _sid = await owner_with_own_library(app)
    service_use._counted.clear()
    plex.router.get("https://api.deezer.com/search").mock(
        return_value=httpx.Response(200, content=b"x" * 1000)
    )
    plex.router.get("https://elsewhere.example/").mock(return_value=httpx.Response(200))
    async with httpx.AsyncClient() as http:
        for _ in range(3):
            got = await http.get("https://api.deezer.com/search")
            assert len(got.content) == 1000
        await http.get("https://elsewhere.example/")  # (not a service: not counted)

    # Shown at once, before it's written ...
    used = (await owner.get("/api/admin/services/use")).json()
    assert [(u["service"], u["requests"], u["bytes"]) for u in used] == [("deezer", 3, 3000)]
    assert used[0]["last_at"] is not None
    # ... and added to what was written before.
    async with get_sessionmaker()() as db:
        old = dt.datetime.now(dt.UTC) - dt.timedelta(days=40)
        db.add(ServiceUse(day=old.date(), service="deezer", requests=9, bytes=9, last_at=old))
        await db.commit()
        await service_use.write(db)
        await service_use.write(db)  # (nothing new: nothing added)
        # (More than 30 days ago: gone.)
        kept = list(await db.scalars(select(ServiceUse)))
    assert [(k.service, k.requests, k.bytes) for k in kept] == [("deezer", 3, 3000)]
    async with httpx.AsyncClient() as http:
        await http.get("https://api.deezer.com/search")
    used = (await owner.get("/api/admin/services/use")).json()
    assert [(u["service"], u["requests"], u["bytes"]) for u in used] == [("deezer", 4, 4000)]
