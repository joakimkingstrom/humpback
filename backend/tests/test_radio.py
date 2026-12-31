"""Humpback's radio: the stations (four ready-made, given out once, each with a picture in
a playlist image look), and the engine's next
songs (never one already played, what's left out stays out, the bridge's songs leading the
way, the energy arc)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from humpback.api.schemas import StationSpec
from humpback.player.guest_dj import evenly
from humpback.player.radio import _choose, arc_energy, bridge_length
from humpback.playlists import images
from humpback.playlists.builder import Song
from humpback.playlists.definition import Dials
from tests import pickers
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_playlist_art import bundled_font  # noqa: F401 - (a fixture, used by name)


def test_the_arc_and_the_bridge() -> None:
    # Calmer at the start, loud after half an hour, back down a quarter of an hour later.
    assert arc_energy(0) == -1
    assert arc_energy(30 * 60) == 2
    assert arc_energy(45 * 60) == -1
    assert arc_energy(15 * 60) in (0, 1)
    # A short way between two songs: a song or two; a long way: up to five.
    assert [bridge_length(n) for n in (0, 1, 3, 8, 15, 25, 60)] == [0, 1, 1, 2, 3, 4, 5]
    # The person's range: spread over it by how far apart (never more than the path has).
    paths = (1, 3, 8, 15, 25, 60)
    assert [bridge_length(n, 0, 7) for n in paths] == [1, 1, 3, 4, 6, 7]
    assert [bridge_length(n, 1, 5) for n in paths] == [1, 2, 3, 3, 4, 5]
    assert [bridge_length(n, 0, 1) for n in paths] == [0, 0, 0, 1, 1, 1]
    assert [bridge_length(n, 2, 2) for n in paths] == [1, 2, 2, 2, 2, 2]
    assert evenly([1, 2, 3, 4, 5, 6], 2) == [2, 4]
    assert evenly([1, 2], 5) == [1, 2]
    assert evenly([], 3) == []


@pytest.mark.db
async def test_stations(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/radio/stations"
    first = (await owner.get(url)).json()
    assert [(s["ready_made"], s["name"]) for s in first] == [
        ("library", "Your library, tuned"),
        ("real", "Real radio"),
        ("rediscover", "Rediscover"),
    ]
    assert first[1]["rules"] == {"queue": "next", "skip": False, "back": False}
    assert first[2]["source"]["kind"] == "rediscover"

    # Each in colours of its own, to be told apart at a glance.
    assert len({tuple(s["picture_colours"]) for s in first}) == 3

    # Deleted, a ready-made one stays gone.
    assert (await owner.delete(f"{url}/{first[1]['id']}", headers=CSRF)).status_code == 204
    assert len((await owner.get(url)).json()) == 2

    body: dict[str, Any] = {
        "name": "Calm, no Radiohead",
        "source": {"kind": "library"},
        "dj": "none",
        "left_out": [{"kind": "artist", "key": 100, "name": "Radiohead"}],
        "dials": {"energy": -2, "popularity": 0, "rating": 0},
        "rules": {"queue": "hidden", "skip": True, "back": False},
    }
    made = await owner.post(url, json=body, headers=CSRF)
    assert made.status_code == 201, made.text
    station = made.json()
    assert station["left_out"][0]["name"] == "Radiohead" and station["ready_made"] is None
    edited = await owner.put(f"{url}/{station['id']}", json={**body, "dj": "arc"}, headers=CSRF)
    assert edited.json()["dj"] == "arc"
    # Any DJ: one that plays along with anything too.
    edited = await owner.put(f"{url}/{station['id']}", json={**body, "dj": "groupie"}, headers=CSRF)
    assert edited.json()["dj"] == "groupie"
    assert [s["name"] for s in (await owner.get(url)).json()][-1] == "Calm, no Radiohead"
    assert (await owner.put(f"{url}/999999", json=body, headers=CSRF)).status_code == 404

    # Dragged about: in the order given, and it stays so.
    ids = [s["id"] for s in (await owner.get(url)).json()]
    turned = list(reversed(ids))
    ordered = await owner.put(f"{url}/order", json={"ids": turned}, headers=CSRF)
    assert ordered.status_code == 204, ordered.text
    assert [s["id"] for s in (await owner.get(url)).json()] == turned
    # One left out follows the rest; one not theirs, or one twice, is refused.
    await owner.put(f"{url}/order", json={"ids": turned[1:]}, headers=CSRF)
    assert [s["id"] for s in (await owner.get(url)).json()] == [*turned[1:], turned[0]]
    for wrong in ([*ids, 999999], [ids[0], ids[0]]):
        refused = await owner.put(f"{url}/order", json={"ids": wrong}, headers=CSRF)
        assert refused.status_code == 400


def test_a_station_leans_by_the_servers_own_dials() -> None:
    """A dial made on the Sonic page, turned on a station: tracks at that end are likelier,
    one without a place sits in the middle, and a dial at 0 (or gone) does nothing."""
    import random

    def song(key: int, own: dict[str, float]) -> Song:
        return Song(
            item_key=key,
            title=str(key),
            artist_key=key,
            artist=None,
            album=None,
            thumb=None,
            duration_ms=None,
            popularity=0,
            rating=None,
            own=own,
        )

    songs = [song(1, {"sunny": 1.0}), song(2, {"sunny": -1.0}), song(3, {})]

    def picked(own: dict[str, int]) -> dict[int, int]:
        rng = random.Random(7)  # noqa: S311
        got = {1: 0, 2: 0, 3: 0}
        for _ in range(600):
            pick = _choose(songs, Dials(), rng, own=own)
            assert pick is not None
            got[pick.item_key] += 1
        return got

    sunny = picked({"sunny": 2})
    assert sunny[1] > 550 > 50 > sunny[2] + sunny[3]
    gloomy = picked({"sunny": -2})
    assert gloomy[2] > 550 > 50 > gloomy[1] + gloomy[3]
    for nothing in ({}, {"sunny": 0}, {"gone": 2}):
        even = picked(nothing)
        assert min(even.values()) > 150


def _rated(key: int, rating: float | None) -> Song:
    from humpback.ratings.scale import RatingScale

    return Song(
        item_key=key,
        title=str(key),
        artist_key=key,
        artist=None,
        album=None,
        thumb=None,
        duration_ms=None,
        popularity=0,
        rating=rating,
        liking=RatingScale().lean(rating),
    )


def test_a_station_plays_rated_tracks_about_one_in_six() -> None:
    """One in ten of the library is rated: a station plays them about one in six times, by
    playing those the person likes more often, not those they don't."""
    import random

    songs = [_rated(k, None) for k in range(90)]
    songs += [_rated(k, 8.0) for k in range(100, 109)] + [_rated(200, 2.0)]
    rng = random.Random(3)  # noqa: S311
    picks = [_choose(songs, Dials(), rng) for _ in range(6000)]
    keys = [p.item_key for p in picks if p is not None]
    assert 0.13 < sum(k >= 100 for k in keys) / len(keys) < 0.17
    assert keys.count(200) / len(keys) < 0.02  # (disliked: as likely as before)


def test_liked_tracks_are_raised_only_as_far_as_needed() -> None:
    from humpback.player.radio import MOST_RAISED, raise_liked

    # Enough rated already, or none the person likes: nothing changes.
    many = [_rated(1, 8.0), _rated(2, 9.0), _rated(3, None)]
    assert raise_liked(many, [1.0, 1.0, 1.0]) == [1.0, 1.0, 1.0]
    disliked = [_rated(1, 2.0), *[_rated(k, None) for k in range(2, 30)]]
    assert raise_liked(disliked, [1.0] * 29) == [1.0] * 29
    # The only one there is doesn't come back all the time, nor one that's just been heard.
    one = [_rated(1, 8.0), *[_rated(k, None) for k in range(2, 60)]]
    assert raise_liked(one, [1.0] * 59)[0] == MOST_RAISED
    assert raise_liked(one, [0.08] + [1.0] * 58)[0] == pytest.approx(0.08 * MOST_RAISED)
    # Few of the last ones rated: it aims higher, but not without end. Many: no lower.
    from humpback.player.radio import MOST_RATED, RATED, rated_share

    assert rated_share([]) == RATED
    assert RATED < rated_share([_rated(k, None) for k in range(10)]) <= MOST_RATED
    assert rated_share([_rated(k, 8.0) for k in range(10)]) == RATED
    both = [_rated(1, 8.0), _rated(2, 9.0), *[_rated(k, None) for k in range(3, 11)]]
    assert raise_liked(both, [1.0] * 10) == [1.0] * 10
    assert raise_liked(both, [1.0] * 10, MOST_RATED)[0] > 1
    # Turned to the lower rated, the dial's what counts.
    import random

    rng = random.Random(5)  # noqa: S311
    picks = [_choose(one, Dials(rating=-2), rng) for _ in range(3000)]
    assert sum(p is not None and p.item_key == 1 for p in picks) / 3000 < 0.02


@pytest.mark.db
async def test_next_songs(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    library = {"source": {"kind": "library"}, "dj": "none"}

    songs = [s["item_key"] for s in await pickers.station(owner, sid, library, count=3)]
    assert len(songs) == 3 and len(set(songs)) == 3

    # Never one already played.
    again = await pickers.station(owner, sid, library, history=songs, count=2)
    assert not set(songs) & {s["item_key"] for s in again}

    # What's left out stays out: no Radiohead (artist 100).
    calm = {**library, "left_out": [{"kind": "artist", "key": 100, "name": "Radiohead"}]}
    artists = {s["artist"] for s in await pickers.station(owner, sid, calm, count=5)}
    assert artists and "Radiohead" not in artists

    # Several artists: it starts with theirs (Portishead's only track), then goes on.
    chosen = {"source": {"kind": "artist", "ref": 101, "refs": [101]}, "dj": "none"}
    picked = await pickers.station(owner, sid, chosen, count=3)
    assert picked[0]["artist"] == "Portishead" and len({s["item_key"] for s in picked}) == 3

    # The server's own dials go along (one that isn't there does nothing), up to eight.
    own = {**library, "own_dials": {"sunny": 2}}
    assert len(await pickers.station(owner, sid, own, count=3)) == 3
    many = {**library, "own_dials": {f"d{i}": 1 for i in range(9)}}
    with pytest.raises(ValidationError):
        StationSpec.model_validate(many)


@pytest.mark.db
async def test_a_station_keeps_to_the_type_of_music(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Heaviness, energy and the server's own dials are a rule for the radio's own picks."""
    from sqlalchemy import text

    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from humpback.playlists import builder
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    monkeypatch.setattr(builder, "ENOUGH_LEFT", 1)
    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", ON_THE_WAY)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
        await db.execute(
            text(
                "UPDATE track_analyses SET energy = 0,"
                " heavy = CASE WHEN item_key IN (303, 304, 305) THEN 0.8 ELSE -0.8 END,"
                " own = CASE WHEN item_key = 304 THEN CAST(:on AS jsonb)"
                " ELSE CAST(:off AS jsonb) END WHERE library_id = :sid"
            ),
            {"sid": sid, "on": '{"electronic": 0.9}', "off": '{"electronic": -0.9}'},
        )
        await db.commit()
    heavy = {"source": {"kind": "library"}, "dj": "none", "dials": {"heavy": 2}}
    for _ in range(10):
        # (Karma Police sounds most like Paranoid Android, but it's soft.)
        picked = await pickers.station(owner, sid, heavy, history=[300], count=2)
        assert {s["item_key"] for s in picked} <= {303, 304, 305}
        synths = {**heavy, "own_dials": {"electronic": 1}}
        (one,) = await pickers.station(owner, sid, synths, history=[300], count=1)
        assert one["item_key"] == 304


@pytest.mark.db
async def test_the_librarys_songs_are_ready_before_a_station_starts(
    app: FastAPI, plex: FakePlex
) -> None:
    from humpback.player import radio

    owner, sid = await owner_with_own_library(app)
    # Play's sidebar asks for the stations as it opens: the songs are made ready then.
    assert radio._pools == {}
    assert (await owner.get(f"/api/libraries/{sid}/radio/stations")).status_code == 200
    ((key, (made, songs, _mix)),) = radio._pools.items()
    assert key[2:] == ("library", None) and songs

    # Getting old, they're still used, so the station starts at once.
    library = {"source": {"kind": "library"}, "dj": "none"}
    radio._pools[key] = (made - radio.POOL_TTL - 1, [], {})
    assert await pickers.station(owner, sid, library, count=1) == []
    # Too old: the station waits for them.
    radio._pools[key] = (made - radio.POOL_STALE - 1, [], {})
    assert len(await pickers.station(owner, sid, library, count=1)) == 1

    # A station starting, or its dials turning, makes them again after the response.
    old = made - radio.POOL_TTL - 1
    radio._pools[key] = (old, *radio._pools[key][1:])
    head = {**CSRF, "X-Humpback-Player": "player-0001"}
    playing = {"id": None, "name": "Night drive", "spec": library}
    made_queue = await owner.post(
        f"/api/libraries/{sid}/player/queues",
        json={"kind": "station", "station": playing},
        headers=head,
    )
    assert made_queue.status_code == 200, made_queue.text
    fresh, again, _mix = radio._pools[key]
    assert fresh > old and again
    radio._pools[key] = (old, again, _mix)
    tuned = await owner.post(
        f"/api/libraries/{sid}/player/queues/{made_queue.json()['queue_id']}/station",
        json={"dials": {"energy": 1}},
        headers=head,
    )
    assert tuned.status_code == 200, tuned.text
    assert radio._pools[key][0] > old


@pytest.mark.db
async def test_the_bridge_leads_the_way(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from tests.test_sonic_file import _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    # Only Karma Police sounds like Paranoid Android, and Radiohead has just played: the
    # next track comes from anywhere else, Glory Box or Secret Band's. Either is far, and
    # the other is on the way there.
    sounds = {
        300: [1, 0, 0, 0],
        301: [0.8, 0.3, 0, 0],
        304: [0.3, 0.8, 0, 0],
        305: [0, 1, 0, 0],
        302: [0, 0, 1, 0],
        303: [0, 0, 0, 1],
    }
    results_file(tmp_path / "sonic.db", sounds)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    bridge = {"source": {"kind": "library"}, "dj": "bridge"}
    songs = await pickers.station(owner, sid, bridge, history=[300], count=1)
    assert songs[-1]["bridge"] is False  # the pick, after the songs leading to it
    assert songs[0]["bridge"] is True and len(songs) >= 2
    assert 300 not in {s["item_key"] for s in songs}

    # With a DJ that plays along (its tracks are asked for as each of the station's starts),
    # the radio puts in nothing of its own: just its pick.
    twofer = {"source": {"kind": "library"}, "dj": "twofer"}
    songs = await pickers.station(owner, sid, twofer, history=[300], count=1)
    assert [s["bridge"] for s in songs] == [False]


@pytest.mark.db
@pytest.mark.usefixtures("bundled_font")
async def test_a_station_has_a_picture(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def font_file(*_args: Any) -> Path:
        return tmp_path / "unused.ttf"  # (Pillow's own font is drawn instead)

    monkeypatch.setattr(images, "font_file", font_file)
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/radio/stations"
    station = (await owner.get(url)).json()[0]
    assert station["picture_preset"] is None  # (the server's default look)
    picture = await owner.get(f"{url}/{station['id']}/picture?size=200")
    assert picture.status_code == 200, picture.text
    assert picture.content[:2] == b"\xff\xd8"  # (a JPEG)
    # Drawn once, then kept: the same again.
    assert (await owner.get(f"{url}/{station['id']}/picture?size=200")).content == picture.content

    # In another look.
    looks = (await owner.get(f"/api/libraries/{sid}/playlist-art/presets")).json()
    other = next(p for p in looks if not p["is_default"])
    body = {**station, "picture_preset": other["id"], "picture": 7}
    edited = await owner.put(f"{url}/{station['id']}", json=body, headers=CSRF)
    assert edited.json()["picture_preset"] == other["id"]
    again = await owner.get(f"{url}/{station['id']}/picture?size=200")
    assert again.status_code == 200 and again.content != picture.content

    # In colours of its own (the look's three, changed): drawn in them, and kept with it.
    coloured = {**edited.json(), "picture_colours": ["#123456", "#abcdef", "#00ff88"]}
    saved = await owner.put(f"{url}/{station['id']}", json=coloured, headers=CSRF)
    assert saved.json()["picture_colours"] == ["#123456", "#abcdef", "#00ff88"]
    recoloured = await owner.get(f"{url}/{station['id']}/picture?size=200")
    assert recoloured.status_code == 200 and recoloured.content != again.content
    for bad in (["#123456"], ["red", "#abcdef", "#00ff88"]):
        refused = await owner.put(
            f"{url}/{station['id']}", json={**coloured, "picture_colours": bad}, headers=CSRF
        )
        assert refused.status_code == 422
    assert (await owner.get(f"{url}/999999/picture")).status_code == 404


@pytest.mark.db
async def test_not_heard_in_ten_years(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not heard in 10 years: given out to those with stations already (once), listed only
    with enough songs for it, and playing those songs."""
    from sqlalchemy import text

    from humpback.api.routes import radio as routes
    from humpback.db import get_sessionmaker

    owner, sid = await owner_with_own_library(app)
    user_id = (await owner.get("/api/auth/me")).json()["id"]
    url = f"/api/libraries/{sid}/radio/stations"
    # Not listed while there's too little for it.
    assert [s["ready_made"] for s in (await owner.get(url)).json()] == [
        "library",
        "real",
        "rediscover",
    ]
    # Someone given the first three before it was added: given it once, after the others.
    async with get_sessionmaker()() as db:
        await db.execute(text("DELETE FROM radio_stations WHERE ready_made = 'unheard'"))
        await db.execute(
            text("UPDATE library_connections SET ready_made_given = NULL WHERE user_id = :u"),
            {"u": user_id},
        )
        await db.commit()
    await owner.get(url)
    async with get_sessionmaker()() as db:
        given = await db.scalar(
            text("SELECT count(*) FROM radio_stations WHERE ready_made = 'unheard'")
        )
        assert given == 1

    # Two tracks last played eleven years ago (more than enough, here).
    monkeypatch.setattr(routes, "LONG_UNHEARD_ENOUGH", 2)
    routes._unheard.clear()
    async with get_sessionmaker()() as db:
        keys = list(
            await db.scalars(
                text(
                    "SELECT s.item_key FROM user_item_state s JOIN tracks t"
                    " ON t.library_id = s.library_id AND t.item_key = s.item_key"
                    " WHERE s.user_id = :u ORDER BY s.item_key LIMIT 2"
                ),
                {"u": user_id},
            )
        )
        await db.execute(
            text(
                "UPDATE user_item_state SET view_count = 3,"
                " last_viewed_at = now() - interval '11 years'"
                " WHERE user_id = :u AND item_key = ANY(:keys)"
            ),
            {"u": user_id, "keys": keys},
        )
        await db.commit()
    stations = (await owner.get(url)).json()
    unheard = stations[-1]
    assert (unheard["ready_made"], unheard["name"], unheard["source"]["kind"]) == (
        "unheard",
        "Not heard in 10 years",
        "unheard",
    )
    got = await pickers.station(owner, sid, {"source": {"kind": "unheard"}, "dj": "none"}, count=2)
    assert sorted(s["item_key"] for s in got) == sorted(keys)

    # Deleted, it stays gone.
    await owner.delete(f"{url}/{unheard['id']}", headers=CSRF)
    assert "unheard" not in [s["ready_made"] for s in (await owner.get(url)).json()]


async def test_without_the_analysis_a_station_plays_without_its_dj(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    """No analysis (none yet, or none any more): a station plays on as if it had no DJ, and
    its sound dials and instrument were at Any; the DJs on anything put nothing in. Its
    settings stay, for when there is one."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    status = (await owner.get(f"/api/libraries/{sid}/sonic")).json()
    assert (status["available"], status["analysed"]) == (False, False)
    spec = {
        "source": {"kind": "library"},
        "dj": "bridge",
        "dials": {"heavy": 2},
        "own_dials": {"bright": 2},
        "instrument": {"name": "Saxophone"},
    }
    songs = await pickers.station(owner, sid, spec, history=[300], count=3)
    # (No saxophone heard anywhere, yet it plays: three picks, and no bridge.)
    assert len(songs) == 3 and not any(s["bridge"] for s in songs)
    for name in ("bridge", "twofer", "groupie"):
        assert (await pickers.dj(owner, sid, name, 300)).songs == []

    # Analysed: the DJs are back.
    await _folder()
    results_file(tmp_path / "sonic.db", ON_THE_WAY)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    assert (await owner.get(f"/api/libraries/{sid}/sonic")).json()["analysed"] is True
    after = await pickers.dj(owner, sid, "bridge", 300, next=303)
    assert [s.item_key for s in after.songs] == [304]


async def test_in_dev_mode_a_station_says_why_it_picked_each(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dev mode (private/dev-mode.md): each pick of a station's, and why, in the DJ log."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", ON_THE_WAY)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    monkeypatch.setattr(get_settings(), "mode", "dev")
    got = await pickers.station(owner, sid, {"source": {"kind": "library"}, "dj": "arc"}, count=2)
    assert len(got) == 2
    lines = [line["text"] for line in (await owner.get("/api/dev/dj-log")).json()]
    picks = [line for line in lines if line.startswith("Radio: ")]
    assert len(picks) == 2
    assert "to start, from" in picks[0] and "the energy arc at" in picks[0]
