"""Server stats (humpback.server_stats): what each process counts and writes every minute, what
each player is playing and how it's sent, and the page's numbers, for admins only."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.db import get_sessionmaker
from humpback.db.models import (
    LibraryConnection,
    Listen,
    NowPlaying,
    ServerSample,
    ShareLink,
    SharePlayStart,
    ShareVisitor,
    StreamUse,
    Track,
    User,
)
from humpback.server_stats import counting, machine, overview, playing
from tests.fakes import CSRF, FakePlex
from tests.own import signed_in
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import HEAD, PLAYER, _keys, _library


@pytest.fixture(autouse=True)
def nothing_counted() -> None:
    counting._sent = 0
    counting._by_person.clear()
    counting._cloudflare, counting._edge = 0, None
    for timings in counting._timings.values():
        timings.clear()


# --- reading the machine ---------------------------------------------------------------------


def test_the_machine_is_read_from_linux_own_numbers(tmp_path: Path) -> None:
    proc, cgroup = tmp_path / "proc", tmp_path / "cgroup"
    proc.mkdir()
    cgroup.mkdir()
    (proc / "stat").write_text("cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 2 3 4\n")
    (proc / "meminfo").write_text("MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n")
    (cgroup / "cpu.stat").write_text("usage_usec 5000000\nuser_usec 4000000\n")
    (cgroup / "memory.current").write_text("3000\n")
    (cgroup / "memory.stat").write_text("anon 2000\ninactive_file 1000\n")

    before = machine.cpu_times(proc)
    assert before == (200, 1000)  # (idle and waiting aren't busy)
    assert machine.busy_share(before, (700, 2000)) == 50.0
    assert machine.busy_share(before, before) is None
    assert machine.memory(proc) == (600 * 1024, 1000 * 1024)
    assert machine.own_cpu_usec(cgroup) == 5_000_000
    assert machine.own_memory(cgroup) == 2000  # (without the cache it could give back)
    one_core = 100 / machine.cores()
    assert machine.own_share((0, 10.0), (1_000_000, 11.0)) == round(one_core, 1)

    # The cores the container may use: all of them, or its share of the machine's time.
    assert machine.own_cores(cgroup) == machine.cores()
    (cgroup / "cpu.max").write_text("max 100000\n")
    assert machine.own_cores(cgroup) == machine.cores()
    (cgroup / "cpu.max").write_text("150000 100000\n")
    assert machine.own_cores(cgroup) == min(2, machine.cores())

    # Not Linux, or no cgroup v2: nothing to say.
    nowhere = tmp_path / "nowhere"
    assert machine.cpu_times(nowhere) is None and machine.memory(nowhere) is None
    assert machine.own_cpu_usec(nowhere) is None and machine.own_memory(nowhere) is None


def test_the_analyser_is_read_from_the_file_beside_its_results(tmp_path: Path) -> None:
    assert counting.analyser_usage(tmp_path) is None
    now = dt.datetime.now(dt.UTC)
    said = {"at": now.isoformat(), "cpu": 40.5, "memory": 900, "left": 12}
    (tmp_path / "usage.json").write_text(json.dumps(said))
    assert counting.analyser_usage(tmp_path) == said
    # Not written for a while: it isn't running.
    said["at"] = (now - dt.timedelta(minutes=10)).isoformat()
    (tmp_path / "usage.json").write_text(json.dumps(said))
    assert counting.analyser_usage(tmp_path) is None
    (tmp_path / "usage.json").write_text("{not json")
    assert counting.analyser_usage(tmp_path) is None


# --- counting ------------------------------------------------------------------------------


@pytest.mark.db
async def test_each_minute_what_was_counted_is_added_up(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    await signed_in(app)
    async with get_sessionmaker()() as db:
        me = await db.scalar(select(User.id))
    assert me is not None
    monkeypatch.setattr(counting, "_part", "web")

    counting.sent(me, 1000)
    counting.sent(None, 500)  # (a public link's listener: in all, but nobody's)
    for ms in range(1, 21):
        counting.took("database", float(ms))
    counting.took("media", 30.0)
    counting.through_cloudflare("8f2c1a9b4e6d7f01-arn")
    counting.through_cloudflare("8f2c1a9b4e6d7f02-ARN")
    now = dt.datetime.now(dt.UTC).replace(second=30, microsecond=0)
    async with get_sessionmaker()() as db:
        old = now - dt.timedelta(days=4)
        db.add(ServerSample(at=old, part="web", sent=1))
        await db.commit()
        await counting.write(db, now)
        # Another web process, the same minute: counts added together.
        counting.sent(me, 24)
        await counting.write(db, now)
        rows = {s.part: s for s in await db.scalars(select(ServerSample))}
        used = list(await db.scalars(select(StreamUse)))
    assert set(rows) == {"web", "database", "media", "cloudflare"}  # (older than 3 days: gone)
    assert rows["web"].sent == 1524 and rows["web"].at == now.replace(second=0)
    # (The database's timings: these and the test's own queries.)
    assert rows["database"].typical_ms is not None and rows["database"].slow_ms is not None
    assert counting._percentiles([float(ms) for ms in range(1, 21)]) == (10.5, 19.0)
    assert counting._percentiles([]) == (None, None)
    assert rows["media"].typical_ms == 30.0
    assert (rows["cloudflare"].requests, rows["cloudflare"].note) == (2, "ARN")
    assert [(u.user_id, u.bytes) for u in used] == [(me, 1024)]

    # The worker's long jobs aren't timed.
    monkeypatch.setattr(counting, "_part", "worker")
    counting._timings["database"].clear()
    counting.took("database", 5000.0)
    assert not counting._timings["database"]


# --- playing now ---------------------------------------------------------------------------


def test_what_a_track_was_sent_as() -> None:
    track = Track(file_format="flac", file_size=30_000_000, duration_ms=240_000)
    hires = {"codec": "flac", "bits": 24, "sample_rate": 96000, "bitrate": 3000}
    assert overview.quality(None, hires, track).model_dump() == {
        "original": True,
        "text": "FLAC 24-bit/96 kHz",
        "source": None,
        "kbps": 3000,
    }
    aac = overview.quality("aac256", hires, track)
    assert (aac.original, aac.text, aac.source, aac.kbps) == (
        False,
        "AAC 256 kbps",
        "FLAC 24-bit/96 kHz",
        256,
    )
    cd = overview.quality("cd44", hires, track)
    assert cd.text == "CD quality (FLAC 16-bit/44.1 kHz)" and cd.kbps == 919
    mp3 = {"codec": "mp3", "bitrate": 320, "sample_rate": 44100}
    assert overview.file_text(mp3, None) == "MP3 320 kbps"
    assert overview.file_text({}, "ogg") == "OGG"
    assert overview.file_text(None, None) is None
    # Nothing known of the file but its size: its bitrate from that.
    assert overview.quality(None, None, track).kbps == 1000


@pytest.mark.db
async def test_admins_see_what_each_player_is_playing(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    made = await owner.post(
        f"{base}/queues", json={"kind": "songs", "item_keys": [keys["Karma Police"]]}, headers=HEAD
    )
    assert made.status_code == 200, made.text
    queue = made.json()
    item = queue["items"][0]

    async def tell(state: str, at: int) -> None:
        told = await owner.post(
            f"{base}/timeline",
            json={
                "queue_id": queue["queue_id"],
                "item_id": item["item_id"],
                "item_key": keys["Karma Police"],
                "state": state,
                "time_ms": at,
                "duration_ms": 264000,
            },
            headers=HEAD,
        )
        assert told.status_code == 200, told.text

    # Nothing playing yet; a stream before the player says anything (a preload) isn't one.
    stream = f"{base}/tracks/{keys['Karma Police']}/stream"
    assert (await owner.get(stream, params={"player": PLAYER})).status_code == 200
    assert (await owner.get("/api/server-stats")).json()["playing"] == []
    assert (await owner.get("/api/server-stats/streams")).json() == {"streams": 0, "others": 0}

    await tell("playing", 1000)
    got = await owner.get(stream, params={"player": PLAYER, "t": "aac128"})
    assert got.status_code == 200, got.text
    stats = (await owner.get("/api/server-stats")).json()
    [now] = stats["playing"]
    assert (now["username"], now["title"], now["artist"]) == ("owner", "Karma Police", "Radiohead")
    assert (now["album"], now["state"], now["duration_ms"]) == ("OK Computer", "playing", 264000)
    assert now["position_ms"] >= 1000 and now["player"] == PLAYER
    assert now["quality"]["text"] == "AAC 128 kbps" and not now["quality"]["original"]
    assert now["quality"]["source"].startswith("FLAC 16-bit/44.1 kHz")
    assert now["network"] in ("lan", None)
    assert stats["streams"] == 1 and stats["kbps"] == 128
    assert {p["part"] for p in stats["parts"]} >= {"database", "media"}
    # (The owner's own: the header's icon doesn't beat for it.)
    assert (await owner.get("/api/server-stats/streams")).json() == {"streams": 1, "others": 0}
    async with get_sessionmaker()() as db:  # (as another admin sees it)
        assert await overview.stream_count(db, user_id=None) == (1, 1)

    # Sent as the file is, and paused: shown, but not a stream.
    assert (await owner.get(stream, params={"player": PLAYER})).status_code == 200
    await tell("paused", 5000)
    stats = (await owner.get("/api/server-stats")).json()
    [now] = stats["playing"]
    assert now["state"] == "paused" and now["position_ms"] == 5000
    assert now["quality"]["original"] and now["quality"]["text"] == "FLAC 16-bit/44.1 kHz"
    assert stats["streams"] == 0

    # Someone who isn't an admin sees none of it.
    friend = await signed_in(app, "friend", admin=owner)
    for path in ("", "/streams", "/history", "/top"):
        assert (await friend.get(f"/api/server-stats{path}")).status_code == 403


@pytest.mark.db
async def test_another_player_can_carry_on_where_one_is(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    made = await owner.post(
        f"{base}/queues",
        json={"kind": "songs", "item_keys": [keys["Karma Police"], keys["Paranoid Android"]]},
        headers=HEAD,
    )
    assert made.status_code == 200, made.text
    queue = made.json()
    second = queue["items"][1]
    phone = {**CSRF, "X-Humpback-Player": "phone-0001"}

    # Nothing anywhere else yet.
    assert (await owner.get(f"{base}/elsewhere", headers=phone)).json() == []

    told = await owner.post(
        f"{base}/timeline",
        json={
            "queue_id": queue["queue_id"],
            "item_id": second["item_id"],
            "item_key": keys["Paranoid Android"],
            "state": "paused",
            "time_ms": 61000,
            "duration_ms": 284000,
        },
        headers=HEAD,
    )
    assert told.status_code == 200, told.text

    # The phone sees the browser's place; the browser doesn't see itself.
    [there] = (await owner.get(f"{base}/elsewhere", headers=phone)).json()
    assert (there["player"], there["queue_id"], there["item_id"]) == (
        PLAYER,
        queue["queue_id"],
        second["item_id"],
    )
    assert (there["title"], there["artist"], there["album"]) == (
        "Paranoid Android",
        "Radiohead",
        "OK Computer",
    )
    assert (there["position_ms"], there["playing"]) == (61000, False)
    assert (await owner.get(f"{base}/elsewhere", headers=HEAD)).json() == []

    # Someone else's players aren't yours.
    friend = await signed_in(app, "friend", admin=owner)
    theirs = await friend.get(f"{base}/elsewhere", headers=phone)
    assert theirs.status_code in (403, 404) or theirs.json() == []


@pytest.mark.db
async def test_a_player_that_stops_saying_anything_has_stopped(app: FastAPI) -> None:
    await signed_in(app)
    async with get_sessionmaker()() as db:
        me = await db.scalar(select(User.id))
        assert me is not None
        now = dt.datetime.now(dt.UTC)
        for player, state, ago, subsonic, duration in (
            ("quiet", "playing", 90, False, 300_000),  # (silent too long)
            ("talking", "playing", 20, False, 300_000),
            ("resting", "paused", 300, False, 300_000),
            ("long-paused", "paused", 900, False, 300_000),
            ("subsonic:Amperfy", "playing", 200, True, 240_000),  # (still in its track)
            ("subsonic:Feishin", "playing", 200, True, 120_000),  # (its track is over)
            ("done", "stopped", 5, False, 300_000),
        ):
            db.add(
                NowPlaying(
                    user_id=me,
                    player=player,
                    item_key=1,
                    state=state,
                    position_ms=1000,
                    duration_ms=duration,
                    reported_at=now - dt.timedelta(seconds=ago),
                    subsonic=subsonic,
                    streams={},
                )
            )
        await db.commit()
        live = await playing.live(db, now)
    assert [r.player for r in live] == ["subsonic:Amperfy", "talking", "resting"]
    amperfy, talking, resting = live
    assert playing.position(amperfy, now) == 201_000
    assert playing.position(resting, now) == 1000  # (paused: where it said)
    talking.duration_ms = 10_000
    assert playing.position(talking, now) == 10_000  # (never past the end)


# --- public links, history, top listeners -------------------------------------------------


@pytest.mark.db
async def test_public_links_being_played(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    async with get_sessionmaker()() as db:
        me, conn = (await db.execute(select(LibraryConnection.user_id, LibraryConnection.id))).one()
        link = ShareLink(
            token_hash="a" * 64,
            token_enc="x",
            user_id=me,
            connection_id=conn,
            kind="song",
            item_key=keys["Karma Police"],
            title="Karma Police",
            subtitle="Radiohead",
            plays=7,
        )
        db.add(link)
        await db.flush()
        now = dt.datetime.now(dt.UTC)
        for visitor, ago, country in (("v1", 60, "NO"), ("v2", 120, "SE"), ("v3", 3600, "DK")):
            db.add(
                SharePlayStart(
                    link_id=link.id,
                    track=0,
                    visitor=visitor,
                    started_at=now - dt.timedelta(seconds=ago),
                )
            )
            db.add(ShareVisitor(link_id=link.id, visitor=visitor, country_code=country))
        await db.commit()
    stats = (await owner.get("/api/server-stats")).json()
    [playing_link] = stats["links"]
    assert (playing_link["title"], playing_link["maker"], playing_link["plays"]) == (
        "Karma Police",
        "owner",
        7,
    )
    # (Who started a track in the last ten minutes.)
    assert playing_link["listening"] == 2 and playing_link["countries"] == ["NO", "SE"]
    assert stats["streams"] == 2
    assert (await owner.get("/api/server-stats/streams")).json() == {"streams": 2, "others": 2}


@pytest.mark.db
async def test_the_machine_over_each_span(app: FastAPI) -> None:
    owner = await signed_in(app)
    now = dt.datetime(2026, 12, 20, 12, 7, tzinfo=dt.UTC)
    async with get_sessionmaker()() as db:
        for minute, cpu, memory, sent in ((0, 10.0, 100, 0), (2, 30.0, 300, 0), (6, 50.0, 500, 0)):
            at = now.replace(minute=minute)
            db.add(
                ServerSample(
                    at=at, part="machine", cpu=cpu, memory=memory, memory_total=1000, sent=sent
                )
            )
        db.add(ServerSample(at=now.replace(minute=1), part="web", sent=7_500_000))
        await db.commit()
        got = await overview.history(db, now=now)
    assert len(got.at) == 288 and got.at[-1] == now.replace(minute=5).isoformat()
    assert got.cpu[-2:] == [20.0, 50.0] and got.memory[-2:] == [200, 500]
    assert got.cpu[0] is None and got.memory_total == 1000
    # 7.5 MB in five minutes: 0.2 Mbit a second.
    assert got.mbps[-2:] == [0.2, 0.0] and got.mbps[0] is None
    assert (await owner.get("/api/server-stats/history")).status_code == 200

    # The last five minutes: a minute a point.
    async with get_sessionmaker()() as db:
        got = await overview.history(db, "5m", now)
    assert got.at[0] == now.replace(minute=3).isoformat()
    assert got.at[-1] == now.isoformat()
    assert got.cpu == [None, None, None, 50.0, None]
    assert got.mbps == [None, None, None, 0.0, None]
    # Seven days: an hour a point, this hour's minutes in its last.
    async with get_sessionmaker()() as db:
        got = await overview.history(db, "7d", now)
    assert len(got.at) == 168 and got.at[-1] == now.replace(minute=0).isoformat()
    assert got.cpu[-1] == 30.0 and got.cpu[-2] is None
    # 7.5 MB in an hour.
    assert got.mbps[-1] == round(7_500_000 * 8 / 3600 / 1e6, 2)
    week = await owner.get("/api/server-stats/history", params={"span": "7d"})
    assert len(week.json()["at"]) == 168
    assert (await owner.get("/api/server-stats/history", params={"span": "2d"})).status_code == 422


@pytest.mark.db
async def test_the_top_listeners(app: FastAPI) -> None:
    owner = await signed_in(app)
    await signed_in(app, "friend", admin=owner)
    async with get_sessionmaker()() as db:
        ids = dict((await db.execute(select(User.username, User.id))).all())
        now = dt.datetime.now(dt.UTC)

        def heard(who: str, artist: str, days: int, duplicate: int | None = None) -> Listen:
            return Listen(
                user_id=ids[who],
                listened_at=now - dt.timedelta(days=days, minutes=1),
                source="lastfm" if duplicate else "own",
                artist_name=artist,
                track_name="A track",
                artist_key=artist.lower(),
                track_key="a track",
                duration_ms=1_800_000,
                duplicate_of=duplicate,
            )

        first = heard("friend", "Portishead", 1)
        db.add(first)
        await db.flush()
        db.add_all(
            [
                heard("friend", "Portishead", 2),
                heard("friend", "Radiohead", 3),
                heard("friend", "Portishead", 1, duplicate=first.id),  # (counted once)
                heard("owner", "Radiohead", 1),
                heard("owner", "Radiohead", 40),
                StreamUse(day=now.date(), user_id=ids["owner"], bytes=9000),
                StreamUse(day=(now - dt.timedelta(days=60)).date(), user_id=ids["owner"], bytes=1),
            ]
        )
        await db.commit()
    week = (await owner.get("/api/server-stats/top", params={"period": "7"})).json()
    assert [
        (t["username"], t["scrobbles"], t["hours"], t["sent"], t["top_artist"]) for t in week
    ] == [
        ("friend", 3, 1.5, 0, "Portishead"),
        ("owner", 1, 0.5, 9000, "Radiohead"),
    ]
    # Two of the friend's three scrobbles were Portishead's (the duplicate not counted).
    assert [t["top_artist_share"] for t in week] == [0.667, 1.0]
    ever = (await owner.get("/api/server-stats/top", params={"period": "all"})).json()
    assert [(t["username"], t["scrobbles"], t["sent"]) for t in ever] == [
        ("friend", 3, 0),
        ("owner", 2, 9001),
    ]
    assert (await owner.get("/api/server-stats/top", params={"period": "year"})).status_code == 422


# --- what's outside: Tailscale, cloudflared, and the media service's files open ------------


@pytest.mark.db
async def test_files_open_tailscale_and_the_tunnel_are_written_by_the_web_app(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback import tailscale
    from humpback.config import get_settings

    monkeypatch.setattr(counting, "_part", "web")
    monkeypatch.setattr(tailscale, "available", lambda _settings: True)
    sent = {"Peer": {"a": {"TxBytes": 5000}, "b": {"TxBytes": 2000}, "c": {}}}

    async def status(_settings: object) -> dict[str, object]:
        return sent

    monkeypatch.setattr(tailscale, "raw_status", status)
    monkeypatch.setattr(get_settings(), "cloudflared_metrics_url", "http://cloudflared.test:2000")
    ready = plex.router.get("http://cloudflared.test:2000/ready")
    ready.mock(return_value=httpx.Response(200, json={"status": 200, "readyConnections": 4}))
    plex.router.get("http://cloudflared.test:2000/metrics").mock(
        return_value=httpx.Response(
            200,
            text="# HELP quic_client_sent_bytes Bytes sent\n"
            'quic_client_sent_bytes{conn_index="0"} 1500\n'
            'quic_client_sent_bytes{conn_index="1"} 500\n'
            'quic_client_receive_bytes{conn_index="0"} 250\n'
            "cloudflared_tunnel_total_requests 9\n",
        )
    )

    now = dt.datetime.now(dt.UTC).replace(second=30, microsecond=0)
    async with get_sessionmaker()() as db:
        with counting.file_open(), counting.file_open():
            await counting.write(db, now)
        rows = {s.part: s for s in await db.scalars(select(ServerSample))}
        assert rows["media"].open == 2
        assert rows["tailscale"].total == 7000
        assert rows["cloudflared"].connections == 4
        assert rows["cloudflared"].total == 1500 + 500 + 250
        # Closed again; the tunnel down (cloudflared says so with a 503); Tailscale not there.
        ready.mock(return_value=httpx.Response(503, json={"status": 503, "readyConnections": 0}))
        monkeypatch.setattr(tailscale, "available", lambda _settings: False)
        later = now + dt.timedelta(minutes=1)
        await counting.write(db, later)
        rows = {
            s.part: s
            for s in await db.scalars(
                select(ServerSample).where(ServerSample.at == later.replace(second=0))
            )
        }
    assert rows["media"].open == 0 and rows["cloudflared"].connections == 0
    assert "tailscale" not in rows
    # Not running at all: no row.
    ready.mock(side_effect=httpx.ConnectError("no cloudflared"))
    assert await counting._cloudflared() is None


@pytest.mark.db
async def test_what_tailscale_sent_today(app: FastAPI) -> None:
    await signed_in(app)
    midnight = dt.datetime(2026, 12, 20, tzinfo=dt.UTC)
    async with get_sessionmaker()() as db:
        assert await overview.total_since(db, "tailscale", midnight) is None
        # Before midnight (the start of today's count), then on; it started again at 00:03.
        for minute, total in ((-1, 900), (1, 1000), (2, 1500), (3, 200), (4, 700)):
            at = midnight + dt.timedelta(minutes=minute)
            db.add(ServerSample(at=at, part="tailscale", total=total))
        db.add(ServerSample(at=midnight - dt.timedelta(hours=2), part="tailscale", total=10))
        await db.commit()
        assert await overview.total_since(db, "tailscale", midnight) == 100 + 500 + 200 + 500


@pytest.mark.db
async def test_the_page_shows_files_open_and_the_tunnel(app: FastAPI) -> None:
    owner = await signed_in(app)
    now = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0)
    async with get_sessionmaker()() as db:
        db.add(ServerSample(at=now, part="media", typical_ms=12.0, open=3))
        db.add(ServerSample(at=now, part="cloudflared", connections=4))
        await db.commit()
    parts = {p["part"]: p for p in (await owner.get("/api/server-stats")).json()["parts"]}
    assert parts["media"]["files_open"] == 3
    # The tunnel's up, though nothing has come through it yet.
    assert (parts["cloudflare"]["tunnel"], parts["cloudflare"]["connections"]) == (True, 4)
    assert parts["cloudflare"]["requests"] == 0
