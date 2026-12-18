"""Music news: an admin switches it on and picks feeds; the server fetches them (unchanged
ones cost nothing); stories about artists in your library come first and are marked; your
own feeds are yours alone; pictures come through the app."""

from __future__ import annotations

import datetime as dt
import io
from email.utils import format_datetime

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

from humpback import news
from humpback.artwork import fetch as fetch_mod
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library, signed_in

pytestmark = pytest.mark.db

GUARDIAN = "https://www.theguardian.com/music/rss"
MINE = "https://blog.example.com/feed.xml"


def rss(*items: tuple[str, str, str | None]) -> bytes:
    """A feed of these stories, published a day ago a minute apart: recent enough to be kept
    (news.KEEP), whenever the test runs."""
    yesterday = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0) - dt.timedelta(days=1)
    body = "".join(
        f"<item><title>{t}</title><link>{link}</link><guid>{link}</guid>"
        f"<pubDate>{format_datetime(yesterday + dt.timedelta(minutes=i), usegmt=True)}</pubDate>"
        + (f'<media:content url="{pic}" medium="image"/>' if pic else "")
        + "</item>"
        for i, (t, link, pic) in enumerate(items)
    )
    return (
        '<?xml version="1.0"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
        f"<channel><title>Music | The Guardian</title>{body}</channel></rss>"
    ).encode()


async def test_news(app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    asked: list[httpx.Request] = []

    def guardian(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(
            200,
            headers={"etag": '"v1"', "content-type": "application/rss+xml"},
            content=rss(
                ("A new festival is announced", "https://www.theguardian.com/a", None),
                (
                    "Radiohead's new album is out",
                    "https://www.theguardian.com/b",
                    "https://i.guim.co.uk/b.jpg",
                ),
                ("Somebody else tours", "https://www.theguardian.com/c", None),
            ),
        )

    picture = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(picture, "JPEG")
    plex.router.get(GUARDIAN).mock(side_effect=guardian)
    plex.router.get("https://i.guim.co.uk/b.jpg").mock(
        return_value=httpx.Response(
            200, content=picture.getvalue(), headers={"content-type": "image/jpeg"}
        )
    )
    plex.router.get(MINE).mock(
        return_value=httpx.Response(
            200, content=rss(("Portishead live", "https://blog.example.com/p", None))
        )
    )

    owner, sid = await owner_with_own_library(app)
    # Off to begin with: nothing fetched, nothing shown.
    assert (await owner.get("/api/news", params={"library_id": sid})).json() == {
        "enabled": False,
        "stories": [],
    }
    admin = (await owner.get("/api/news/admin")).json()
    assert admin["enabled"] is False and admin["feeds"][0]["suggested"] == "guardian"
    await owner.put("/api/news/admin", json={"enabled": True}, headers=CSRF)
    await owner.put("/api/news/admin/suggested/guardian", json={"enabled": True}, headers=CSRF)

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await news.refresh(db, http) == 3
        assert await news.refresh(db, http) == 0  # (unchanged: a 304)
    assert asked[-1].headers["if-none-match"] == '"v1"'

    got = (await owner.get("/api/news", params={"library_id": sid})).json()
    assert got["enabled"] is True
    first = got["stories"][0]
    assert first["title"] == "Radiohead's new album is out"
    assert [a["name"] for a in first["artists"]] == ["Radiohead"]
    assert first["site"] == "The Guardian (Music)" and first["picture"] is True
    assert len(got["stories"]) == 3
    only = (await owner.get("/api/news", params={"library_id": sid, "about": "artists"})).json()
    assert [s["title"] for s in only["stories"]] == ["Radiohead's new album is out"]
    # No news about an artist (a story's cross): stories naming them are gone, until undone.
    await owner.put(
        "/api/auth/me/preferences", json={"news_no_artists": ["radiohead"]}, headers=CSRF
    )
    fewer = (await owner.get("/api/news", params={"library_id": sid})).json()["stories"]
    assert len(fewer) == 2 and all("Radiohead" not in s["title"] for s in fewer)
    only = (await owner.get("/api/news", params={"library_id": sid, "about": "artists"})).json()
    assert only["stories"] == []
    await owner.put("/api/auth/me/preferences", json={"news_no_artists": []}, headers=CSRF)
    # A source left out (a news widget's cog): none of its stories, until it's back.
    got_sources = (await owner.get("/api/news/sources")).json()
    assert [(f["name"], f["yours"], f["left_out"]) for f in got_sources] == [
        ("The Guardian (Music)", False, False)
    ]
    guardian_id = got_sources[0]["id"]
    put = await owner.put(
        "/api/auth/me/preferences", json={"news_left_out": [guardian_id]}, headers=CSRF
    )
    assert put.status_code == 200, put.text
    assert (await owner.get("/api/news", params={"library_id": sid})).json()["stories"] == []
    assert (await owner.get("/api/news/sources")).json()[0]["left_out"] is True
    await owner.put("/api/auth/me/preferences", json={"news_left_out": []}, headers=CSRF)
    pic = await owner.get(f"/api/news/stories/{first['id']}/picture")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/jpeg"

    # Your own feed: yours alone.
    added = await owner.post("/api/news/feeds", json={"url": MINE}, headers=CSRF)
    assert added.status_code == 201, added.text
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await news.refresh(db, http)
    titles = [
        s["title"]
        for s in (await owner.get("/api/news", params={"library_id": sid})).json()["stories"]
    ]
    assert "Portishead live" in titles
    assert [f["url"] for f in (await owner.get("/api/news/mine")).json()["feeds"]] == [MINE]
    friend = await signed_in(app, "friend", admin=owner)
    refused = await friend.post(
        "/api/news/feeds", json={"url": MINE, "everyone": True}, headers=CSRF
    )
    assert refused.status_code == 403
    # Not a feed: said so.
    plex.router.get("https://blog.example.com/page").mock(
        return_value=httpx.Response(200, content=b"<html></html>")
    )
    bad = await owner.post(
        "/api/news/feeds", json={"url": "https://blog.example.com/page"}, headers=CSRF
    )
    assert bad.status_code == 422
