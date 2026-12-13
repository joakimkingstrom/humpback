"""Gigs people add themselves, what each person shares, and the record servers give each
other (humpback.live.sharing, humpback.federation.gigs)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import GigRecord, LiveShow, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import gigs, open_network, signing, standing
from humpback.live import sharing
from tests.fakes import CSRF, FakePlex
from tests.test_live import RADIOHEAD_MBID, STOCKHOLM, owner_listening, refresh
from tests.test_open_network import Other, _me, _net, _on

pytestmark = pytest.mark.db

SOON = (dt.datetime.now(dt.UTC).date() + dt.timedelta(days=30)).isoformat()
LATER = (dt.datetime.now(dt.UTC).date() + dt.timedelta(days=60)).isoformat()
DEBASER = {"venue": "Debaser", "city": "Stockholm", "country": "se"} | {
    "latitude": 59.3170,
    "longitude": 18.0740,
}
ACTS = [{"name": "Radiohead"}, {"name": "The Support"}]
GIG = {"acts": ACTS, "start_date": SOON, "start_time": "20:00", **DEBASER}


def _record(signer: Any, told: list[dict[str, Any]], **changes: object) -> dict[str, str]:
    body = json.dumps(
        {"from": signer.id, "made": utcnow().isoformat(), "gigs": told} | changes,
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return {
        "record": body,
        "signature": signing.b64(signer.private.sign(gigs.SIGNS + body.encode())),
    }


def _gig(number: int, act: str, **changes: object) -> dict[str, Any]:
    return {
        "id": f"{number:032x}", "date": SOON, "name": f"{act} at Debaser",
        "acts": [{"name": act}], "venue": "Debaser", "city": "Stockholm", "country": "SE",
        "lat": 59.317, "lon": 18.074, "time": "20:00",
    } | changes  # fmt: skip


async def test_a_gig_of_your_own(app: FastAPI, plex: FakePlex) -> None:
    owner, user_id = await owner_listening(app, plex)
    await owner.put("/api/live/settings", json={**STOCKHOLM, "top_percent": 100}, headers=CSRF)

    for bad in (
        GIG | {"acts": []},
        GIG | {"end_date": "2020-01-01"},
        GIG | {"start_time": "25:00"},
        GIG | {"url": "javascript:alert(1)"},
        GIG | {"longitude": None},
    ):
        assert (await owner.post("/api/live/shows", json=bad, headers=CSRF)).status_code == 422
    added = await owner.post("/api/live/shows", json=GIG, headers=CSRF)
    assert added.status_code == 201, added.text
    gig = added.json()
    assert (gig["source"], gig["own"], gig["name"]) == ("own", True, "Radiohead, The Support")
    assert (gig["venue"], gig["country"], gig["start_time"]) == ("Debaser", "SE", "20:00")
    assert gig["distance_km"] is not None and gig["distance_km"] < 5
    # Linked to the library's Radiohead; the support isn't in it.
    assert [(a["name"], a["item_key"], a["headliner"]) for a in gig["artists"]] == [
        ("Radiohead", 100, True)
    ]
    assert [p["name"] for p in gig["performers"]] == ["Radiohead", "The Support"]
    # Nothing is shared until somebody says so.
    assert (gig["can_share"], gig["shared"], gig["shared_choice"]) == (True, False, None)

    changed = await owner.put(
        f"/api/live/shows/{gig['id']}",
        json=GIG | {"start_date": LATER, "name": "Radiohead, at last"},
        headers=CSRF,
    )
    assert changed.status_code == 200, changed.text
    assert (changed.json()["start_date"], changed.json()["name"]) == (LATER, "Radiohead, at last")

    # A refresh finds nothing from the sources (none is set up) and leaves it alone.
    await refresh(user_id)
    listed = (await owner.get("/api/live/shows")).json()["shows"]
    assert [s["name"] for s in listed] == ["Radiohead, at last"]

    assert (await owner.put("/api/live/shows/999999", json=GIG, headers=CSRF)).status_code == 404
    assert (await owner.delete(f"/api/live/shows/{gig['id']}", headers=CSRF)).status_code == 204
    assert (await owner.get("/api/live/shows")).json()["shows"] == []


async def test_each_person_chooses_what_they_share(app: FastAPI, plex: FakePlex) -> None:
    owner, user_id = await owner_listening(app, plex)
    me = await _me()
    one = (await owner.post("/api/live/shows", json=GIG, headers=CSRF)).json()
    two = (
        await owner.post(
            "/api/live/shows",
            json=GIG | {"acts": [{"name": "Portishead"}], "start_date": LATER},
            headers=CSRF,
        )
    ).json()
    # A gig a gig service found is in the list too.
    async with get_sessionmaker()() as db:
        db.add(
            LiveShow(
                user_id=user_id, source="jambase", source_id="jb-1", name="Listed by JamBase",
                start_date=dt.date.fromisoformat(SOON),
                performers=[{"name": "Radiohead", "headliner": True}],
                artists=[], fetched_at=utcnow(), venue="Elsewhere",
            )
        )  # fmt: skip
        await db.commit()
        listed = int(await db.scalar(select(LiveShow.id).where(LiveShow.source == "jambase")))

    async def given() -> list[str]:
        async with get_sessionmaker()() as db:
            kept = await gigs.own(db, me)
            await db.commit()
            return [g["name"] for g in json.loads(kept["record"])["gigs"]]

    seen = (await owner.get("/api/live/sharing")).json()
    by_source = {s["source"]: s for s in seen["sources"]}
    assert seen["from_network"] is True and seen["server_on"] is True
    own = by_source["own"]
    assert (own["may_share"], own["shared"], own["gigs"]) == (True, False, 2)
    # A gig service's listings can be shared too: its terms are told, and it's their call.
    jambase = by_source["jambase"]
    assert (jambase["may_share"], jambase["caution"], own["caution"]) == (True, True, False)
    assert "terms" in jambase["why"]
    assert by_source["network"]["may_share"] is False
    assert await given() == []

    # One gig, by itself.
    put = await owner.put(
        "/api/live/shared", json={"ids": [one["id"]], "shared": True}, headers=CSRF
    )
    assert put.status_code == 204
    assert await given() == ["Radiohead, The Support"]
    # A gig a service found, by itself and then by its source: whatever found it, it's theirs
    # to share.
    await owner.put("/api/live/shared", json={"ids": [listed], "shared": True}, headers=CSRF)
    assert await given() == ["Radiohead, The Support", "Listed by JamBase"]
    await owner.put("/api/live/shared", json={"ids": [listed], "shared": None}, headers=CSRF)
    assert await given() == ["Radiohead, The Support"]
    by_service = await owner.put(
        "/api/live/sharing", json={"sources": ["jambase"], "from_network": True}, headers=CSRF
    )
    assert by_service.status_code == 200
    assert await given() == ["Radiohead, The Support", "Listed by JamBase"]
    # Only what other servers shared, or no source at all, is refused.
    for name in ("network", "nonsense"):
        refused = await owner.put(
            "/api/live/sharing", json={"sources": [name], "from_network": True}, headers=CSRF
        )
        assert refused.status_code == 409

    # Everything they add themselves; and one of those, not.
    chosen = await owner.put(
        "/api/live/sharing", json={"sources": ["own"], "from_network": True}, headers=CSRF
    )
    assert chosen.status_code == 200
    assert {s["source"]: s["shared"] for s in chosen.json()["sources"]}["own"] is True
    assert await given() == ["Radiohead, The Support", "Portishead"]
    await owner.put("/api/live/shared", json={"ids": [two["id"]], "shared": False}, headers=CSRF)
    assert await given() == ["Radiohead, The Support"]
    shows = {s["name"]: s for s in (await owner.get("/api/live/shows")).json()["shows"]}
    assert (shows["Portishead"]["shared"], shows["Portishead"]["shared_choice"]) == (False, False)
    assert shows["Radiohead, The Support"]["shared"] is True
    assert (shows["Listed by JamBase"]["can_share"], shows["Listed by JamBase"]["shared"]) == (
        True, False,
    )  # fmt: skip
    # ...back to going by the source.
    await owner.put("/api/live/shared", json={"ids": [two["id"]], "shared": None}, headers=CSRF)
    assert len(await given()) == 2

    # What goes out says what, when and where, and nothing of who.
    async with get_sessionmaker()() as db:
        out = await gigs.to_give(db, me)
    assert out is not None
    record = json.loads(out["record"])
    assert set(record) == {"from", "made", "gigs"}
    first = record["gigs"][0]
    assert first["acts"][0] == {"name": "Radiohead", "mbid": RADIOHEAD_MBID}
    assert (first["venue"], first["country"], first["time"]) == ("Debaser", "SE", "20:00")
    assert "owner" not in out["record"] and "user" not in out["record"]
    assert gigs.read(out["record"]) is not None

    # The admin's switch is over everybody's choices.
    off = await owner.put("/api/federation/gigs", json={"on": False}, headers=CSRF)
    assert off.status_code == 200
    assert (off.json()["on"], off.json()["given"], off.json()["people"]) == (False, 0, 1)
    # (A record with no gigs goes out, to take the last one's place where that had got to:
    # made again at the next round.)
    assert await given() == []
    async with get_sessionmaker()() as db:
        emptied = await gigs.to_give(db, me)
    assert emptied is not None and json.loads(emptied["record"])["gigs"] == []
    assert json.loads(emptied["record"])["made"] > record["made"]
    assert (await owner.get("/api/live/sharing")).json()["server_on"] is False


def test_a_record_is_read_strictly() -> None:
    other = Other("Other")
    good = _record(other, [_gig(1, "Radiohead")])["record"]
    assert gigs.read(good) is not None
    said = json.loads(good)
    gig = said["gigs"][0]
    for bad in (
        gig | {"date": "next friday"},
        gig | {"date": "2027-02-31"},
        gig | {"acts": []},
        gig | {"url": "javascript:alert(1)"},
        gig | {"lat": 123.0},
        gig | {"id": "../../etc"},
        gig | {"time": "8pm"},
    ):
        assert gigs.read(json.dumps(said | {"gigs": [bad]})) is None
    assert gigs.read(json.dumps(said | {"gigs": [gig] * (gigs.MOST + 1)})) is None
    assert gigs.read(json.dumps(said | {"made": "2026-12-11T10:00:00"})) is None


async def test_gigs_other_servers_shared(app: FastAPI, plex: FakePlex) -> None:
    owner, user_id = await owner_listening(app, plex)
    await owner.put("/api/live/settings", json={**STOCKHOLM, "top_percent": 100}, headers=CSRF)
    await _on()
    me = await _me()
    one, two, sly = Other("One"), Other("Two"), Other("Sly")
    one.gigs = _record(
        one,
        [
            _gig(1, "Radiohead", acts=[{"name": "Radiohead", "mbid": RADIOHEAD_MBID}]),
            _gig(2, "Somebody Else"),  # (nobody this person listens to)
            _gig(3, "Portishead", lat=51.45, lon=-2.59, city="Bristol", country="GB"),  # (far)
            _gig(4, "Portishead", lat=None, lon=None),  # (no saying how far)
            _gig(5, "Portishead", date="2020-01-01"),  # (long gone)
        ],
    )
    same = _gig(9, "Radiohead", acts=[{"name": "radiohead"}])  # (told of by both servers)
    two.gigs = _record(two, [same, _gig(10, "Portishead", date=LATER)])
    sly.gigs = _record(one, [_gig(11, "Portishead")])  # (signed by somebody else: not kept)
    rng = random.Random(1)  # noqa: S311

    async def meet(*others: Other) -> None:
        async with get_sessionmaker()() as db, _net(*others) as http:
            for other in others:
                await open_network.add(db, http, me, other.address)
            await db.commit()
            for _ in range(5):
                await open_network.round_(db, http, get_settings(), me, rng)
                for row in await db.scalars(select(OpenServer)):
                    row.busy_until = None
                await db.commit()
                open_network.places = open_network.rounds.Places()

    await meet(one, two, sly)
    async with get_sessionmaker()() as db:
        kept = set(await db.scalars(select(GigRecord.key_id)))
    assert kept == {one.id, two.id}

    # Nobody has standing here yet: their gigs are only their word, and aren't shown.
    await refresh(user_id)
    assert (await owner.get("/api/live/shows")).json()["shows"] == []
    seen = (await owner.get("/api/federation/gigs")).json()
    assert (seen["servers"], seen["held"], seen["waiting"]) == (0, 0, 2)

    async with get_sessionmaker()() as db:
        for row in await db.scalars(select(OpenServer).where(OpenServer.key_id.in_(kept))):
            row.checked = standing.EARN
            row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        await db.commit()
    seen = (await owner.get("/api/federation/gigs")).json()
    assert (seen["servers"], seen["held"], seen["waiting"]) == (2, 7, 0)

    await refresh(user_id)
    shows = (await owner.get("/api/live/shows")).json()["shows"]
    # Radiohead once (two servers told of it), and the later Portishead: near, upcoming, and
    # by artists this person listens to.
    assert [(s["name"], s["source"]) for s in shows] == [
        ("Radiohead at Debaser", "network"),
        ("Portishead at Debaser", "network"),
    ]
    assert shows[0]["artists"][0]["item_key"] == 100
    # What another server shared isn't this person's to pass on.
    assert (shows[0]["can_share"], shows[0]["own"]) == (False, False)
    again = await owner.put(
        "/api/live/shared", json={"ids": [shows[0]["id"]], "shared": True}, headers=CSRF
    )
    assert again.status_code == 409
    async with get_sessionmaker()() as db:
        assert await gigs.shared(db, utcnow().date()) == []

    # A server that stops sharing: its gigs go at the next meeting and refresh.
    two.gigs = None
    await meet(one, two, sly)
    await refresh(user_id)
    shows = (await owner.get("/api/live/shows")).json()["shows"]
    assert [s["name"] for s in shows] == ["Radiohead at Debaser"]

    # A person who would sooner not see other servers' gigs.
    off = await owner.put(
        "/api/live/sharing", json={"sources": [], "from_network": False}, headers=CSRF
    )
    assert off.status_code == 200 and off.json()["from_network"] is False
    assert (await owner.get("/api/live/shows")).json()["shows"] == []
    await refresh(user_id)
    assert (await owner.get("/api/live/shows")).json()["shows"] == []
    assert sharing.BY_NAME["network"].may_share is False
