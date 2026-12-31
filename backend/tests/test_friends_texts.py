"""Biographies, reviews and albums' ratings between paired servers
(humpback.federation.friends_texts): given as what a server fetched itself, signed; taken
when an admin says so, before what the open network agreed on; held up against the
source; taken out again."""

from __future__ import annotations

import base64
import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import about
from humpback.db import get_sessionmaker
from humpback.db.models import AboutText, Album, AlbumRating, PeerExchange
from humpback.federation import friends, friends_texts, metadata, texts
from humpback.federation.signing import key_id, unb64
from tests.fakes import FakePlex
from tests.test_friends_words import URL, Friend, _kind, _switch, _taken
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_said import OK_COMPUTER, RADIOHEAD, _artists
from tests.test_shared_libraries import _get, _pair
from tests.test_texts import BAND, BAND_PAGE, BAND_TEXT, OTHER, RECORD, RECORD_PAGE, RECORD_TEXT

pytestmark = pytest.mark.db

TEXTS = "texts"
DISCOGS_PAGE = "https://www.discogs.com/master/21491"
CB_PAGE = f"https://critiquebrainz.org/release-group/{OK_COMPUTER}"


def _text(page: str, words: str, revision: str = "100") -> dict[str, Any]:
    return {
        "revision": revision,
        "page": page,
        "text": words,
        "licence": "CC BY-SA 4.0",
        "language": "en",
    }


async def _own_text(key: str, page: str, words: str, *, network: bool = False) -> None:
    async with get_sessionmaker()() as db:
        db.add(
            AboutText(
                key=key, source="wikipedia", text=words, url=page, revision="100",
                language="en", licence="CC BY-SA 4.0", checked_at=dt.datetime.now(dt.UTC),
                network=network, sha256=about.digest(page, words),
            )
        )  # fmt: skip
        await db.commit()


async def _own_rating(source: str, rating: float, votes: int, page: str) -> None:
    async with get_sessionmaker()() as db:
        db.add(
            AlbumRating(
                mbid=OK_COMPUTER, source=source, rating=rating, votes=votes, url=page,
                checked_at=dt.datetime.now(dt.UTC),
            )
        )  # fmt: skip
        await db.commit()


async def _texts() -> dict[tuple[str, str], tuple[str | None, bool, str | None]]:
    async with get_sessionmaker()() as db:
        return {
            (r.key, r.source): (r.text, r.network, r.given_by)
            for r in await db.scalars(select(AboutText))
        }


async def _rated() -> dict[str, tuple[float | None, bool, str | None]]:
    async with get_sessionmaker()() as db:
        return {
            r.source: (r.rating, r.network, r.given_by)
            for r in await db.scalars(select(AlbumRating))
        }


async def test_this_server_gives_its_own_texts_and_ratings(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, _sid = await _library(app, plex, folder)
    await _own_text(BAND, BAND_PAGE, BAND_TEXT)
    await _own_text(RECORD, RECORD_PAGE, "From the network.", network=True)
    await _own_rating("discogs", 8.4, 120, DISCOGS_PAGE)
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    said = (await _get(away, friends_texts.SUMMARY_PATH)).json()
    assert said["count"] == 2
    bits = base64.b64decode(said["bits"])
    assert metadata.may_hold(bits, said["hashes"], f"wikipedia:{BAND}")
    assert metadata.may_hold(bits, said["hashes"], f"discogs:rating/{OK_COMPUTER}")
    assert not metadata.may_hold(bits, said["hashes"], f"wikipedia:{RECORD}")
    again = (await _get(away, friends_texts.SUMMARY_PATH, f"known={said['version']}")).json()
    assert again == {"version": said["version"], "same": True}

    keys = [f"discogs:rating/{OK_COMPUTER}", f"wikipedia:{BAND}", f"wikipedia:{RECORD}", "x"]
    got = await away.ask("POST", friends_texts.PACK_PATH, {"keys": keys})
    assert got.status_code == 200, got.text
    answer = got.json()
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(answer["signature"]), friends_texts.SIGNS + answer["pack"].encode()
    )
    pack = json.loads(answer["pack"])
    assert pack["from"] == key_id(away.home)
    # Only what it fetched or looked up itself: not the text the network gave.
    assert pack["items"] == [
        [f"discogs:rating/{OK_COMPUTER}", {"rating": 8.4, "votes": 120, "page": DISCOGS_PAGE}],
        [f"wikipedia:{BAND}", _text(BAND_PAGE, BAND_TEXT)],
    ]
    many = {"keys": [f"wikipedia:{BAND}"] * (friends_texts.PAGE + 1)}
    assert (await away.ask("POST", friends_texts.PACK_PATH, many)).status_code == 422

    # Giving turned off for that server: an empty summary, and nothing given.
    kind = await _switch(owner, peer, TEXTS, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    assert (await _get(away, friends_texts.SUMMARY_PATH)).json()["count"] == 0
    assert (await away.ask("POST", friends_texts.PACK_PATH, {"keys": keys})).status_code == 403


async def test_a_paired_servers_texts_and_ratings_come_first_and_are_checked(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    artists = await _artists(sid)
    async with get_sessionmaker()() as db:
        # Portishead has a text of its own: nothing is wanted for it.
        await db.execute(
            text("UPDATE artists SET summary = 'Their own words.' WHERE item_key = :k"),
            {"k": artists["Portishead"]},
        )
        await db.execute(text("UPDATE artists SET summary = NULL WHERE title = 'Radiohead'"))
        await db.execute(text("UPDATE albums SET summary = NULL"))
        await about.set_order(db, [], {"lastfm"})
        await db.commit()

    async def no_lookup(kind: str, mbid: str) -> None:
        pass

    monkeypatch.setattr("humpback.worker.enqueue_about", no_lookup)
    monkeypatch.setattr(texts, "CHECKS", 0)  # (held up against the source further down)
    # What the open network agreed on gives way; what was looked up here doesn't.
    await _own_text(BAND, BAND_PAGE, "What the network agreed on.", network=True)
    await _own_rating("critiquebrainz", 7.9, 30, CB_PAGE)
    away, peer = await _pair(owner, plex)
    friend = Friend(
        away,
        plex,
        {
            f"wikipedia:{BAND}": _text(BAND_PAGE, BAND_TEXT),
            f"wikipedia:{RECORD}": _text(RECORD_PAGE, "Not what the page says.", "7"),
            f"discogs:rating/{OK_COMPUTER}": {"rating": 8.4, "votes": 120, "page": DISCOGS_PAGE},
            f"critiquebrainz:rating/{OK_COMPUTER}": {"rating": 2.0, "votes": 3, "page": CB_PAGE},
            f"wikipedia:{OTHER}": _text("https://en.wikipedia.org/wiki/Portishead", "Theirs."),
            f"lastfm:{BAND}": _text("https://www.last.fm/music/Radiohead/+wiki", "Off here."),
            # A page anywhere but the source's isn't taken.
            f"discogs:{BAND}": _text("https://example.com/radiohead", "Elsewhere.", ""),
        },
        friends_texts,
    )

    # Not taken until an admin says so.
    kind = _kind((await owner.get(URL)).json()["peers"][0], TEXTS)
    assert (kind["take"], kind["give"], kind["held"]) == (False, True, 0)
    await _taken()
    assert friend.summaries == 0

    # Taken: what the library has a use for and the summary may hold, put in as it came.
    await _switch(owner, peer, TEXTS, take=True)
    await _taken()
    (asked,) = friend.asked
    assert sorted(asked) == sorted(
        [
            f"wikipedia:{BAND}",
            f"wikipedia:{RECORD}",
            f"discogs:{BAND}",
            f"discogs:rating/{OK_COMPUTER}",
        ]
    )
    by = friends.giver(peer)
    held = await _texts()
    assert held[(BAND, "wikipedia")] == (BAND_TEXT, True, by)
    assert held[(RECORD, "wikipedia")] == ("Not what the page says.", True, by)
    assert (BAND, "discogs") not in held
    assert await _rated() == {"critiquebrainz": (7.9, False, None), "discogs": (8.4, True, by)}
    kind = _kind((await owner.get(URL)).json()["peers"][0], TEXTS)
    assert (kind["held"], kind["offered"], kind["problem"]) == (3, 7, None)

    # The album shows the rating with the server that gave it.
    async with get_sessionmaker()() as db:
        album = await db.scalar(
            select(Album.item_key).where(Album.library_id == sid, Album.mbid == OK_COMPUTER)
        )
    page = (await owner.get(f"/api/libraries/{mine}/library/albums/{album}")).json()
    seen = {r["source"]: (r["rating"], r["network"], r["friend"]) for r in page["ratings"]}
    assert seen == {"Discogs": (8.4, False, "Away"), "CritiqueBrainz": (7.9, False, None)}

    # Not given on as this server's own; and nothing new, so nothing more is asked for.
    keys = [f"wikipedia:{BAND}", f"discogs:rating/{OK_COMPUTER}"]
    got = await away.ask("POST", friends_texts.PACK_PATH, {"keys": keys})
    assert json.loads(got.json()["pack"])["items"] == []
    await _taken()
    assert len(friend.asked) == 1

    # Held up against the source (not by the open network's check). The band's page is at
    # the same revision and says the same: it counts for Away. The album's says something
    # else: a mismatch. Either way the source's own text is this server's from now on.
    source = {
        "Radiohead": {"text": BAND_TEXT, "url": BAND_PAGE, "revision": "100"},
        "OK Computer": {"text": RECORD_TEXT, "url": RECORD_PAGE, "revision": "7"},
    }

    async def links(http: Any, kind: str, mbid: str) -> dict[str, Any]:
        title = "Radiohead" if mbid == RADIOHEAD else "OK_Computer"
        page = f"https://en.wikipedia.org/wiki/{title}"
        return {"relations": [{"type": "wikipedia", "url": {"resource": page}}]}

    async def lead(http: Any, agent: str, title: str) -> dict[str, Any] | None:
        return source[title]

    monkeypatch.setattr(about, "_links", links)
    monkeypatch.setattr(about, "_lead", lead)
    monkeypatch.setattr(texts, "CHECKS", 3)
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await texts.check(db, http) == (0, [])
        assert await texts.check(db, http, paired=True) == (2, [])
    held = await _texts()
    assert held[(BAND, "wikipedia")] == (BAND_TEXT, False, None)
    assert held[(RECORD, "wikipedia")] == (RECORD_TEXT, False, None)
    kind = _kind((await owner.get(URL)).json()["peers"][0], TEXTS)
    assert (kind["checked"], kind["mismatches"], kind["held"]) == (2, 1, 1)
    async with get_sessionmaker()() as db:
        row = await db.get(PeerExchange, (peer, TEXTS))
        assert row is not None and row.evidence[0]["key"] == f"wikipedia:{RECORD}"

    # Too much of it wrong: nothing more is requested from it, and what it gave is taken out.
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        assert await friends_texts.judge(db, by, "wikipedia:x", "a", "b", now) is None
        assert await friends_texts.judge(db, by, "wikipedia:y", "a", "b", now) == "Away"
        await db.commit()
    kind = _kind((await owner.get(URL)).json()["peers"][0], TEXTS)
    assert kind["stopped_at"] is not None and kind["held"] == 0
    assert kind["problem"] == (
        "3 of the 4 texts held up against the source weren't what the source has. What it "
        "shared is removed, and nothing more is requested from it."
    )
    assert await _rated() == {"critiquebrainz": (7.9, False, None)}
    await _taken()
    assert len(friend.asked) == 1

    # Taken again (a fresh start), then turned off: what it gave goes.
    kind = await _switch(owner, peer, TEXTS, take=True)
    assert kind["stopped_at"] is None
    await _taken()
    assert (await _rated())["discogs"] == (8.4, True, by)
    kind = await _switch(owner, peer, TEXTS, take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert "discogs" not in await _rated()

    # Taken again, then the pairing ends: what it gave goes with it.
    await _switch(owner, peer, TEXTS, take=True)
    await _taken()
    assert (await _rated())["discogs"] == (8.4, True, by)
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert "discogs" not in await _rated()
