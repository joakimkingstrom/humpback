"""What's written about artists and albums over the open network: taken where servers
with standing give the very same text, and held up against the source
(humpback.federation.texts)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text, update

from humpback import about
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import AboutText, NetworkText, OpenServer
from humpback.federation import open_network, signing, standing, texts
from tests.fakes import CSRF, FakePlex
from tests.test_federation import _public
from tests.test_open_analysis import _stands
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_said import OK_COMPUTER, PORTISHEAD, RADIOHEAD, _artists

pytestmark = pytest.mark.db

URL = "/api/federation/texts"
WIKI = "wikipedia"
BAND, RECORD, OTHER = f"artist/{RADIOHEAD}", f"album/{OK_COMPUTER}", f"artist/{PORTISHEAD}"
BAND_PAGE = "https://en.wikipedia.org/wiki/Radiohead"
RECORD_PAGE = "https://en.wikipedia.org/wiki/OK_Computer"
BAND_TEXT = "Radiohead are an English rock band formed in Abingdon.\n\nMore about them."
RECORD_TEXT = "OK Computer is the third studio album by Radiohead."


async def _takes(others: tuple[Other, ...], me: Any) -> int:
    """Each server asked as after a meeting, until there's nothing more to ask it."""
    rng = random.Random(1)  # noqa: S311
    put = 0
    async with _net(*others) as http:
        for _ in range(4):
            for other in others:
                async with get_sessionmaker()() as db:
                    row = await db.get(OpenServer, other.id)
                    assert row is not None
                    put += await texts.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
    return put


async def _held(key: str) -> AboutText | None:
    async with get_sessionmaker()() as db:
        return await db.get(AboutText, (key, WIKI))


async def _server(other: Other) -> OpenServer:
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, other.id)
        assert row is not None
        return row


async def test_texts_several_servers_give_alike_are_taken_and_checked(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    artists = await _artists(sid)
    await _on()
    me = await _me()
    async with get_sessionmaker()() as db:
        # Portishead has a text of its own: nothing is wanted for it.
        await db.execute(
            text("UPDATE artists SET summary = 'Their own words.' WHERE item_key = :k"),
            {"k": artists["Portishead"]},
        )
        await db.execute(text("UPDATE artists SET summary = NULL WHERE title = 'Radiohead'"))
        await db.execute(text("UPDATE albums SET summary = NULL"))
        await db.commit()

    one, two, three, new = Other("One"), Other("Two"), Other("Three"), Other("New")
    alike = {(BAND, WIKI): ("100", BAND_PAGE, BAND_TEXT), (OTHER, WIKI): ("1", BAND_PAGE, "x")}
    # Of the album, one revision in two versions: somebody is wrong, so nothing is agreed.
    one.writes = alike | {(RECORD, WIKI): ("7", RECORD_PAGE, "Something else entirely.")}
    two.writes = alike | {(RECORD, WIKI): ("7", RECORD_PAGE, "Something else entirely.")}
    three.writes = alike | {(RECORD, WIKI): ("7", RECORD_PAGE, "A third thing.")}
    # A server with no standing isn't asked, whatever it lists.
    new.writes = {(BAND, WIKI): ("100", BAND_PAGE, "Nonsense.")}
    others = (one, two, three, new)
    nets = {o.address: f"10.{n}.0.0/16" for n, o in enumerate(others)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    async with get_sessionmaker()() as db, _net(*others) as http:
        for other in others:
            await open_network.add(db, http, me, other.address)
        await db.commit()
    for other in (one, two, three):
        await _stands(other)

    # Two networks giving it isn't enough: the lists are kept, no text is asked for.
    nets[three.address] = nets[one.address]
    assert await _takes(others, me) == 0
    assert new.texts_asked == []
    assert all(isinstance(asked, int) for asked in one.texts_asked)  # (buckets only)
    async with get_sessionmaker()() as db:
        listed = {(row.key, row.server) for row in await db.scalars(select(NetworkText))}
    # Only what this library has a use for: not Portishead's.
    assert {key for key, _ in listed} == {BAND, RECORD} and len(listed) == 6
    assert await _held(BAND) is None

    # Three networks: the text is asked for by key, of a server that lists it, and put in.
    nets[three.address] = "10.9.0.0/16"
    assert await _takes(others, me) == 1
    wants = [a for o in (one, two, three) for a in o.texts_asked if not isinstance(a, int)]
    assert wants == [[(BAND, WIKI)]]
    held = await _held(BAND)
    assert held is not None and held.network and held.text == BAND_TEXT
    assert (held.revision, held.url, held.licence) == ("100", BAND_PAGE, "CC BY-SA 4.0")
    assert await _held(RECORD) is None

    # The artist page shows it, with where it's from; nothing is looked up for it.
    async def no_lookup(kind: str, mbid: str) -> None:
        raise AssertionError((kind, mbid))

    monkeypatch.setattr("humpback.worker.enqueue_about", no_lookup)
    async with get_sessionmaker()() as db:  # (only Wikipedia is asked in this test)
        await about.set_order(db, [], {"lastfm", "discogs", "critiquebrainz"})
        await db.commit()
    page = (await owner.get(f"/api/libraries/{mine}/library/artists/{artists['Radiohead']}")).json()
    assert page["about"]["text"] == BAND_TEXT and page["about"]["source"] == "Wikipedia"
    seen = (await owner.get(URL)).json()
    assert (seen["taken"], seen["listed"], seen["given"], seen["needed"]) == (1, 2, 0, 3)

    # A text that isn't what was agreed on is left out (the hash is of the page and the text).
    async with get_sessionmaker()() as db:
        await db.execute(update(AboutText).values(sha256="0" * 64, text="An older text."))
        await db.commit()
    for other in (one, two, three):
        assert other.writes is not None
        other.writes[(BAND, WIKI)] = ("100", "https://en.wikipedia.org/wiki/Elsewhere", BAND_TEXT)
    assert await _takes(others, me) == 0
    for other in (one, two, three):
        assert other.writes is not None
        other.writes[(BAND, WIKI)] = ("100", BAND_PAGE, BAND_TEXT)
    assert await _takes(others, me) == 1

    # Held up against the source. The page is at the same revision and says the same: it
    # counts for the three, and the source's answer is this server's own from now on.
    source: dict[str, dict[str, Any] | None] = {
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
    before = (await _server(one)).checked
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await texts.check(db, http) == (1, [])
    held = await _held(BAND)
    assert held is not None and not held.network and held.text == BAND_TEXT
    for other in (one, two, three):
        row = await _server(other)
        assert (row.checked, row.mismatches) == (before + 1, 0)
    async with get_sessionmaker()() as db:
        assert {r.key for r in await db.scalars(select(NetworkText))} == {RECORD}

    # Its own now: given to a server that asks, first listed by the bucket, then by key.
    said_ = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask(**asks: Any) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), **asks}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=texts.PATH, body=body,
            to=said_["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            texts.PATH, content=body, headers={**headers, "content-type": "application/json"}
        )

    listed_ = (await ask(bucket=texts.bucket(BAND))).json()["items"]
    assert listed_ == [
        [BAND, WIKI, "en", "100", texts.digest(BAND_PAGE, BAND_TEXT), len(BAND_TEXT)]
    ]
    given = (await ask(want=[[BAND, WIKI], [RECORD, WIKI]])).json()["texts"]
    assert given == [[BAND, WIKI, "100", BAND_PAGE, BAND_TEXT, "CC BY-SA 4.0"]]
    assert (await ask()).status_code == 400
    assert (await owner.get(URL)).json()["given"] == 1

    # All three give the same wrong text of the album: taken, since they agree...
    for other in (one, two, three):
        assert other.writes is not None
        other.writes[(RECORD, WIKI)] = ("7", RECORD_PAGE, "Something else entirely.")
    async with get_sessionmaker()() as db:
        await db.execute(update(OpenServer).values(asked={}))
        await db.commit()
    assert await _takes(others, me) == 1
    held = await _held(RECORD)
    assert held is not None and held.network and held.text == "Something else entirely."
    # ...and found out when the source is asked: a mismatch against each, and the
    # source's own text in its place.
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await texts.check(db, http) == (1, [])
    held = await _held(RECORD)
    assert held is not None and not held.network and held.text == RECORD_TEXT
    for other in (one, two, three):
        row = await _server(other)
        assert (row.checked, row.mismatches) == (before + 2, 1)
        assert row.evidence[0]["key"] == f"wikipedia:{RECORD}"

    # Turned off: nothing is given, nothing more taken.
    put = await owner.put(URL, json={"give": False, "take": False}, headers=CSRF)
    assert put.status_code == 200 and (put.json()["give"], put.json()["take"]) == (False, False)
    assert (await ask(bucket=1)).status_code == 404


async def test_texts_from_more_sources(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discogs (no revision), CritiqueBrainz (the review's own licence) and Last.fm (taken
    even without a key here, since then the network is the only way to have it)."""
    owner, _mine, _sid = await _library(app, plex, folder)
    await _on()
    me = await _me()
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE artists SET summary = NULL"))
        await db.execute(text("UPDATE albums SET summary = NULL"))
        await db.commit()
    dg, cb, fm = about.DISCOGS, about.CRITIQUEBRAINZ, about.LASTFM
    profile = "https://www.discogs.com/artist/3840"
    review = "https://critiquebrainz.org/review/11111111-2222-4333-8444-555555555555"
    wiki_fm = "https://www.last.fm/music/Radiohead/OK+Computer/+wiki"
    one, two, three = Other("One"), Other("Two"), Other("Three")
    alike = {
        (BAND, dg): ("", profile, "English rock band.", "CC0"),
        (RECORD, cb): ("2024-01-02", review, "A fine record.", "CC BY-SA 3.0"),
        (RECORD, fm): ("01 Jan 2010", wiki_fm, "Their third album.", "CC BY-SA"),
        # A page somewhere else entirely is never taken, nor a licence that isn't one.
        (OTHER, dg): ("", "https://example.com/x", "Elsewhere.", "CC0"),
    }
    one.writes = dict(alike)
    two.writes = dict(alike)
    three.writes = alike | {(BAND, dg): ("", profile, "An older profile.", "CC0")}
    one.writes[(RECORD, cb)] = ("2024-01-02", review, "A fine record.", "All rights reserved")
    two.writes[(RECORD, cb)] = ("2024-01-02", review, "A fine record.", "All rights reserved")
    others = (one, two, three)
    nets = {o.address: f"10.{n}.0.0/16" for n, o in enumerate(others)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    async with get_sessionmaker()() as db, _net(*others) as http:
        for other in others:
            await open_network.add(db, http, me, other.address)
        await db.commit()
    for other in others:
        await _stands(other)

    # Discogs: two networks give one text, one another, and there's no revision to tell
    # which is newer. Three don't agree, so nothing; a fourth network makes it.
    four = Other("Four")
    four.writes = dict(alike)
    nets[four.address] = "10.8.0.0/16"
    async with get_sessionmaker()() as db, _net(four) as http:
        await open_network.add(db, http, me, four.address)
        await db.commit()
    await _stands(four)
    await _takes((one, two, three, four), me)

    async def held(key: str, source: str) -> AboutText | None:
        async with get_sessionmaker()() as db:
            return await db.get(AboutText, (key, source))

    band = await held(BAND, dg)
    assert band is not None and band.network and band.text == "English rock band."
    assert (band.revision, band.url, band.licence) == (None, profile, "CC0")
    lastfm = await held(RECORD, fm)
    assert lastfm is not None and (lastfm.revision, lastfm.licence) == ("01 Jan 2010", "CC BY-SA")
    # CritiqueBrainz: two servers give it with no licence it could be shown under, so it
    # is taken from one that gives the review's own.
    record = await held(RECORD, cb)
    assert record is not None and record.licence == "CC BY-SA 3.0"
    assert await held(OTHER, dg) is None

    # A source switched off here isn't wanted at all.
    put = await owner.put(
        "/api/admin/about-sources", json={"order": [], "off": ["discogs"]}, headers=CSRF
    )
    assert put.status_code == 200
    async with get_sessionmaker()() as db:
        own = await texts.own_library.find(db)
        assert own is not None
        assert not any(source == dg for _, source in await texts.wanted(db, own))
