"""The sound analysis between paired servers (humpback.federation.friends_analysis): given
by recording, signed, taken when an admin says so, believed at once, checked once our own
analyser hears the track, and taken out when it's no longer taken."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import FastAPI

from humpback import sonic_file
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import put_instance_value
from humpback.db.models import PeerExchange
from humpback.federation import friends, friends_analysis, metadata, open_analysis, signing
from humpback.federation.signing import key_id, unb64
from tests.fakes import CSRF, FakePlex
from tests.test_federation import Away, _public
from tests.test_open_analysis import (
    GLORY,
    KARMA,
    MODELS,
    MYSTERONS,
    PARANOID,
    _given,
    _item,
    _recordings,
    _results,
    _rows,
)
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import (
    _get,
    _pair,
    sonic_dir,  # noqa: F401 - a fixture
)

pytestmark = pytest.mark.db

ELSEWHERE = "aaaaaaaa-0000-4000-8000-000000000009"
URL = "/api/federation"


class Giver:
    """Away's own analysis, as it gives it to the app."""

    def __init__(self, away: Away, plex: FakePlex, items: dict[str, dict[str, Any]]) -> None:
        self.away = away
        self.items = items
        self.version = 1
        self.models = dict(MODELS)
        self.asked: list[dict[str, Any]] = []
        self.summaries = 0
        self.sign_with = away.private
        at = away.address
        plex.router.get(url__startswith=f"{at}{friends_analysis.SUMMARY_PATH}").mock(
            side_effect=self._summary
        )
        plex.router.post(f"{at}{friends_analysis.RECORDINGS_PATH}").mock(side_effect=self._pack)

    @property
    def summary_version(self) -> str:
        said = [self.version, sorted(self.models.items()), sorted(self.items)]
        return hashlib.sha256(json.dumps(said).encode()).hexdigest()

    def _summary(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        self.summaries += 1
        way = {"version": self.version, "models": self.models}
        now = self.summary_version
        if request.url.params.get("known") == now:
            return httpx.Response(200, json={"version": now, "same": True, "analysis": way})
        bits = metadata.summarise(sorted(self.items))
        return httpx.Response(
            200,
            json={
                "version": now,
                "same": False,
                "count": len(self.items),
                "hashes": metadata.HASHES,
                "bits": base64.b64encode(bits).decode(),
                "analysis": way,
            },
        )

    def _pack(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        asked = json.loads(request.content)
        self.asked.append(asked)
        pack = {
            "from": self.away.id,
            "made": dt.datetime.now(dt.UTC).isoformat(),
            "version": self.version,
            "models": self.models,
            "items": [
                {"id": mbid, **self.items[mbid]} for mbid in asked["want"] if mbid in self.items
            ],
        }
        body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
        signature = signing.b64(self.sign_with.sign(friends_analysis.SIGNS + body.encode()))
        return httpx.Response(200, json={"pack": body, "signature": signature})


async def _switch(owner: httpx.AsyncClient, peer: int, **switches: bool) -> dict[str, Any]:
    put = await owner.put(f"{URL}/pairings/{peer}/exchange/analysis", json=switches, headers=CSRF)
    assert put.status_code == 200, put.text
    return _kind(put.json())


def _kind(peer: dict[str, Any]) -> dict[str, Any]:
    return dict(next(kind for kind in peer["exchange"] if kind["kind"] == "analysis"))


async def _taken() -> None:
    from humpback.worker import take_from_friends

    await take_from_friends.func()


async def _state(peer: int) -> PeerExchange:
    async with get_sessionmaker()() as db:
        row = await db.get(PeerExchange, (peer, friends.ANALYSIS))
        assert row is not None
        return row


async def test_this_server_gives_a_paired_server_its_own_analysis(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _recordings(sid, Paranoid_Android=PARANOID, Karma_Police=KARMA)
    album = folder / "Radiohead" / "OK Computer"
    _results(
        tmp_path / "sonic.db",
        {
            album / "02 Paranoid Android.flac": [1, 0, 0, 0],
            album / "06 Karma Police.flac": [0, 1, 0, 0],
        },
    )
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    # A summary of the recordings its own analyser has heard, with the way it analyses.
    got = await _get(away, friends_analysis.SUMMARY_PATH)
    assert got.status_code == 200, got.text
    said = got.json()
    assert said["analysis"] == {"version": 1, "models": MODELS}
    assert (said["count"], said["same"]) == (2, False)
    bits = base64.b64decode(said["bits"])
    assert metadata.may_hold(bits, said["hashes"], PARANOID)
    assert not metadata.may_hold(bits, said["hashes"], ELSEWHERE)
    # Nothing has changed: only that it hasn't.
    again = (await _get(away, friends_analysis.SUMMARY_PATH, f"known={said['version']}")).json()
    assert again["same"] is True and "bits" not in again

    # The analysis of the recordings asked for, in a pack the app signs.
    asked = {"want": [PARANOID, ELSEWHERE], "models": {}}
    got = await away.ask("POST", friends_analysis.RECORDINGS_PATH, asked)
    assert got.status_code == 200, got.text
    answer = got.json()
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(answer["signature"]), friends_analysis.SIGNS + answer["pack"].encode()
    )
    pack = json.loads(answer["pack"])
    assert pack["from"] == key_id(away.home)
    assert (pack["version"], pack["models"]) == (1, MODELS)
    (item,) = pack["items"]
    assert item["id"] == PARANOID and item["measures"] == {"loudness_lufs": -7.5}
    numbers = np.frombuffer(base64.b64decode(item["numbers"]["effnet_track"]), dtype="<f2")
    assert numbers.tolist() == [1, 0, 0, 0]
    # An asker that goes by another model for a kind gets none of that kind.
    other = {"want": [PARANOID], "models": {"effnet_track": "effnet-b"}}
    got = await away.ask("POST", friends_analysis.RECORDINGS_PATH, other)
    assert set(json.loads(got.json()["pack"])["items"][0]["numbers"]) == {"clap"}
    bad = await away.ask("POST", friends_analysis.RECORDINGS_PATH, {"want": ["not-an-id"]})
    assert bad.status_code == 422
    # Only for paired servers.
    stranger = Ed25519PrivateKey.generate()
    got = await away.ask(
        "POST",
        friends_analysis.RECORDINGS_PATH,
        asked,
        private=stranger,
        signer=key_id(_public(stranger)),
    )
    assert got.status_code == 401

    # Giving turned off for that server: its summary is empty, and nothing is given.
    kind = await _switch(owner, peer, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    said = (await _get(away, friends_analysis.SUMMARY_PATH)).json()
    assert (said["count"], said["analysis"]) == (0, None)
    got = await away.ask("POST", friends_analysis.RECORDINGS_PATH, asked)
    assert got.status_code == 403


async def test_a_paired_servers_analysis_is_taken_checked_and_taken_out(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    keys = await _recordings(
        sid, Paranoid_Android=PARANOID, Karma_Police=KARMA, Glory_Box=GLORY, Mysterons=MYSTERONS
    )
    away, peer = await _pair(owner, plex)
    giver = Giver(
        away,
        plex,
        {
            PARANOID: _item([1, 0, 0, 0], "theirs:1"),
            KARMA: _item([0.9, 0.1, 0, 0], "theirs:2"),
            # Another recording's numbers under this one's name.
            GLORY: _item([0, 0, 0, 1], "theirs:3"),
            # A track of another length isn't this recording; one this server doesn't have
            # isn't asked for.
            MYSTERONS: _item([0, 1, 0, 0], "theirs:4", seconds=240.0),
            ELSEWHERE: _item([0, 0, 1, 0], "theirs:9"),
        },
    )

    # Given, but not taken until an admin says so.
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert (kind["kind"], kind["take"], kind["give"], kind["held"]) == ("analysis", False, True, 0)
    await _taken()
    assert giver.summaries == 0

    # Taken: what its summary may hold that nothing here has analysed, believed at once
    # (with no analysis of our own: its way of analysing is this server's from now).
    kind = await _switch(owner, peer, take=True)
    assert kind["take"] is True
    await _taken()
    (asked,) = giver.asked
    assert sorted(asked["want"]) == sorted([PARANOID, KARMA, GLORY, MYSTERONS])
    assert asked["models"] == {}
    rows = await _rows(sid)
    assert set(rows) == {keys["Paranoid Android"], keys["Karma Police"], keys["Glory Box"]}
    assert rows[keys["Paranoid Android"]].audio_id == "theirs:1"
    assert await _given(sid) == dict.fromkeys(rows, friends.giver(peer))
    async with get_sessionmaker()() as db:
        own = await open_analysis.own_library.find(db)
        assert own is not None
        assert await open_analysis.ours(db, get_settings().data_dir, own) == (1, MODELS)
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert (kind["offered"], kind["held"], kind["problem"]) == (5, 3, None)
    assert kind["taken_at"] is not None
    # The open network's card doesn't count it as the open network's.
    assert (await owner.get(f"{URL}/analysis")).json()["taken"] == 0

    # Nothing new: nothing more is asked for (the summary hasn't changed).
    await _taken()
    assert len(giver.asked) == 1 and giver.summaries == 2

    # Our own analyser gets to the tracks: what was given is held up against ours.
    # Paranoid Android's numbers were right; Glory Box's were some other music's.
    monkeypatch.setattr(open_analysis, "LEAST_OTHERS", 2)
    album = folder / "Radiohead" / "OK Computer"
    dummy = folder / "Portishead" / "Dummy"
    heard = {
        album / "02 Paranoid Android.flac": [1, 0.05, 0, 0],
        dummy / "11 Glory Box.flac": [0, 1, 0, 0],
        dummy / "11 Glory Box (copy).flac": [0, 1, 0, 0],  # (the same track)
        folder / "loose" / "A demo.flac": [0, 0.8, 0.3, 0],
    }
    _results(tmp_path / "sonic.db", heard)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    assert await _given(sid) == {keys["Karma Police"]: friends.giver(peer)}
    state = await _state(peer)
    assert (state.checked, state.mismatches, state.stopped_at) == (2, 1, None)
    assert state.evidence[0]["track"] == keys["Glory Box"]

    # Not taken any more: what it gave is taken out.
    kind = await _switch(owner, peer, take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert await _given(sid) == {}
    assert keys["Karma Police"] not in await _rows(sid)

    # Taken again: a fresh start (and it has Mysterons as ours is now).
    giver.items[MYSTERONS] = _item([0, 1, 0, 0], "theirs:4")
    kind = await _switch(owner, peer, take=True)
    assert (kind["checked"], kind["mismatches"]) == (0, 0)
    await _taken()
    assert await _given(sid) == {
        keys["Karma Police"]: friends.giver(peer),
        keys["Mysterons"]: friends.giver(peer),
    }

    # Too much of it wrong: everything it gave is taken out, and nothing more is taken from
    # it until an admin turns it on again.
    monkeypatch.setattr(friends, "STOP_AT", 1)
    _results(tmp_path / "sonic.db", heard | {album / "06 Karma Police.flac": [0, 1, 0.1, 0]})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    state = await _state(peer)
    assert state.stopped_at is not None and (state.checked, state.mismatches) == (1, 1)
    assert state.problem is not None and "taken out" in state.problem
    assert await _given(sid) == {}
    assert keys["Mysterons"] not in await _rows(sid)
    summaries = giver.summaries
    await _taken()
    assert giver.summaries == summaries
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert kind["stopped_at"] is not None and kind["take"] is True


async def test_what_a_paired_server_gave_goes_with_the_pairing(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    sonic_dir: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    keys = await _recordings(sid, Paranoid_Android=PARANOID)
    away, peer = await _pair(owner, plex)
    Giver(away, plex, {PARANOID: _item([1, 0, 0, 0], "theirs:1")})
    await _switch(owner, peer, take=True)
    await _taken()
    assert await _given(sid) == {keys["Paranoid Android"]: friends.giver(peer)}

    # The other server ends the pairing: what it gave goes, and the track waits for our own
    # analyser (or another server).
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert (await owner.get(URL)).json()["peers"] == []
    assert await _given(sid) == {}
    assert await _rows(sid) == {}


async def test_an_admin_ending_the_pairing_takes_out_what_it_gave(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    sonic_dir: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    keys = await _recordings(sid, Paranoid_Android=PARANOID)
    away, peer = await _pair(owner, plex)
    Giver(away, plex, {PARANOID: _item([1, 0, 0, 0], "theirs:1")})
    await _switch(owner, peer, take=True)
    await _taken()
    assert await _given(sid) == {keys["Paranoid Android"]: friends.giver(peer)}
    ended = await owner.delete(f"{URL}/pairings/{peer}", headers=CSRF)
    assert ended.status_code == 204
    assert await _given(sid) == {} and await _rows(sid) == {}


async def test_a_pack_it_didnt_sign_is_refused(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    sonic_dir: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _recordings(sid, Paranoid_Android=PARANOID)
    away, peer = await _pair(owner, plex)
    giver = Giver(away, plex, {PARANOID: _item([1, 0, 0, 0], "theirs:1")})
    giver.sign_with = Ed25519PrivateKey.generate()
    await _switch(owner, peer, take=True)
    await _taken()
    assert len(giver.asked) == 1
    assert await _rows(sid) == {}
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert kind["problem"] == "Away gave analysis it hadn't signed."

    # One that analyses another way than this server isn't asked at all.
    giver.sign_with = away.private
    async with get_sessionmaker()() as db:
        await put_instance_value(db, open_analysis.ADOPTED_KEY, {"version": 2, "models": MODELS})
        await db.commit()
    await _taken()
    assert len(giver.asked) == 1
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert "another way" in kind["problem"]
