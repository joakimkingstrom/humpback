"""End-to-end API tests against a real Postgres, with plex.tv and Plex servers mocked."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.fakes import CSRF, FakePlex, client_for, sign_in
from tests.own import signed_in

pytestmark = pytest.mark.db


async def test_first_user_becomes_admin_and_connects_server(app: FastAPI, plex: FakePlex) -> None:
    client, result = await sign_in(app, plex, "owner-token")
    assert result["status"] == "ok"
    assert result["user"]["is_admin"] is True
    # Token never leaves the backend.
    assert "owner-token" not in str(result)

    me = await client.get("/api/auth/me")
    assert me.json()["username"] == "owner"

    available = (await client.get("/api/libraries/available")).json()
    assert available == [
        {
            "machine_identifier": "home-machine",
            "name": "Home",
            "owned": True,
            "online": True,
            "version": "1.42.0",
            "connected": False,
            "allowed": True,
        }
    ]

    resp = await client.post(
        "/api/libraries", json={"machine_identifier": "home-machine"}, headers=CSRF
    )
    assert resp.status_code == 200, resp.text
    server = resp.json()["server"]
    assert server["approved"] is True  # admin's own server is auto-approved
    assert server["connection_kind"] == "local"
    assert server["music_section_keys"] == ["3"]  # the only music library is auto-selected
    assert "srv-owner" not in resp.text

    sections = (await client.get(f"/api/libraries/{server['id']}/sections")).json()
    assert sections == [{"key": "3", "title": "Music", "selected": True}]

    bad = await client.put(
        f"/api/libraries/{server['id']}/sections", json={"keys": ["1"]}, headers=CSRF
    )
    assert bad.status_code == 422  # a movie library isn't a music library


async def test_connecting_plex_in_the_browser_for_the_app(app: FastAPI, plex: FakePlex) -> None:
    """The desktop app has Plex approved in the browser: Plex sends the browser to a page
    saying to go back to the app, which finishes by checking the PIN itself."""
    client = await signed_in(app)
    usual = (await client.post("/api/auth/plex/pin", headers=CSRF)).json()["auth_url"]
    assert "forwardUrl=http%3A%2F%2Ftestserver%2Flogin%2Fcallback&" in usual
    resp = await client.post("/api/auth/plex/pin", json={"in_browser": True}, headers=CSRF)
    assert (
        "forwardUrl=http%3A%2F%2Ftestserver%2Flogin%2Fcallback%3Fin%3Dapp&"
        in resp.json()["auth_url"]
    )


async def test_each_account_has_its_own_connections(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    await owner.post("/api/libraries", json={"machine_identifier": "home-machine"}, headers=CSRF)
    friend, admitted = await sign_in(app, plex, "friend-token")
    assert admitted["status"] == "ok"
    assert admitted["user"]["is_admin"] is False

    # Friend connects the shared server with their own token.
    resp = await friend.post(
        "/api/libraries", json={"machine_identifier": "home-machine"}, headers=CSRF
    )
    assert resp.status_code == 200
    friend_library_id = resp.json()["server"]["id"]
    assert resp.json()["server"]["is_owner"] is False

    # The library has one number for both; each has their own connection to it, and
    # leaving it is only one's own doing.
    owner_servers = (await owner.get("/api/libraries")).json()
    assert [(s["id"], s["is_owner"]) for s in owner_servers] == [(friend_library_id, True)]
    assert (
        await friend.delete(f"/api/libraries/{friend_library_id}", headers=CSRF)
    ).status_code == 204
    assert (await friend.get(f"/api/libraries/{friend_library_id}/sections")).status_code == 404
    assert [s["id"] for s in (await owner.get("/api/libraries")).json()] == [friend_library_id]

    # Non-admins can't reach admin endpoints.
    assert (await friend.get("/api/admin/users")).status_code == 403


async def test_an_admin_cant_stop_being_one_themselves(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    await sign_in(app, plex, "stranger-token")
    users = (await owner.get("/api/admin/users")).json()
    assert [u["username"] for u in users] == ["owner", "stranger"]
    own_id = users[0]["id"]
    demote_self = await owner.put(
        f"/api/admin/users/{own_id}", json={"is_admin": False}, headers=CSRF
    )
    assert demote_self.status_code == 409


async def test_csrf_and_logout(app: FastAPI, plex: FakePlex) -> None:
    client, _ = await sign_in(app, plex, "owner-token")

    no_header = await client.post("/api/auth/logout")
    assert no_header.status_code == 403
    cross_origin = await client.post(
        "/api/auth/logout", headers=CSRF | {"Origin": "https://evil.example"}
    )
    assert cross_origin.status_code == 403

    assert (await client.post("/api/auth/logout", headers=CSRF)).status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_unauthenticated_and_health(app: FastAPI) -> None:
    client = client_for(app)
    assert (await client.get("/api/libraries")).status_code == 401
    assert (await client.post("/api/auth/plex/check", headers=CSRF)).json()["status"] == "expired"

    health = await client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["database"] is True
    assert body["worker"]["healthy"] is False  # no worker in tests
    assert body["version"] and "commit" in body
    assert health.headers["cache-control"] == "no-store"
    assert health.headers["x-content-type-options"] == "nosniff"


GAME = {
    "round_seconds": 30,
    "max_guesses": 3,
    "artist_feedback": True,
    "playlist": "Guess the intro",
    "popularity": "popular",
}


@pytest.mark.db
async def test_preferences_follow_the_account(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    me = (await owner.get("/api/auth/me")).json()
    assert me["preferences"] == {
        "accent": None,
        "skip_threshold": 80,
        "phone_start": "rate",
        "fonts": {"heading": None, "display": None, "text": None},
        "game": GAME,
        "releases": {"kinds": ["album", "ep"], "follow_rating": 8, "follow_top": 50},
        "gig_playlists": {
            "before": False,
            "after": False,
            "delete_after": 0,
            "delete_unit": "weeks",
        },
        "theme": None,
        "backdrop": None,
        "backdrop_moves": False,
        "backdrop_speed": None,
        "backdrop_strength": None,
        "style": None,
        "themes": [],
        "achievements": True,
        "ratings": {"scale": "half", "like": 6},
        "player": {
            "tap": "one",
            "hold": "next",
            "hold_ms": 1000,
            "hold_swap": False,
            "mini_size": "m",
            "cover_side": "left",
            "track_list": "flip",
            "sidebar": True,
            "artist_hero": "standard",
            "artist_logo": "standard",
            "hide_artist_picture": False,
            "fades": True,
            "fade_seconds": 15,
            "fade_end_db": -20,
            "fade_start_db": -16,
            "fade_silent_intro": False,
            "sound_level_panel": False,
            "skip_fade": False,
            "hold_fade": True,
            "skip_fade_seconds": 3,
            "skip_talk": False,
            "autoplay": True,
            "history": True,
            "autoplay_albums": "next",
            "autoplay_recent": False,
            "sound_curve": False,
            "whose_names": True,
            "whose_colours": {},
            "moar_mode": "artist",
            "quality": "original",
            "quality_mobile": "original",
            "tracks_ahead": 1,
            "tracks_ahead_mobile": 1,
            "speed_limit_mbps": 0,
            "loudness": False,
            "preamp_db": 0,
            "limiter": True,
            "dsd_gain_db": 0,
            "headroom_db": 0,
            "downmix": False,
            "moar_pick": 0.5,
            "bridge_min": 0,
            "bridge_max": 5,
            "guest_dj": None,
        },
        "play_pins": [],
        "play_recent": [],
        "play_sidebar": {
            "sections": [
                {"id": "sessions", "shown": True, "count": None},
                {"id": "pinned", "shown": True, "count": None},
                {"id": "recent", "shown": True, "count": 5},
                {"id": "radios", "shown": True, "count": None},
                {"id": "playlists", "shown": True, "count": None},
            ],
            "hidden": [],
            "playlists": [],
        },
        "background": {"mode": "off", "family": "blue", "speed": "normal", "blur": 0},
        "lyrics_icons": False,
        "track_previews": False,
        "ignore_articles": False,
        "instance_notifications": True,
        "server_stats_count": True,
        "cover_source": "deezer",
        "best_cover_sources": ["deezer", "itunes", "tidal", "coverartarchive", "servers"],
        "cover_tabs": [],
        "cover_plugin_default": None,
        "cover_plugin_tabs": [],
        "cover_low_px": None,
        "square_covers": False,
        "cover_colours": False,
        "shortcuts": {},
        "phone": {
            "home": None,
            "theme": None,
            "style": None,
            "cover_colours": None,
            "background": None,
            "background_moves": None,
            "background_strength": None,
            "accent": None,
        },
        "play_home": None,
        "tracks_view": None,
        "play_home_sizes": {},
        "play_home_boxes": {},
        "news_left_out": [],
        "news_no_artists": [],
        "today_charts": ["billboard", "uk", "se"],
        "get_started": {"step": None, "done": False},
        "tour_offered": False,
        "search_shared": False,
    }
    saved = await owner.put("/api/auth/me/preferences", json={"accent": "#3e63dd"}, headers=CSRF)
    assert saved.status_code == 200
    assert saved.json()["preferences"] == {
        "accent": "#3e63dd",
        "skip_threshold": 80,
        "phone_start": "rate",
        "fonts": {"heading": None, "display": None, "text": None},
        "game": GAME,
        "releases": {"kinds": ["album", "ep"], "follow_rating": 8, "follow_top": 50},
        "gig_playlists": {
            "before": False,
            "after": False,
            "delete_after": 0,
            "delete_unit": "weeks",
        },
        "theme": None,
        "backdrop": None,
        "backdrop_moves": False,
        "backdrop_speed": None,
        "backdrop_strength": None,
        "style": None,
        "themes": [],
        "achievements": True,
        "ratings": {"scale": "half", "like": 6},
        "player": {
            "tap": "one",
            "hold": "next",
            "hold_ms": 1000,
            "hold_swap": False,
            "mini_size": "m",
            "cover_side": "left",
            "track_list": "flip",
            "sidebar": True,
            "artist_hero": "standard",
            "artist_logo": "standard",
            "hide_artist_picture": False,
            "fades": True,
            "fade_seconds": 15,
            "fade_end_db": -20,
            "fade_start_db": -16,
            "fade_silent_intro": False,
            "sound_level_panel": False,
            "skip_fade": False,
            "hold_fade": True,
            "skip_fade_seconds": 3,
            "skip_talk": False,
            "autoplay": True,
            "history": True,
            "autoplay_albums": "next",
            "autoplay_recent": False,
            "sound_curve": False,
            "whose_names": True,
            "whose_colours": {},
            "moar_mode": "artist",
            "quality": "original",
            "quality_mobile": "original",
            "tracks_ahead": 1,
            "tracks_ahead_mobile": 1,
            "speed_limit_mbps": 0,
            "loudness": False,
            "preamp_db": 0,
            "limiter": True,
            "dsd_gain_db": 0,
            "headroom_db": 0,
            "downmix": False,
            "moar_pick": 0.5,
            "bridge_min": 0,
            "bridge_max": 5,
            "guest_dj": None,
        },
        "play_pins": [],
        "play_recent": [],
        "play_sidebar": {
            "sections": [
                {"id": "sessions", "shown": True, "count": None},
                {"id": "pinned", "shown": True, "count": None},
                {"id": "recent", "shown": True, "count": 5},
                {"id": "radios", "shown": True, "count": None},
                {"id": "playlists", "shown": True, "count": None},
            ],
            "hidden": [],
            "playlists": [],
        },
        "background": {"mode": "off", "family": "blue", "speed": "normal", "blur": 0},
        "lyrics_icons": False,
        "track_previews": False,
        "ignore_articles": False,
        "instance_notifications": True,
        "server_stats_count": True,
        "cover_source": "deezer",
        "best_cover_sources": ["deezer", "itunes", "tidal", "coverartarchive", "servers"],
        "cover_tabs": [],
        "cover_plugin_default": None,
        "cover_plugin_tabs": [],
        "cover_low_px": None,
        "square_covers": False,
        "cover_colours": False,
        "shortcuts": {},
        "phone": {
            "home": None,
            "theme": None,
            "style": None,
            "cover_colours": None,
            "background": None,
            "background_moves": None,
            "background_strength": None,
            "accent": None,
        },
        "play_home": None,
        "tracks_view": None,
        "play_home_sizes": {},
        "play_home_boxes": {},
        "news_left_out": [],
        "news_no_artists": [],
        "today_charts": ["billboard", "uk", "se"],
        "get_started": None,
        "tour_offered": None,
        "search_shared": False,
    }
    # Another browser: a new session for the same account sees it.
    again = client_for(app)
    await again.post(
        "/api/auth/login",
        json={"username": "owner", "password": "correct horse battery"},
        headers=CSRF,
    )
    assert (await again.get("/api/auth/me")).json()["preferences"]["accent"] == "#3e63dd"
    bad = await owner.put("/api/auth/me/preferences", json={"accent": "blue"}, headers=CSRF)
    assert bad.status_code == 422
    # Home widgets: a third, a half, two thirds or the whole width; one to three rows.
    boxes = {"played": {"w": 6, "h": 2}, "repeat": {"w": 2, "h": 1}, "added": {"w": 4, "h": 1}}
    ok = await owner.put("/api/auth/me/preferences", json={"play_home_boxes": boxes}, headers=CSRF)
    assert ok.json()["preferences"]["play_home_boxes"] == boxes
    for box in ({"w": 5, "h": 1}, {"w": 3, "h": 4}):
        refused = await owner.put(
            "/api/auth/me/preferences", json={"play_home_boxes": {"x": box}}, headers=CSRF
        )
        assert refused.status_code == 422
    # The iPhone app's own Home and look, apart from the web's.
    phone = {"home": ["played", "radios"], "theme": "auto", "style": "pop", "cover_colours": True}
    kept = await owner.put("/api/auth/me/preferences", json={"phone": phone}, headers=CSRF)
    unset = {
        "background": None,
        "background_moves": None,
        "background_strength": None,
        "accent": None,
    }
    assert kept.json()["preferences"]["phone"] == phone | unset
    assert kept.json()["preferences"]["play_home"] is None
    assert kept.json()["preferences"]["cover_colours"] is False
    # Its themes, their backgrounds, and its accent.
    look = {
        "theme": "black",
        "background": "cover",
        "background_moves": True,
        "background_strength": 60,
        "accent": "track",
    }
    kept = await owner.put("/api/auth/me/preferences", json={"phone": phone | look}, headers=CSRF)
    assert kept.json()["preferences"]["phone"] == phone | look
    for wrong in (
        {"theme": "grey"},
        {"background": "plaid"},
        {"background_strength": 101},
        {"accent": "teal"},
    ):
        refused = await owner.put(
            "/api/auth/me/preferences", json={"phone": phone | wrong}, headers=CSRF
        )
        assert refused.status_code == 422
    # A hold: from 0.7 to 3 seconds.
    held = await owner.put(
        "/api/auth/me/preferences", json={"player": {"hold_ms": 700}}, headers=CSRF
    )
    assert held.json()["preferences"]["player"]["hold_ms"] == 700
    for ms in (600, 3500):
        refused = await owner.put(
            "/api/auth/me/preferences", json={"player": {"hold_ms": ms}}, headers=CSRF
        )
        assert refused.status_code == 422
    # The library switch's icon colours: Everything's and friends' libraries' (Only mine has
    # none), as hex.
    colours = {"all": "#7cc4f0", "friend-3": "#f08bb8"}
    coloured = await owner.put(
        "/api/auth/me/preferences", json={"player": {"whose_colours": colours}}, headers=CSRF
    )
    assert coloured.json()["preferences"]["player"]["whose_colours"] == colours
    for wrong in ({"mine": "#ffffff"}, {"all": "blue"}, {"friend-x": "#ffffff"}):
        refused = await owner.put(
            "/api/auth/me/preferences", json={"player": {"whose_colours": wrong}}, headers=CSRF
        )
        assert refused.status_code == 422
