"""The gigs people share, between paired servers (humpback.federation.friends_gigs): the
record a server signs for the open network, given to a paired server that asks; taken
when an admin says so, shown to the people who choose to see other servers' gigs; let go
again."""

from __future__ import annotations

import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI

from humpback.federation import friends_gigs, gigs
from humpback.federation.signing import key_id, unb64
from tests.fakes import CSRF, FakePlex
from tests.test_friends_words import URL, _kind, _switch, _taken
from tests.test_gig_sharing import GIG, LATER, _gig, _record
from tests.test_live import RADIOHEAD_MBID, STOCKHOLM, owner_listening, refresh
from tests.test_open_network import Other
from tests.test_shared_libraries import _get, _pair

pytestmark = pytest.mark.db

GIGS = "gigs"


async def test_this_server_gives_the_gigs_its_people_share(app: FastAPI, plex: FakePlex) -> None:
    owner, _user_id = await owner_listening(app, plex)
    one = (await owner.post("/api/live/shows", json=GIG, headers=CSRF)).json()
    await owner.post("/api/live/shows", json=GIG | {"start_date": LATER}, headers=CSRF)
    put = await owner.put(
        "/api/live/shared", json={"ids": [one["id"]], "shared": True}, headers=CSRF
    )
    assert put.status_code == 204
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    got = await _get(away, friends_gigs.PATH)
    assert got.status_code == 200, got.text
    given = got.json()
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(given["signature"]), gigs.SIGNS + given["record"].encode()
    )
    record = json.loads(given["record"])
    assert record["from"] == key_id(away.home)
    # Only what was shared: who plays, when and where.
    assert [g["name"] for g in record["gigs"]] == ["Radiohead, The Support"]
    # Not on humpback.network, but paired: the people sharing are told where it goes.
    sharing = (await owner.get("/api/live/sharing")).json()
    assert (sharing["network_on"], sharing["friends_on"]) == (False, True)

    # Giving turned off for that server: nothing given.
    kind = await _switch(owner, peer, GIGS, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    assert (await _get(away, friends_gigs.PATH)).status_code == 403
    assert (await owner.get("/api/live/sharing")).json()["friends_on"] is False


async def test_a_paired_servers_gigs_are_shown(app: FastAPI, plex: FakePlex) -> None:
    owner, user_id = await owner_listening(app, plex)
    await owner.put("/api/live/settings", json={**STOCKHOLM, "top_percent": 100}, headers=CSRF)
    away, peer = await _pair(owner, plex)
    told = [
        _gig(1, "Radiohead", acts=[{"name": "Radiohead", "mbid": RADIOHEAD_MBID}]),
        _gig(2, "Somebody Else"),  # (nobody this person listens to)
        _gig(5, "Portishead", date="2020-01-01"),  # (long gone)
    ]
    record = {"now": _record(away, told)}
    asked: list[int] = []

    def give(request: httpx.Request) -> httpx.Response:
        assert away.home is not None
        away._read(request, away.home)
        asked.append(1)
        return httpx.Response(200, json=record["now"])

    plex.router.get(f"{away.address}{friends_gigs.PATH}").mock(side_effect=give)

    async def shown() -> list[tuple[str, str]]:
        await refresh(user_id)
        shows = (await owner.get("/api/live/shows")).json()["shows"]
        return [(s["name"], s["source"]) for s in shows]

    # Not taken until an admin says so.
    await _taken()
    assert asked == [] and await shown() == []

    # Taken: shown as other servers' gigs are, to a person near it who listens to them.
    await _switch(owner, peer, GIGS, take=True)
    await _taken()
    assert await shown() == [("Radiohead at Debaser", "network")]
    kind = _kind((await owner.get(URL)).json()["peers"][0], GIGS)
    assert (kind["held"], kind["offered"], kind["problem"]) == (2, 3, None)
    seen = (await owner.get("/api/federation/gigs")).json()
    assert (seen["servers"], seen["held"], seen["waiting"]) == (1, 3, 0)

    # A record somebody else signed isn't kept: the one held stands.
    record["now"] = _record(Other("Sly"), [_gig(11, "Portishead")])
    await _taken()
    kind = _kind((await owner.get(URL)).json()["peers"][0], GIGS)
    assert kind["problem"] == "Away gave gigs it hadn't signed."
    assert await shown() == [("Radiohead at Debaser", "network")]

    # Not taken any more: its gigs aren't shown.
    record["now"] = _record(away, told)
    kind = await _switch(owner, peer, GIGS, take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert await shown() == []

    # Taken again, then the pairing ends: its gigs go with it.
    await _switch(owner, peer, GIGS, take=True)
    await _taken()
    assert await shown() == [("Radiohead at Debaser", "network")]
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert await shown() == []
