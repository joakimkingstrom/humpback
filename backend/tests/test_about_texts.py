"""What's written about an artist or album, where the library has nothing of its own:
Wikipedia's lead section, found through the MusicBrainz ID."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update

from humpback.db import get_sessionmaker
from humpback.db.models import AboutText
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

BAND = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
RELEASE = "b1a9c0e2-1111-4222-8333-444455556666"
GROUP = "c2b0d1f3-7777-4888-9999-aaaabbbbcccc"
LEAD = "Radiohead are an English rock band formed in Abingdon.\n\nA second paragraph."


async def test_about_an_artist_and_an_album(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback import musicbrainz, worker

    monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
    musicbrainz.clear_cache()
    plex.library.items[100]["Guid"] = [{"id": f"mbid://{BAND}"}]
    plex.library.items[200]["Guid"] = [{"id": f"mbid://{RELEASE}"}]
    plex.library.items[101]["summary"] = "Their own words."
    queued: list[tuple[str, str]] = []

    async def enqueue(kind: str, mbid: str) -> None:
        queued.append((kind, mbid))

    monkeypatch.setattr(worker, "enqueue_about", enqueue)
    asked: list[dict[str, str]] = []

    def mb(request: httpx.Request) -> httpx.Response:
        entity, mbid = request.url.path.rsplit("/", 2)[-2:]
        if entity == "release":
            return httpx.Response(200, json={"id": mbid, "release-group": {"id": GROUP}})
        qid = {BAND: "Q44190", GROUP: "Q213710"}[mbid]
        rels = [{"type": "wikidata", "url": {"resource": f"https://www.wikidata.org/wiki/{qid}"}}]
        return httpx.Response(200, json={"id": mbid, "relations": rels})

    def wikidata(request: httpx.Request) -> httpx.Response:
        qid = request.url.params["ids"]
        title = {"Q44190": "Radiohead", "Q213710": "OK Computer"}[qid]
        return httpx.Response(
            200, json={"entities": {qid: {"sitelinks": {"enwiki": {"title": title}}}}}
        )

    def wikipedia(request: httpx.Request) -> httpx.Response:
        asked.append(dict(request.url.params))
        title = request.url.params["titles"]
        page: dict[str, Any] = {"title": title, "missing": True}
        if title == "Radiohead":
            page = {
                "title": title,
                "extract": LEAD,
                "lastrevid": 1234567,
                "fullurl": "https://en.wikipedia.org/wiki/Radiohead",
            }
        return httpx.Response(200, json={"query": {"pages": [page]}})

    plex.router.get(url__startswith="https://musicbrainz.org/ws/2/").mock(side_effect=mb)
    plex.router.get("https://www.wikidata.org/w/api.php").mock(side_effect=wikidata)
    plex.router.get("https://en.wikipedia.org/w/api.php").mock(side_effect=wikipedia)
    plex.router.get("https://critiquebrainz.org/ws/1/review/").mock(
        return_value=httpx.Response(200, json={"reviews": []})
    )

    owner, sid = await owner_with_library(app, plex)
    artist = f"/api/servers/{sid}/library/artists/100"
    album = f"/api/servers/{sid}/library/albums/200"
    # Not looked up yet: the worker is asked to, and the page is told to ask again.
    first = (await owner.get(artist)).json()
    assert (first["summary"], first["about"], first["about_looking"]) == (None, None, True)
    assert queued == [("artist", BAND)]

    await worker.look_up_about.func(kind="artist", mbid=BAND)
    found = (await owner.get(artist)).json()
    assert found["about_looking"] is False
    assert found["about"] == {
        "text": LEAD,
        "source": "Wikipedia",
        "url": "https://en.wikipedia.org/wiki/Radiohead",
        "licence": "CC BY-SA 4.0",
    }
    assert queued == [("artist", BAND)]  # (not due again for a month)
    # The whole lead section as plain text, not the first paragraph.
    assert asked[0]["exintro"] == "1" and asked[0]["explaintext"] == "1"
    async with get_sessionmaker()() as db:
        row = await db.get(AboutText, (f"artist/{BAND}", "wikipedia"))
        assert row is not None and row.revision == "1234567"

    # An album: by its release group. Wikipedia has no page: kept, and not asked again soon.
    assert (await owner.get(album)).json()["about_looking"] is True
    await worker.look_up_about.func(kind="album", mbid=RELEASE)
    none = (await owner.get(album)).json()
    assert (none["about"], none["about_looking"]) == (None, False)
    assert queued == [("artist", BAND), ("album", RELEASE)]

    # One with a text of its own is left alone: nothing is asked.
    own = (await owner.get(f"/api/servers/{sid}/library/artists/101")).json()
    assert (own["summary"], own["about"], own["about_looking"]) == ("Their own words.", None, False)

    # After a month it's asked again; what's held is shown meanwhile.
    async with get_sessionmaker()() as db:
        long_ago = dt.datetime.now(dt.UTC) - dt.timedelta(days=31)
        await db.execute(update(AboutText).values(checked_at=long_ago))
        await db.commit()
    again = (await owner.get(artist)).json()
    assert again["about"]["text"] == LEAD and again["about_looking"] is False
    assert queued[-1] == ("artist", BAND) and len(queued) == 3


async def test_other_sources_and_their_order(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Last.fm (with a key), Discogs and CritiqueBrainz are asked beside Wikipedia; the
    first in the admin's order that has a text is the one shown, and a source that's off
    isn't asked."""
    from humpback import about, musicbrainz, worker
    from humpback.config import get_settings
    from humpback.db.instance import set_lastfm_api_key

    monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
    musicbrainz.clear_cache()
    plex.library.items[100]["Guid"] = [{"id": f"mbid://{BAND}"}]
    plex.library.items[200]["Guid"] = [{"id": f"mbid://{RELEASE}"}]

    async def enqueue(kind: str, mbid: str) -> None:
        pass

    monkeypatch.setattr(worker, "enqueue_about", enqueue)
    asked: list[str] = []

    def mb(request: httpx.Request) -> httpx.Response:
        entity, mbid = request.url.path.rsplit("/", 2)[-2:]
        if entity == "release":
            return httpx.Response(200, json={"id": mbid, "release-group": {"id": GROUP}})
        rels = [{"type": "discogs", "url": {"resource": "https://www.discogs.com/artist/3840"}}]
        return httpx.Response(200, json={"id": mbid, "relations": rels})

    def lastfm(request: httpx.Request) -> httpx.Response:
        asked.append("lastfm " + request.url.params["method"])
        assert request.url.params["api_key"] == "a-key"
        if request.url.params["method"] == "album.getinfo":
            return httpx.Response(200, json={"error": 6, "message": "Album not found"})
        bio = (
            "Radiohead are a band.\n\nMore of it. "
            '<a href="https://www.last.fm/music/Radiohead">Read more on Last.fm</a>. User-'
            "contributed text is available under the Creative Commons By-SA License."
        )
        return httpx.Response(
            200,
            json={
                "artist": {
                    "url": "https://www.last.fm/music/Radiohead",
                    "bio": {"published": "01 Jan 2020, 10:00", "content": bio},
                }
            },
        )

    def discogs(request: httpx.Request) -> httpx.Response:
        asked.append("discogs " + request.url.path)
        profile = "English band from [l=Oxford], with [a=Thom Yorke] ([a123]). [b]Loud[/b]."
        return httpx.Response(200, json={"id": 3840, "profile": profile})

    def critiquebrainz(request: httpx.Request) -> httpx.Response:
        if "review_type" not in request.url.params:  # (asked for the ratings)
            average = {"rating": 4.5, "count": 12}
            return httpx.Response(200, json={"reviews": [], "average_rating": average})
        asked.append("critiquebrainz " + request.url.params["entity_id"])
        review = {
            "id": "11111111-2222-4333-8444-555555555555",
            "text": "A landmark of a record.",
            "rating": 5,
            "last_updated": "2014-07-22T12:00:00+00:00",
            "license": {"id": "CC BY-NC-SA 3.0"},
            "source": "BBC",
        }
        return httpx.Response(200, json={"reviews": [review], "count": 1})

    plex.router.get(url__startswith="https://musicbrainz.org/ws/2/").mock(side_effect=mb)
    plex.router.get("https://ws.audioscrobbler.com/2.0/").mock(side_effect=lastfm)
    plex.router.get("https://api.discogs.com/artists/3840").mock(side_effect=discogs)
    plex.router.get("https://critiquebrainz.org/ws/1/review/").mock(side_effect=critiquebrainz)

    owner, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        await set_lastfm_api_key(db, get_settings(), "a-key")
        await db.commit()
    artist = f"/api/servers/{sid}/library/artists/100"
    album = f"/api/servers/{sid}/library/albums/200"
    await worker.look_up_about.func(kind="artist", mbid=BAND)
    await worker.look_up_about.func(kind="album", mbid=RELEASE)
    assert asked == [
        "lastfm artist.getinfo",
        "discogs /artists/3840",
        "lastfm album.getinfo",
        f"critiquebrainz {GROUP}",
    ]
    # Wikipedia has nothing (no link to it): Last.fm's comes next, without its tail.
    shown = (await owner.get(artist)).json()
    assert shown["about_looking"] is False
    assert shown["about"] == {
        "text": "Radiohead are a band.\n\nMore of it.",
        "source": "Last.fm",
        "url": "https://www.last.fm/music/Radiohead/+wiki",
        "licence": "CC BY-SA",
    }
    review = (await owner.get(album)).json()["about"]
    assert (review["text"], review["source"], review["licence"]) == (
        "A landmark of a record.",
        "CritiqueBrainz",
        "CC BY-NC-SA 3.0",
    )
    assert review["url"] == "https://critiquebrainz.org/review/11111111-2222-4333-8444-555555555555"
    # How its reviewers rate the album, out of ten, with how many did.
    assert (await owner.get(album)).json()["ratings"] == [
        {
            "source": "CritiqueBrainz",
            "rating": 9.0,
            "votes": 12,
            "url": f"https://critiquebrainz.org/release-group/{GROUP}",
        }
    ]

    # The admin puts Discogs first: its profile, without the markup.
    settings = (await owner.get("/api/admin/about-sources")).json()
    assert settings["order"] == ["nfo", "wikipedia", "lastfm", "critiquebrainz", "discogs"]
    assert settings["lastfm_key"] is True
    put = await owner.put(
        "/api/admin/about-sources", json={"order": ["discogs"], "off": []}, headers=CSRF
    )
    assert put.json()["order"][0] == "discogs"
    shown = (await owner.get(artist)).json()["about"]
    assert shown["text"] == "English band from Oxford, with Thom Yorke. Loud."
    assert (shown["source"], shown["licence"]) == ("Discogs", "CC0")

    # Switched off: not shown, and not asked again.
    await owner.put(
        "/api/admin/about-sources",
        json={"order": ["discogs"], "off": ["discogs", "lastfm"]},
        headers=CSRF,
    )
    assert (await owner.get(artist)).json()["about"] is None
    async with get_sessionmaker()() as db:
        assert await about.asked(db, "artist") == ["wikipedia"]
