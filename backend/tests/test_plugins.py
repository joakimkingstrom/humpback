"""Plugins: described sources. A manifest is checked whole when it's added, its answers are
mapped and checked field by field, and its gigs, album ratings, lyrics and texts go where the
built-in sources' do. Nothing of it goes to other servers."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import about, album_ratings
from humpback.artwork import fetch as fetch_mod
from humpback.db import get_sessionmaker
from humpback.db.models import AboutText, AlbumRating, LiveShow, Notification, Plugin
from humpback.plugins import kinds, paths
from humpback.plugins.manifest import ManifestError, read
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_files, signed_in
from tests.test_files import music  # noqa: F401 - the music folder fixture
from tests.test_live import RADIOHEAD_MBID, STOCKHOLM, owner_listening, refresh

OK_COMPUTER = "b1392450-e666-3926-a536-22c65f834433"

GIGS: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-gigs",
    "name": "Example Gigs",
    "version": "1.0.0",
    "author": "Someone",
    "about": "Gigs from Example.",
    "homepage": "https://example-gigs.com",
    "kind": "gigs",
    "hosts": ["api.example-gigs.com"],
    "key": {"label": "API key", "where": "https://example-gigs.com/developers"},
    "ask": {
        "url": "https://api.example-gigs.com/v1/events?artist={artist.name}&mbid={artist.mbid}"
        "&from={date.from}",
        "headers": {"X-Key": "{key}"},
        "by": "artist",
        "most_per_day": 100,
    },
    "answer": {
        "items": "$.events[*]",
        "fields": {
            "title": "$.name",
            "starts": "$.date",
            "venue": "$.venue.name",
            "city": "$.venue.city",
            "latitude": "$.venue.lat",
            "longitude": "$.venue.lon",
            "link": "$.url",
            "performers": "$.acts[*].name",
        },
    },
    "attribution": "Gigs from Example",
}

RATINGS: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-ratings",
    "name": "Example Ratings",
    "version": "0.1",
    "author": "Someone",
    "kind": "album_rating",
    "hosts": ["ratings.example.org"],
    "ask": {"url": "https://ratings.example.org/album/{album.mbid}", "by": "album"},
    "answer": {
        "fields": {"rating": "$.score", "votes": "$.reviews", "link": "$.page"},
        "out_of": 100,
    },
    "attribution": "Ratings from Example",
}


LYRICS: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-lyrics",
    "name": "Example Lyrics",
    "version": "1.0",
    "author": "Someone",
    "kind": "lyrics",
    "hosts": ["lyrics.example.net"],
    "ask": {
        "url": "https://lyrics.example.net/find?artist={artist.name}&title={track.title}"
        "&seconds={track.duration_s}",
        "by": "track",
    },
    "answer": {"fields": {"synced": "$.lrc", "plain": "$.text", "instrumental": "$.none"}},
    "attribution": "Lyrics from Example",
}

TEXTS: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-bios",
    "name": "Example Bios",
    "version": "1.0",
    "author": "Someone",
    "kind": "text",
    "hosts": ["bios.example.net"],
    "ask": {"url": "https://bios.example.net/artist/{artist.mbid}", "by": "artist"},
    "answer": {"fields": {"text": "$.bio", "link": "$.page", "licence": "$.licence"}},
    "attribution": "Biography from Example",
}

NEWS: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-news",
    "name": "Example News",
    "version": "1.0",
    "author": "Someone",
    "kind": "news",
    "hosts": ["news.example.net"],
    "ask": {"url": "https://news.example.net/music?since={date.from}", "by": "all"},
    "answer": {
        "items": "$.stories[*]",
        "fields": {
            "title": "$.headline",
            "link": "$.url",
            "published": "$.at",
            "summary": "$.standfirst",
            "id": "$.id",
        },
    },
    "attribution": "News from Example",
}


PICTURES: dict[str, Any] = {
    "humpback_plugin": 1,
    "id": "example-covers",
    "name": "Example Covers",
    "version": "1.0",
    "author": "Someone",
    "kind": "picture",
    "hosts": ["covers.example.net", "img.example.net"],
    "ask": {"url": "https://covers.example.net/album/{album.mbid}", "by": "album"},
    "answer": {
        "pictures": "cover",
        "items": ["$.best", "$.more[*]"],
        "fields": {"url": "$.image", "thumb": "$.small", "width": "$.w", "height": "$.h"},
    },
    "attribution": "Covers from Example",
}


def _file(manifest: dict[str, Any], **changes: Any) -> str:
    return json.dumps({**manifest, **changes})


def test_a_plugin_that_makes_sense_is_read_and_pinned() -> None:
    found, sha = read(_file(GIGS))
    assert found.source == "plugin:example-gigs" and found.ask.by == "artist"
    assert len(sha) == 64


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"ask": {**GIGS["ask"], "url": "http://api.example-gigs.com/x"}}, "https://"),
        ({"ask": {**GIGS["ask"], "url": "https://elsewhere.com/x"}}, "one of hosts"),
        ({"ask": {**GIGS["ask"], "url": "https://api.example-gigs.com/{album.title}"}}, "{album"),
        ({"ask": {**GIGS["ask"], "by": "album"}}, "can't ask by"),
        ({"key": None}, "{key} can't be used"),
        ({"answer": {"items": "$.events[*]", "fields": {"title": "$.name"}}}, '"starts" is needed'),
        ({"answer": {**GIGS["answer"], "items": "events"}}, "should start with $"),
        ({"answer": {**GIGS["answer"], "fields": {"nope": "$.x"}}}, "isn't a field"),
        ({"hosts": ["API.example.com"]}, "isn't a host name"),
        ({"ask": {**GIGS["ask"], "headers": {"Cookie": "x={key}"}}}, "can't be set"),
        ({"surprise": True}, "Extra inputs"),
    ],
)
def test_a_plugin_that_doesnt_make_sense_says_why(change: dict[str, Any], said: str) -> None:
    with pytest.raises(ManifestError) as caught:
        read(_file(GIGS, **change))
    assert said in str(caught.value)


def test_not_a_plugin_at_all() -> None:
    for text, said in (("[]", "one JSON object"), ("{", "isn't JSON"), ("{}", "this format")):
        with pytest.raises(ManifestError, match=said):
            read(text)


def test_paths_find_values_and_nothing_else() -> None:
    data = {"a": {"b": [{"c": 1}, {"c": 2}], "d-e": "x"}, "list": [1, 2, 3]}
    assert paths.find(data, "$.a.b[*].c") == [1, 2]
    assert paths.first(data, "$.a['d-e']") == "x"
    assert paths.first(data, "$.list[-1]") == 3
    assert paths.find(data, "$.a.nothing.here") == []
    assert paths.first(data, "$.list[9]") is None
    assert paths.problem("$..a") is not None  # (no recursion)
    assert paths.problem("$.a[?(@.c)]") is not None  # (no filters)


def test_fields_are_checked_as_they_come() -> None:
    manifest, _ = read(_file(GIGS))
    answer = {
        "events": [
            {
                "name": "  Radiohead\tlive ",
                "date": "2027-03-01T20:00:00Z",
                "url": "javascript:alert(1)",
                "venue": {"name": "Avicii Arena", "lat": "59.29", "lon": 18.08},
                "acts": [{"name": "Radiohead"}, {"name": "Support"}],
            },
            {"name": "No date"},
            {"name": "Bad date", "date": "soon"},
        ]
    }
    found = kinds.results(manifest, answer)
    assert len(found) == 1
    gig = found[0]
    assert gig["title"] == "Radiohead live"
    assert gig["starts"] == (dt.date(2027, 3, 1), "20:00")
    assert "link" not in gig  # (only http and https)
    assert gig["latitude"] == 59.29 and gig["performers"] == ["Radiohead", "Support"]


def test_lyrics_and_texts_keep_their_lines_and_never_html() -> None:
    lyrics, _ = read(_file(LYRICS))
    [found] = kinds.results(lyrics, {"text": "Rain down\r\n\r\n\r\nCome on\x07 rain  "})
    assert found["plain"] == "Rain down\n\nCome on  rain"
    assert kinds.results(lyrics, {"text": "Rain<br>down"}) == [{}]  # (refused, not cleaned)
    with pytest.raises(ManifestError, match='"synced" or "plain" is needed'):
        read(_file(LYRICS, answer={"fields": {"instrumental": "$.none"}}))
    with pytest.raises(ManifestError, match="can't ask by"):
        read(_file(LYRICS, ask={**LYRICS["ask"], "by": "album"}))
    with pytest.raises(ManifestError, match="can't be used here"):
        read(_file(TEXTS, ask={"url": "https://bios.example.net/{track.title}", "by": "artist"}))


@pytest.mark.parametrize(
    ("answer", "by", "said"),
    [
        ({**PICTURES["answer"], "pictures": None}, "album", "answer.pictures is needed"),
        (PICTURES["answer"], "artist", 'asks by "album"'),
        ({**PICTURES["answer"], "pictures": "logo"}, "album", 'asks by "artist"'),
        ({**PICTURES["answer"], "items": [f"$.a{i}" for i in range(11)]}, "album", "one to ten"),
        ({**PICTURES["answer"], "items": []}, "album", "one to ten"),
    ],
)
def test_a_picture_plugin_says_what_its_pictures_are(
    answer: dict[str, Any], by: str, said: str
) -> None:
    ask = {**PICTURES["ask"], "by": by}
    if by == "artist":
        ask["url"] = "https://covers.example.net/artist/{artist.mbid}"
    with pytest.raises(ManifestError, match=said):
        read(_file(PICTURES, ask=ask, answer=answer))
    with pytest.raises(ManifestError, match="only for picture plugins"):
        read(_file(TEXTS, answer={**TEXTS["answer"], "pictures": "cover"}))


def test_a_picture_is_only_one_on_the_plugins_hosts() -> None:
    """Several places for the results, each found in turn; a picture elsewhere (or not over
    https) is left out, and so is a small one elsewhere."""
    manifest, _ = read(_file(PICTURES))
    found = kinds.results(
        manifest,
        {
            "best": {"image": "https://img.example.net/1.jpg", "w": 1200, "h": "1200"},
            "more": [
                {"image": "https://img.example.net/2.jpg", "small": "https://cdn.other.com/2.jpg"},
                {"image": "https://cdn.other.com/3.jpg"},
                {"image": "http://img.example.net/4.jpg"},
                {"image": "https://img.example.net:8443/5.jpg"},
                {"image": "https://img.example.net/6.jpg", "small": "https://img.example.net/6s"},
            ],
        },
    )
    assert found == [
        {"url": "https://img.example.net/1.jpg", "width": 1200.0, "height": 1200.0},
        {"url": "https://img.example.net/2.jpg"},
        {"url": "https://img.example.net/6.jpg", "thumb": "https://img.example.net/6s"},
    ]


def test_news_times_are_moments_and_news_needs_its_list() -> None:
    at = dt.datetime(2026, 12, 24, 9, 30, tzinfo=dt.UTC)
    for value in (
        "2026-12-24T09:30:00Z",
        "2026-12-24T10:30:00+01:00",
        "Thu, 24 Dec 2026 09:30:00 GMT",
    ):
        assert kinds.CHECKS["datetime"](value) == at
    assert kinds.CHECKS["datetime"](int(at.timestamp() * 1000)) == at
    assert kinds.CHECKS["datetime"]("2026-12-24T09:30") == at  # (no zone: UTC)
    assert kinds.CHECKS["datetime"]("soon") is None
    with pytest.raises(ManifestError, match=r"answer\.items is needed"):
        read(_file(NEWS, answer={"fields": NEWS["answer"]["fields"]}))
    with pytest.raises(ManifestError, match="can't be used here"):
        read(_file(NEWS, ask={"url": "https://news.example.net/{artist.name}", "by": "all"}))


@pytest.fixture
def public_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(host: str) -> list[str]:
        return ["127.0.0.1"] if host == "inside.example.com" else ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)


@pytest.mark.db
async def test_only_admins_add_plugins_and_one_with_a_key_needs_it_first(app: FastAPI) -> None:
    owner = await signed_in(app)
    friend = await signed_in(app, "friend", admin=owner)
    refused = await friend.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    assert refused.status_code == 403
    added = await owner.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    assert added.status_code == 201, added.text
    assert added.json()["on"] is False and added.json()["origin"] == "file"
    again = await owner.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    assert again.status_code == 422 and "added already" in again.json()["detail"]
    bad = await owner.post(
        "/api/admin/plugins/file", json={"text": _file(GIGS, kind="lyrics")}, headers=CSRF
    )
    assert bad.status_code == 422

    on = await owner.put("/api/admin/plugins/example-gigs", json={"on": True}, headers=CSRF)
    assert on.status_code == 409 and "API key" in on.json()["detail"]
    on = await owner.put(
        "/api/admin/plugins/example-gigs", json={"key": "secret", "on": True}, headers=CSRF
    )
    assert on.status_code == 200 and on.json()["has_key"] and on.json()["on"]
    async with get_sessionmaker()() as db:
        row = await db.get(Plugin, "example-gigs")
        assert row is not None and row.key_enc and "secret" not in row.key_enc
    # Everyone sees which are on, to name what they found.
    seen = (await friend.get("/api/about/plugins")).json()
    assert [(p["source"], p["attribution"]) for p in seen] == [
        ("plugin:example-gigs", "Gigs from Example")
    ]


@pytest.mark.db
async def test_a_plugins_gigs_are_kept_beside_the_others(
    app: FastAPI, plex: FakePlex, public_hosts: None
) -> None:
    asked: list[httpx.Request] = []

    def events(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.params["artist"] != "Radiohead":
            return httpx.Response(200, json={"events": []})
        day = (dt.date.today() + dt.timedelta(days=40)).isoformat()
        far = (dt.date.today() + dt.timedelta(days=50)).isoformat()
        return httpx.Response(200, json={"events": [
            {"name": "Radiohead at Avicii Arena", "date": f"{day}T20:00",
             "venue": {"name": "Avicii Arena", "city": "Stockholm", "lat": 59.29, "lon": 18.08},
             "url": "https://example-gigs.com/e/1"},
            {"name": "Radiohead in Sydney", "date": far,
             "venue": {"name": "Arena", "city": "Sydney", "lat": -33.8, "lon": 151.2}},
            {"name": "Radiohead somewhere", "date": far, "venue": {"name": "Unknown"}},
        ]})  # fmt: skip

    plex.router.get("https://api.example-gigs.com/v1/events").mock(side_effect=events)
    owner, user_id = await owner_listening(app, plex)
    await owner.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    await owner.put(
        "/api/admin/plugins/example-gigs", json={"key": "secret", "on": True}, headers=CSRF
    )
    await owner.put("/api/live/settings", json={**STOCKHOLM, "top_percent": 100}, headers=CSRF)

    result = await refresh(user_id)
    assert result.complete, result.error
    assert {r.url.params["artist"] for r in asked} == {"Radiohead", "Portishead"}
    radiohead = next(r for r in asked if r.url.params["artist"] == "Radiohead")
    assert radiohead.url.params["mbid"] == RADIOHEAD_MBID
    assert radiohead.headers["x-key"] == "secret"
    shows = (await owner.get("/api/live/shows")).json()["shows"]
    # Far away, or with no saying how far: left out.
    assert [(s["name"], s["sources"], s["start_time"]) for s in shows] == [
        ("Radiohead at Avicii Arena", ["plugin:example-gigs"], "20:00")
    ]
    # And it isn't passed on.
    async with get_sessionmaker()() as db:
        show = await db.scalar(select(LiveShow).where(LiveShow.source == "plugin:example-gigs"))
        assert show is not None
    shared = await owner.put(
        "/api/live/shared", json={"ids": [shows[0]["id"]], "shared": True}, headers=CSRF
    )
    assert shared.status_code == 409
    assert (
        shared.json()["detail"] == "Gigs from plugins stay on this server: they aren't passed on."
    )


@pytest.mark.db
async def test_a_plugin_that_stops_answering_is_told_of_once(
    app: FastAPI, plex: FakePlex, public_hosts: None
) -> None:
    plex.router.get("https://api.example-gigs.com/v1/events").mock(return_value=httpx.Response(500))
    owner, user_id = await owner_listening(app, plex)
    await owner.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    await owner.put(
        "/api/admin/plugins/example-gigs", json={"key": "secret", "on": True}, headers=CSRF
    )
    await owner.put("/api/live/settings", json={**STOCKHOLM, "top_percent": 100}, headers=CSRF)
    result = await refresh(user_id)
    assert not result.complete
    listed = (await owner.get("/api/admin/plugins")).json()
    assert listed[0]["error"] == "Example Gigs answered 500."
    async with get_sessionmaker()() as db:
        told = list(
            await db.scalars(
                select(Notification).where(Notification.key == "stuck:plugin:example-gigs")
            )
        )
        assert len(told) == 1 and told[0].resolved_at is None
    # Switched off: nothing more to tell.
    await owner.put("/api/admin/plugins/example-gigs", json={"on": False}, headers=CSRF)
    async with get_sessionmaker()() as db:
        told = list(
            await db.scalars(
                select(Notification).where(Notification.key == "stuck:plugin:example-gigs")
            )
        )
        assert told[0].resolved_at is not None


@pytest.mark.db
async def test_a_plugins_album_rating_shows_while_its_on(
    app: FastAPI, plex: FakePlex, public_hosts: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await signed_in(app)
    plex.router.get(f"https://ratings.example.org/album/{OK_COMPUTER}").mock(
        return_value=httpx.Response(
            200, json={"score": 87, "reviews": 31, "page": "https://ratings.example.org/okc"}
        )
    )

    async def links(_: Any, kind: str, mbid: str) -> dict[str, Any]:
        return {"id": OK_COMPUTER, "title": "OK Computer"}

    monkeypatch.setattr(about, "_links", links)
    await owner.post("/api/admin/plugins/file", json={"text": _file(RATINGS)}, headers=CSRF)
    await owner.put("/api/admin/plugins/example-ratings", json={"on": True}, headers=CSRF)
    async with get_sessionmaker()() as db:
        # (The built-in sources off: only the plugin is asked.)
        await about.set_order(db, [], set(about.ASKED))
        await db.commit()
        async with httpx.AsyncClient() as http:
            assert await album_ratings.look_up(db, http, OK_COMPUTER) == 1
        held = await album_ratings.held(db, OK_COMPUTER)
        assert [(r.source, r.rating, r.votes, r.url) for r in held] == [
            ("plugin:example-ratings", 8.7, 31, "https://ratings.example.org/okc")
        ]
    checked = await owner.post("/api/admin/plugins/example-ratings/check", headers=CSRF)
    assert checked.json()["ok"] and checked.json()["sample"][0]["rating"] == 87.0

    await owner.put("/api/admin/plugins/example-ratings", json={"on": False}, headers=CSRF)
    async with get_sessionmaker()() as db:
        assert await album_ratings.held(db, OK_COMPUTER) == []
    removed = await owner.delete("/api/admin/plugins/example-ratings", headers=CSRF)
    assert removed.status_code == 204
    async with get_sessionmaker()() as db:
        left = await db.scalars(select(AlbumRating).where(AlbumRating.source.startswith("plugin:")))
        assert list(left) == []


@pytest.mark.db
async def test_a_plugin_only_reaches_its_own_public_hosts(
    app: FastAPI, plex: FakePlex, public_hosts: None
) -> None:
    owner = await signed_in(app)
    inside = {**RATINGS, "id": "inside", "hosts": ["inside.example.com"],
              "ask": {"url": "https://inside.example.com/{album.mbid}", "by": "album"}}  # fmt: skip
    await owner.post("/api/admin/plugins/file", json={"text": json.dumps(inside)}, headers=CSRF)
    checked = (await owner.post("/api/admin/plugins/inside/check", headers=CSRF)).json()
    assert not checked["ok"] and "public internet" in checked["error"]

    plex.router.get(f"https://ratings.example.org/album/{OK_COMPUTER}").mock(
        return_value=httpx.Response(302, headers={"location": "https://elsewhere.example.net/x"})
    )
    await owner.post("/api/admin/plugins/file", json={"text": _file(RATINGS)}, headers=CSRF)
    checked = (await owner.post("/api/admin/plugins/example-ratings/check", headers=CSRF)).json()
    assert not checked["ok"] and "isn't one of the plugin's hosts" in checked["error"]


@pytest.mark.db
async def test_a_days_requests_stop_at_the_plugins_limit(
    app: FastAPI, plex: FakePlex, public_hosts: None
) -> None:
    owner = await signed_in(app)
    plex.router.get(f"https://ratings.example.org/album/{OK_COMPUTER}").mock(
        return_value=httpx.Response(200, json={"score": 50})
    )
    few = {**RATINGS, "ask": {**RATINGS["ask"], "most_per_day": 2}}
    await owner.post("/api/admin/plugins/file", json={"text": json.dumps(few)}, headers=CSRF)
    results = [
        (await owner.post("/api/admin/plugins/example-ratings/check", headers=CSRF)).json()
        for _ in range(3)
    ]
    assert [r["ok"] for r in results] == [True, True, False]
    assert results[2]["error"] == "Today's requests are used up."
    assert (await owner.get("/api/admin/plugins")).json()[0]["used_today"] == 2


def test_the_command_line_checks_a_file(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    from humpback import cli

    good = tmp_path / "good.json"
    good.write_text(_file(GIGS))
    bad = tmp_path / "bad.json"
    bad.write_text(_file(GIGS, hosts=["elsewhere.com"]))
    for path, code in ((good, 0), (bad, 1)):
        with pytest.raises(SystemExit) as done:
            cli.main(["plugin", "check", str(path)])
        assert done.value.code == code
    out = capsys.readouterr()
    assert "Example Gigs 1.0.0 (gigs, by artist) is fine." in out.out
    assert "one of hosts" in out.err


def test_the_example_plugins_are_fine() -> None:
    from pathlib import Path

    examples = sorted((Path(__file__).parents[2] / "docs" / "plugins").glob("*.json"))
    assert len(examples) >= 2
    for path in examples:
        found, _ = read(path.read_bytes())
        assert found.id == path.stem


@pytest.mark.db
async def test_a_lyrics_plugin_is_asked_when_lrclib_has_none(
    app: FastAPI,
    plex: FakePlex,
    public_hosts: None,
    music: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LRCLIB first; a lyrics plugin after it, for a track it has nothing for. What the
    plugin found says so; it's asked with LRCLIB off too, and removed, it's forgotten."""
    from humpback.tags import lrclib
    from humpback.worker import scan_music_files

    monkeypatch.setattr(lrclib, "INTERVAL", 0.0)
    plex.router.get("https://lrclib.net/api/get").mock(return_value=httpx.Response(404))
    plex.router.get("https://lrclib.net/api/search").mock(return_value=httpx.Response(200, json=[]))
    asked = plex.router.get("https://lyrics.example.net/find").mock(
        return_value=httpx.Response(200, json={"lrc": "[00:12.30] Rain down"})
    )
    owner, sid = await owner_with_files(app, music)
    scan = (await owner.post(f"/api/libraries/{sid}/files/scans", headers=CSRF)).json()
    await scan_music_files.func(scan_id=scan["id"])
    lyrics = f"/api/libraries/{sid}/player/tracks/300/lyrics"

    # Added but off: only LRCLIB is asked.
    await owner.post("/api/admin/plugins/file", json={"text": _file(LYRICS)}, headers=CSRF)
    found = (await owner.post(f"{lyrics}/search", headers=CSRF)).json()
    assert found["kind"] == "none" and not asked.called

    await owner.put("/api/admin/plugins/example-lyrics", json={"on": True}, headers=CSRF)
    await owner.put("/api/admin/services/lrclib", json={"enabled": False}, headers=CSRF)
    found = (await owner.post(f"{lyrics}/search", headers=CSRF)).json()
    assert found["kind"] == "synced" and found["credit"] == "Lyrics from Example"
    assert [line["text"] for line in found["lines"]] == ["Rain down"]
    assert asked.calls.last.request.url.params["title"] == "Paranoid Android"
    assert (await owner.get(lyrics)).json() == found

    removed = await owner.delete("/api/admin/plugins/example-lyrics", headers=CSRF)
    assert removed.status_code == 204
    assert (await owner.get(lyrics)).json()["kind"] == "none"


@pytest.mark.db
async def test_a_text_plugin_writes_after_the_built_in_sources(
    app: FastAPI, plex: FakePlex, public_hosts: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A text plugin is asked about artists beside Wikipedia and the rest, and its text
    shows after theirs, named, while it's on. It isn't given to other servers."""
    from humpback.federation import texts

    owner = await signed_in(app)
    radiohead = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
    plex.router.get(f"https://bios.example.net/artist/{radiohead}").mock(
        return_value=httpx.Response(
            200,
            json={
                "bio": "Radiohead are an English rock band.\n\nFormed in Abingdon.",
                "page": "https://bios.example.net/radiohead",
                "licence": "CC BY 4.0",
            },
        )
    )

    async def links(_: Any, kind: str, mbid: str) -> dict[str, Any]:
        return {"id": mbid, "name": "Radiohead"}

    monkeypatch.setattr(about, "_links", links)
    await owner.post("/api/admin/plugins/file", json={"text": _file(TEXTS)}, headers=CSRF)
    await owner.put("/api/admin/plugins/example-bios", json={"on": True}, headers=CSRF)
    async with get_sessionmaker()() as db:
        await about.set_order(db, [], set(about.ASKED))  # (only the plugin is asked)
        await db.commit()
        assert await about.asked(db, "artist") == ["plugin:example-bios"]
        assert await about.asked(db, "album") == []  # (it writes about artists)
        async with httpx.AsyncClient() as http:
            [row] = await about.look_up_all(db, http, "artist", radiohead)
        assert (row.source, row.licence, row.url) == (
            "plugin:example-bios",
            "CC BY 4.0",
            "https://bios.example.net/radiohead",
        )
        assert row.text == "Radiohead are an English rock band.\n\nFormed in Abingdon."

        from humpback.api.routes.library.parts import about_for

        shown, looking = await about_for(db, "artist", radiohead, None)
        assert shown is not None and not looking
        assert (shown.source, shown.licence) == ("Example Bios", "CC BY 4.0")
        # (Never given to other servers: not one of the sources they can check.)
        given = await db.scalars(select(AboutText.source).where(*texts._ours()))
        assert list(given) == []

    await owner.put("/api/admin/plugins/example-bios", json={"on": False}, headers=CSRF)
    async with get_sessionmaker()() as db:
        assert (await about_for(db, "artist", radiohead, None))[0] is None
    await owner.delete("/api/admin/plugins/example-bios", headers=CSRF)
    async with get_sessionmaker()() as db:
        assert (
            await db.get(AboutText, (about.key("artist", radiohead), "plugin:example-bios")) is None
        )


@pytest.mark.db
async def test_a_news_plugin_is_one_more_of_the_servers_feeds(
    app: FastAPI, plex: FakePlex, public_hosts: None
) -> None:
    """A news plugin is asked with the feeds, its stories named by it; it isn't one of the
    feeds the admins choose, and it goes with the plugin."""
    from humpback import news
    from humpback.db.models import NewsFeed
    from tests.own import owner_with_own_library

    now = dt.datetime.now(dt.UTC)
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(
            200,
            json={
                "stories": [
                    {
                        "id": "a1",
                        "headline": "Radiohead announce a tour",
                        "url": "https://news.example.net/a1",
                        "at": (now - dt.timedelta(hours=2)).isoformat(),
                        "standfirst": "<b>Dates</b> in May.",
                    },
                    {"headline": "No address, so left out", "at": now.isoformat()},
                    {
                        "headline": "Too old to keep",
                        "url": "https://news.example.net/old",
                        "at": int((now - dt.timedelta(days=20)).timestamp()),
                    },
                ]
            },
        )

    plex.router.get(url__startswith="https://news.example.net/music").mock(side_effect=answer)
    owner, sid = await owner_with_own_library(app)
    await owner.put("/api/news/admin", json={"enabled": True}, headers=CSRF)
    await owner.post("/api/admin/plugins/file", json={"text": _file(NEWS)}, headers=CSRF)
    await owner.put("/api/admin/plugins/example-news", json={"on": True}, headers=CSRF)

    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await news.refresh(db, http) == 1
    since = (now - dt.timedelta(days=14)).date().isoformat()
    assert asked[-1].url.params["since"] == since
    [story] = (await owner.get("/api/news", params={"library_id": sid})).json()["stories"]
    assert (story["title"], story["site"], story["link"]) == (
        "Radiohead announce a tour",
        "Example News",
        "https://news.example.net/a1",
    )
    assert story["summary"] == "Dates in May."  # (no HTML, as in the feeds)
    assert [s["name"] for s in (await owner.get("/api/news/sources")).json()] == ["Example News"]
    # (Not one of the feeds admins choose: it's switched on and off in Plugins.)
    admin = (await owner.get("/api/news/admin")).json()["feeds"]
    assert "Example News" not in [f["title"] for f in admin]

    # Off: its stories aren't shown; removed, they're gone.
    await owner.put("/api/admin/plugins/example-news", json={"on": False}, headers=CSRF)
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await news.refresh(db, http)
    assert (await owner.get("/api/news", params={"library_id": sid})).json()["stories"] == []
    await owner.delete("/api/admin/plugins/example-news", headers=CSRF)
    async with get_sessionmaker()() as db:
        assert list(await db.scalars(select(NewsFeed.id))) == []


INDEX_URL = "https://raw.githubusercontent.com/joakimkingstrom/humpback-plugins/main/index.json"
FILES_URL = "https://raw.githubusercontent.com/joakimkingstrom/humpback-plugins/main/plugins/"


def _indexed(folder: Any, *manifests: dict[str, Any]) -> dict[str, Any]:
    """An index of these plugins, as the index repository's check builds it."""
    from humpback.plugins import index

    (folder / "plugins").mkdir(exist_ok=True)
    for old in (folder / "plugins").glob("*.json"):
        old.unlink()
    for m in manifests:
        (folder / "plugins" / f"{m['id']}.json").write_text(json.dumps(m))
    return index.build(folder)


def test_an_index_leaves_out_what_this_version_cant_use(tmp_path: Any) -> None:
    from humpback.plugins import index

    built = _indexed(tmp_path, RATINGS, GIGS)
    assert [(e["id"], e["kind"], e["key"]) for e in built["plugins"]] == [
        ("example-gigs", "gigs", True),
        ("example-ratings", "album_rating", False),
    ]
    later = {**built["plugins"][0], "id": "later", "file": "plugins/later.json", "kind": "video"}
    elsewhere = {**built["plugins"][1], "id": "elsewhere"}  # (its file isn't elsewhere.json)
    twice = built["plugins"][1]
    found = index.read(
        json.dumps({**built, "plugins": [*built["plugins"], later, elsewhere, twice]}).encode()
    )
    assert [e.id for e in found] == ["example-gigs", "example-ratings"]
    with pytest.raises(index.IndexProblem, match="isn't a plugin index"):
        index.read(b'{"plugins": []}')
    # A file named for another id isn't one the index can list.
    (tmp_path / "plugins" / "misnamed.json").write_text(_file(RATINGS))
    with pytest.raises(ManifestError, match=r"example-ratings\.json"):
        index.build(tmp_path)


def test_the_command_line_prints_the_index_of_a_folder(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from humpback import cli

    built = _indexed(tmp_path, RATINGS)
    with pytest.raises(SystemExit) as done:
        cli.main(["plugin", "index", str(tmp_path)])
    assert done.value.code == 0
    assert json.loads(capsys.readouterr().out) == built


@pytest.fixture
def fresh_index(monkeypatch: pytest.MonkeyPatch) -> None:
    from humpback.plugins import index

    monkeypatch.setattr(index, "_kept", {})


def _serve(plex: FakePlex, built: dict[str, Any], *manifests: dict[str, Any]) -> None:
    plex.router.get(INDEX_URL).mock(return_value=httpx.Response(200, json=built))
    for m in manifests:
        plex.router.get(f"{FILES_URL}{m['id']}.json").mock(
            return_value=httpx.Response(200, text=json.dumps(m))
        )


@pytest.mark.db
async def test_a_plugin_from_the_index_is_pinned_and_updated_only_when_asked(
    app: FastAPI, plex: FakePlex, public_hosts: None, fresh_index: None, tmp_path: Any
) -> None:
    from humpback.config import get_settings
    from humpback.plugins import index

    owner = await signed_in(app)
    friend = await signed_in(app, "friend", admin=owner)
    _serve(plex, _indexed(tmp_path, RATINGS), RATINGS)
    assert (await friend.get("/api/admin/plugins/index")).status_code == 403
    listed = (await owner.get("/api/admin/plugins/index")).json()
    assert listed["url"] == INDEX_URL and listed["error"] is None
    assert [(p["id"], p["added"], p["update"]) for p in listed["plugins"]] == [
        ("example-ratings", False, False)
    ]

    added = await owner.post(
        "/api/admin/plugins/index", json={"id": "example-ratings"}, headers=CSRF
    )
    assert added.status_code == 201, added.text
    assert added.json()["origin"] == "index"
    assert added.json()["origin_url"] == f"{FILES_URL}example-ratings.json"
    on = await owner.put("/api/admin/plugins/example-ratings", json={"on": True}, headers=CSRF)
    assert on.json()["on"]
    missing = await owner.post("/api/admin/plugins/index", json={"id": "nothing"}, headers=CSRF)
    assert missing.status_code == 409 and "doesn't list" in missing.json()["detail"]

    # A new version in the index: nothing changes until an admin updates it.
    newer = {**RATINGS, "version": "0.2", "key": {"label": "Token"},
             "ask": {**RATINGS["ask"], "headers": {"Authorization": "Token {key}"}}}  # fmt: skip
    _serve(plex, _indexed(tmp_path, newer), newer)
    async with get_sessionmaker()() as db:
        assert await index.tell_of_updates(db, get_settings()) == 1
        told = await db.scalar(
            select(Notification).where(Notification.key == "stuck:plugin-update:example-ratings")
        )
        assert told is not None and told.title == "An update for Example Ratings"
        assert told.level == "info" and told.resolved_at is None
    listed = (await owner.get("/api/admin/plugins")).json()
    assert listed[0]["version"] == "0.1" and listed[0]["on"]

    # The index and its file not agreeing (one changed a moment before the other): refused.
    plex.router.get(f"{FILES_URL}example-ratings.json").mock(
        return_value=httpx.Response(200, text=_file(RATINGS, version="0.3"))
    )
    odd = await owner.post("/api/admin/plugins/example-ratings/update", headers=CSRF)
    assert odd.status_code == 409 and "isn't the one the index lists" in odd.json()["detail"]

    _serve(plex, _indexed(tmp_path, newer), newer)
    updated = await owner.post("/api/admin/plugins/example-ratings/update", headers=CSRF)
    assert updated.status_code == 200, updated.text
    # It now needs a key it hasn't been given: switched off till it has one.
    assert updated.json()["version"] == "0.2" and not updated.json()["on"]
    assert updated.json()["key"] == {"label": "Token", "where": None}
    async with get_sessionmaker()() as db:
        told = await db.scalar(
            select(Notification).where(Notification.key == "stuck:plugin-update:example-ratings")
        )
        assert told is not None and told.resolved_at is not None
        assert await index.tell_of_updates(db, get_settings()) == 0


@pytest.mark.db
async def test_an_update_keeps_the_plugin_on_and_what_it_supplies(
    app: FastAPI, plex: FakePlex, public_hosts: None, fresh_index: None, tmp_path: Any
) -> None:
    owner = await signed_in(app)
    # Added from a file, before the index had it: updating takes the index's version.
    await owner.post("/api/admin/plugins/file", json={"text": _file(GIGS)}, headers=CSRF)
    await owner.put(
        "/api/admin/plugins/example-gigs", json={"key": "secret", "on": True}, headers=CSRF
    )
    newer = {**GIGS, "version": "1.1.0", "hosts": [*GIGS["hosts"], "cdn.example-gigs.com"]}
    _serve(plex, _indexed(tmp_path, newer), newer)
    listed = (await owner.get("/api/admin/plugins/index")).json()["plugins"]
    assert [(p["id"], p["added"], p["update"]) for p in listed] == [("example-gigs", True, True)]
    updated = (await owner.post("/api/admin/plugins/example-gigs/update", headers=CSRF)).json()
    assert updated["version"] == "1.1.0" and updated["on"] and updated["has_key"]
    assert updated["origin"] == "index"
    assert updated["hosts"] == ["api.example-gigs.com", "cdn.example-gigs.com"]

    # One that supplies something else now: removed and added again, not updated.
    other = {**newer, "version": "2.0.0", "kind": "album_rating", "key": None,
             "ask": {"url": "https://api.example-gigs.com/{album.mbid}", "by": "album"},
             "answer": {"fields": {"rating": "$.score"}, "out_of": 5}}  # fmt: skip
    other.pop("key")
    _serve(plex, _indexed(tmp_path, other), other)
    refused = await owner.post("/api/admin/plugins/example-gigs/update", headers=CSRF)
    assert refused.status_code == 422 and "supplies something else" in refused.json()["detail"]


@pytest.mark.db
async def test_without_an_index_plugins_come_only_from_addresses_and_files(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback.config import get_settings

    monkeypatch.setattr(get_settings(), "plugin_index_url", "")
    owner = await signed_in(app)
    listed = (await owner.get("/api/admin/plugins/index")).json()
    assert listed == {"url": None, "plugins": [], "error": None}
    refused = await owner.post("/api/admin/plugins/index", json={"id": "anything"}, headers=CSRF)
    assert refused.status_code == 409 and "no plugin index" in refused.json()["detail"]


def test_the_index_command_needs_only_the_base_install() -> None:
    # The index repository's check installs Humpback without its server's packages.
    import subprocess
    import sys

    said = subprocess.run(
        [sys.executable, "-c", "import sys, humpback.cli, humpback.plugins.index; "
         "print(sorted(m for m in ('sqlalchemy', 'httpx') if m in sys.modules))"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert said.stdout.strip() == "[]"
