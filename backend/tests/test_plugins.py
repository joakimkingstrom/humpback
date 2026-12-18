"""Plugins: described sources. A manifest is checked whole when it's added, its answers are
mapped and checked field by field, and its gigs and album ratings go where the built-in
sources' do. Nothing of it goes to other servers."""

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
from humpback.db.models import AlbumRating, LiveShow, Notification, Plugin
from humpback.plugins import kinds, paths
from humpback.plugins.manifest import ManifestError, read
from tests.fakes import CSRF, FakePlex
from tests.own import signed_in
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
