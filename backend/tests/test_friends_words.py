"""Similar artists, styles, moods and popularity between paired servers
(humpback.federation.friends_words): given as a server's own word, signed; taken when an
admin says so; filled where the library has nothing of its own; taken out again."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback.db import get_sessionmaker
from humpback.db.models import FriendWord, NetworkFilled, SimilarArtist, Track
from humpback.federation import friends, friends_words, metadata, signing
from humpback.federation.signing import key_id, unb64
from tests.fakes import CSRF, FakePlex
from tests.test_federation import Away
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_said import OK_COMPUTER, PORTISHEAD, RADIOHEAD, _artists, _similar, _tags
from tests.test_shared_libraries import _get, _pair

pytestmark = pytest.mark.db

A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
URL = "/api/federation"


class Friend:
    """What Away gives of a kind that goes by keys (its own word, unless told otherwise), as
    it gives it to the app."""

    def __init__(
        self, away: Away, plex: FakePlex, says: dict[str, Any], kind: Any = friends_words
    ) -> None:
        self.away = away
        self.says = says
        self.signs: bytes = kind.SIGNS
        self.asked: list[list[str]] = []
        self.summaries = 0
        self.sign_with = away.private
        at = away.address
        plex.router.get(url__startswith=f"{at}{kind.SUMMARY_PATH}").mock(side_effect=self._summary)
        plex.router.post(f"{at}{kind.PACK_PATH}").mock(side_effect=self._pack)

    def _summary(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        self.summaries += 1
        now = hashlib.sha256(json.dumps(sorted(self.says.items())).encode()).hexdigest()
        if request.url.params.get("known") == now:
            return httpx.Response(200, json={"version": now, "same": True})
        bits = metadata.summarise(sorted(self.says))
        return httpx.Response(
            200,
            json={
                "version": now,
                "same": False,
                "count": len(self.says),
                "hashes": metadata.HASHES,
                "bits": base64.b64encode(bits).decode(),
            },
        )

    def _pack(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        keys = json.loads(request.content)["keys"]
        self.asked.append(keys)
        pack = {
            "from": self.away.id,
            "made": dt.datetime.now(dt.UTC).isoformat(),
            "items": [[key, self.says[key]] for key in keys if key in self.says],
        }
        body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
        signature = signing.b64(self.sign_with.sign(self.signs + body.encode()))
        return httpx.Response(200, json={"pack": body, "signature": signature})


async def _recordings(sid: int) -> dict[str, int]:
    """Two tracks with recording IDs: A with no number of its own, B with one."""
    async with get_sessionmaker()() as db:
        keys = list(
            await db.scalars(
                select(Track.item_key).where(Track.library_id == sid).order_by(Track.item_key)
            )
        )
        for key, mbid, number in zip(keys, (A, B), (None, 777), strict=False):
            await db.execute(
                text("UPDATE tracks SET mbid = :m, popularity = :n WHERE item_key = :k"),
                {"m": mbid, "n": number, "k": key},
            )
        await db.execute(
            text("UPDATE tracks SET mbid = NULL WHERE library_id = :s AND item_key > :k"),
            {"s": sid, "k": keys[1]},
        )
        await db.commit()
    return {A: keys[0], B: keys[1]}


async def _listenbrainz(track: int) -> int | None:
    async with get_sessionmaker()() as db:
        return await db.scalar(select(Track.listenbrainz).where(Track.item_key == track))


async def _numbers(sid: int) -> dict[str, int | None]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(Track.mbid, Track.popularity).where(
                Track.library_id == sid, Track.mbid.in_([A, B])
            )
        )
        return {str(mbid): n for mbid, n in rows}


async def _switch(
    owner: httpx.AsyncClient, peer: int, kind: str = "said", **switches: bool
) -> dict[str, Any]:
    put = await owner.put(f"{URL}/pairings/{peer}/exchange/{kind}", json=switches, headers=CSRF)
    assert put.status_code == 200, put.text
    return _kind(put.json(), kind)


def _kind(peer: dict[str, Any], kind: str = "said") -> dict[str, Any]:
    return dict(next(one for one in peer["exchange"] if one["kind"] == kind))


async def _taken() -> None:
    from humpback.worker import take_from_friends

    await take_from_friends.func()


async def _filled_by() -> dict[tuple[int, str], str | None]:
    async with get_sessionmaker()() as db:
        return {
            (row.item_key, row.kind): row.given_by
            for row in await db.scalars(select(NetworkFilled))
        }


async def test_this_server_gives_its_own_word(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    artists = await _artists(sid)
    await _recordings(sid)
    async with get_sessionmaker()() as db:
        db.add(
            SimilarArtist(
                library_id=sid, artist_item_key=artists["Portishead"], position=0, name="Tricky"
            )
        )
        await db.commit()
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    said = (await _get(away, friends_words.SUMMARY_PATH)).json()
    assert said["count"] == 2
    bits = base64.b64decode(said["bits"])
    assert metadata.may_hold(bits, said["hashes"], f"similar/{PORTISHEAD}")
    assert metadata.may_hold(bits, said["hashes"], f"popularity/{B}")
    assert not metadata.may_hold(bits, said["hashes"], f"popularity/{A}")
    again = (await _get(away, friends_words.SUMMARY_PATH, f"known={said['version']}")).json()
    assert again == {"version": said["version"], "same": True}

    asked = {"keys": [f"similar/{PORTISHEAD}", f"popularity/{B}", f"similar/{RADIOHEAD}"]}
    got = await away.ask("POST", friends_words.PACK_PATH, asked)
    assert got.status_code == 200, got.text
    answer = got.json()
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(answer["signature"]), friends_words.SIGNS + answer["pack"].encode()
    )
    pack = json.loads(answer["pack"])
    assert pack["from"] == key_id(away.home)
    assert pack["items"] == [[f"similar/{PORTISHEAD}", ["Tricky"]], [f"popularity/{B}", 777]]
    bad = await away.ask("POST", friends_words.PACK_PATH, {"keys": "similar"})
    assert bad.status_code == 422

    # Giving turned off for that server: an empty summary, and nothing given.
    kind = await _switch(owner, peer, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    assert (await _get(away, friends_words.SUMMARY_PATH)).json()["count"] == 0
    assert (await away.ask("POST", friends_words.PACK_PATH, asked)).status_code == 403


async def test_a_paired_servers_word_fills_what_the_library_lacks(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    artists = await _artists(sid)
    tracks = await _recordings(sid)
    async with get_sessionmaker()() as db:
        db.add(
            SimilarArtist(
                library_id=sid, artist_item_key=artists["Portishead"], position=0, name="Tricky"
            )
        )
        await db.commit()
    away, peer = await _pair(owner, plex)
    friend = Friend(
        away,
        plex,
        {
            f"similar/{RADIOHEAD}": ["Thom Yorke", "Blur", "thom  yorke", "x" * 500],
            f"styles/{OK_COMPUTER}": ["Art Rock", "Alternative Rock"],
            f"moods/{OK_COMPUTER}": ["Melancholy"],
            # Portishead has similar artists of its own, and B a number: not asked for.
            f"similar/{PORTISHEAD}": ["Massive Attack"],
            f"popularity/{A}": 1200,
            f"popularity/{B}": 5,
            # ListenBrainz's: neither has any here.
            f"listenbrainz/{B}": 60,
            "similar/99999999-9999-4999-8999-999999999999": ["Somebody"],  # (not here)
        },
    )

    # Not taken until an admin says so.
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert (kind["take"], kind["give"], kind["held"]) == (False, True, 0)
    assert (kind["looked_at"], kind["to_ask"]) == (None, None)
    await _taken()
    assert friend.summaries == 0

    # Taken: what the library lacks and its summary may hold, filled at once.
    await _switch(owner, peer, take=True)
    await _taken()
    (asked,) = friend.asked
    assert sorted(asked) == sorted(
        [
            f"similar/{RADIOHEAD}",
            f"styles/{OK_COMPUTER}",
            f"moods/{OK_COMPUTER}",
            f"popularity/{A}",
            f"listenbrainz/{B}",
        ]
    )
    assert await _similar(sid, artists["Radiohead"]) == ["Thom Yorke", "Blur", "x" * 120]
    assert await _similar(sid, artists["Portishead"]) == ["Tricky"]
    assert ("OK Computer", "Art Rock") in await _tags(sid, "style")
    assert ("OK Computer", "Melancholy") in await _tags(sid, "mood")
    assert await _numbers(sid) == {A: 1200, B: 777}
    by = await _filled_by()
    assert by[(tracks[A], "popularity")] == friends.giver(peer)
    assert by[(tracks[B], "listenbrainz")] == friends.giver(peer)
    assert await _listenbrainz(tracks[B]) == 60
    assert by[(artists["Radiohead"], "similar")] == friends.giver(peer)
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert (kind["held"], kind["offered"], kind["problem"]) == (5, 8, None)
    # (Everything it may have of use here was asked for: nothing is left.)
    assert kind["looked_at"] is not None and kind["to_ask"] == 0

    # What was filled from it isn't given on as this server's own.
    got = await away.ask("POST", friends_words.PACK_PATH, {"keys": [f"similar/{RADIOHEAD}"]})
    assert json.loads(got.json()["pack"])["items"] == []

    # Nothing new: nothing more is asked for.
    await _taken()
    assert len(friend.asked) == 1

    # Not taken any more: what it filled is taken out.
    kind = await _switch(owner, peer, take=False)
    assert (kind["take"], kind["held"], kind["looked_at"], kind["to_ask"]) == (False, 0, None, None)
    assert await _similar(sid, artists["Radiohead"]) == []
    assert ("OK Computer", "Art Rock") not in await _tags(sid, "style")
    assert await _numbers(sid) == {A: None, B: 777}
    assert await _filled_by() == {}
    assert await _listenbrainz(tracks[B]) is None
    async with get_sessionmaker()() as db:
        assert list(await db.scalars(select(FriendWord))) == []

    # Taken again, then the pairing ends: what it filled goes with it.
    await _switch(owner, peer, take=True)
    await _taken()
    assert await _numbers(sid) == {A: 1200, B: 777}
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert await _numbers(sid) == {A: None, B: 777}
    assert await _similar(sid, artists["Radiohead"]) == []


async def test_what_is_still_to_be_asked_for_is_kept(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """More than an hour's asking: what was left is kept, for how the pairing is doing, and
    asked for the next hour."""
    owner, _mine, _sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    Friend(
        away,
        plex,
        {
            f"similar/{RADIOHEAD}": ["Thom Yorke"],
            f"styles/{OK_COMPUTER}": ["Art Rock"],
            f"moods/{OK_COMPUTER}": ["Melancholy"],
            f"popularity/{A}": 1200,
        },
    )
    monkeypatch.setattr(friends_words, "PAGE", 1)
    monkeypatch.setattr(friends_words, "PAGES", 2)
    await _switch(owner, peer, take=True)
    await _taken()
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert (kind["held"], kind["to_ask"]) == (2, 1)
    await _taken()
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert kind["held"] > 2 and kind["to_ask"] == 0


async def test_a_pack_it_didnt_sign_is_refused(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _recordings(sid)
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex, {f"popularity/{A}": 1200})
    friend.sign_with = Ed25519PrivateKey.generate()
    await _switch(owner, peer, take=True)
    await _taken()
    assert len(friend.asked) == 1
    assert await _numbers(sid) == {A: None, B: 777}
    kind = _kind((await owner.get(URL)).json()["peers"][0])
    assert kind["problem"] == "Away gave a pack it hadn't signed."
