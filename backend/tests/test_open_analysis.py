"""The sound analysis given and taken over the open network
(humpback.federation.open_analysis)."""

from __future__ import annotations

import base64
import datetime as dt
import json
import random
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import cpu_probe, sonic_file, sonic_settings
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import _put
from humpback.db.models import NetworkAnalysis, OpenServer, TrackAnalysis
from humpback.db.models.base import utcnow
from humpback.federation import census, open_analysis, open_network, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_census import _ids
from tests.test_census import _record as _figures
from tests.test_federation import _public
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _keys, _library
from tests.test_shared_libraries import sonic_dir  # noqa: F401 - a fixture
from tests.test_sonic_file import SCHEMA

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _slow_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """No analyser in these tests, on a machine the worker timed as slow (where taking is
    offered): the slow-analyser test says what else."""

    async def slow(_db: Any) -> dict[str, Any]:
        return {"at": "2026-12-14T00:00:00+00:00", "seconds_a_track": 9.0}

    monkeypatch.setattr(cpu_probe, "found", slow)


MODELS = {"effnet_track": "effnet-a", "clap": "clap-a"}
PARANOID = "aaaaaaaa-0000-4000-8000-000000000001"
KARMA = "aaaaaaaa-0000-4000-8000-000000000002"
GLORY = "aaaaaaaa-0000-4000-8000-000000000003"
MYSTERONS = "aaaaaaaa-0000-4000-8000-000000000004"
ELSEWHERE = "aaaaaaaa-0000-4000-8000-000000000009"
URL = "/api/federation/analysis"


def _b64(numbers: list[float]) -> str:
    return base64.b64encode(np.asarray(numbers, dtype="<f2").tobytes()).decode()


def _item(numbers: list[float], audio: str, seconds: float = 1.0, **more: Any) -> dict[str, Any]:
    return {
        "audio_id": audio,
        "seconds": seconds,
        "measures": {"loudness_lufs": -9.0, "key": "A minor"},
        "styles": [["Rock---Art Rock", 0.7]],
        "numbers": {"effnet_track": _b64(numbers), "clap": _b64(numbers)},
        "anywhere": True,  # (listed whatever bucket is asked for: the test's library is small)
    } | more


async def _recordings(sid: int, **titles: str) -> dict[str, int]:
    """Give our tracks recording IDs (the test's files have none), by title."""
    keys = await _keys(sid)
    async with get_sessionmaker()() as db:
        for title, mbid in titles.items():
            await db.execute(
                text("UPDATE tracks SET mbid = :m WHERE library_id = :s AND item_key = :k"),
                {"m": mbid, "s": sid, "k": keys[title.replace("_", " ")]},
            )
        await db.commit()
    return keys


async def _stands(other: Other, **changes: Any) -> None:
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, other.id)
        assert row is not None
        row.checked = standing.EARN
        row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        for name, value in changes.items():
            setattr(row, name, value)
        await db.commit()


async def _analyser(quick: float | None = 0.4, jobs: int = 1, timed: bool = True) -> None:
    """What the worker found of the analyser (humpback.sonic_settings): its timings, or none
    (`timed` False); or no analyser at all (`quick` None)."""
    async with get_sessionmaker()() as db:
        if quick is None:
            await db.execute(
                text("DELETE FROM instance_settings WHERE key = :k"), {"k": sonic_settings.FOUND}
            )
        else:
            bench = {
                "at": "2026-12-14T00:00:00+00:00",
                "tracks": 20,
                "files": 1000,
                "jobs": jobs,
                "seconds": {"quick": quick, "good": quick * 3, "thorough": quick * 4},
            }
            await _put(
                db, sonic_settings.FOUND, {"levels": {}, "benchmark": bench if timed else None}
            )
        await db.commit()


async def _round(http: Any, me: Any) -> dict[str, int]:
    async with get_sessionmaker()() as db:
        out = await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
        for row in await db.scalars(select(OpenServer)):
            row.busy_until = None
        await db.commit()
    open_network.places = open_network.rounds.Places()
    return out


async def _rows(sid: int) -> dict[int, TrackAnalysis]:
    async with get_sessionmaker()() as db:
        found = await db.scalars(select(TrackAnalysis).where(TrackAnalysis.library_id == sid))
        return {row.item_key: row for row in found}


async def _given(sid: int) -> dict[int, str]:
    async with get_sessionmaker()() as db:
        found = await db.scalars(select(NetworkAnalysis).where(NetworkAnalysis.library_id == sid))
        return {row.item_key: row.key_id for row in found}


def _results(path: Path, tracks: dict[Path, list[float]], model: str = "effnet-a") -> None:
    """A results file of our own analyser's, with these files analysed."""
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for i, (file, numbers) in enumerate(tracks.items()):
        audio = f"flac-md5:{i:032x}"
        db.execute(
            "INSERT INTO tracks (audio_id, duration_s, sample_rate, channels, codec,"
            " analysis_version, analysed_at) VALUES (?, 1, 44100, 2, 'flac', 1, '')",
            (audio,),
        )
        db.execute("INSERT INTO files VALUES (?, 1, 1, ?)", (str(file), audio))
        db.execute("INSERT INTO measures VALUES (?, 'loudness_lufs', -7.5, NULL)", (audio,))
        for kind, by in (("effnet_track", model), ("clap", "clap-a")):
            data = np.asarray(numbers, dtype="<f2").tobytes()
            db.execute("INSERT INTO vectors VALUES (?, ?, ?, 4, 1, ?)", (audio, kind, by, data))
    db.commit()
    db.close()


async def test_an_analysis_is_taken_from_a_server_with_standing(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    keys = await _recordings(
        sid, Paranoid_Android=PARANOID, Karma_Police=KARMA, Glory_Box=GLORY, Mysterons=MYSTERONS
    )
    await _on()
    me = await _me()
    # (One network is enough in this test; the next one is about agreement.)
    monkeypatch.setattr(open_analysis, "NETWORKS", 1)
    giver = Other("Giver")
    giver.analysis = {
        "version": 1,
        "models": MODELS,
        "items": {
            PARANOID: _item([1, 0, 0, 0], "theirs:1"),
            KARMA: _item([0.9, 0.1, 0, 0], "theirs:2"),
            # Another recording's numbers under this one's name.
            GLORY: _item([0, 0, 0, 1], "theirs:3"),
            # A track of another length isn't this recording; one this server doesn't have
            # isn't asked for, and isn't kept when it's sent along all the same.
            MYSTERONS: _item([0, 1, 0, 0], "theirs:4", seconds=240.0),
            ELSEWHERE: _item([0, 0, 1, 0], "theirs:9"),
        },
        "unasked": [ELSEWHERE],
    }
    giver.census = _figures(
        giver, _ids(1, 10), analysis={"version": 1, "models": MODELS, "tracks": 5}
    )
    async with get_sessionmaker()() as db, _net(giver) as http:
        await open_network.add(db, http, me, giver.address)
        await db.commit()
    async with _net(giver) as http:
        # A server that hasn't earned standing here is asked for nothing.
        assert (await _round(http, me))["analysis"] == 0
        assert giver.analysis_asked == []
        await _stands(giver)
        # An analyser here that's quick has no use for it: nothing's asked.
        await _analyser(quick=0.4, jobs=5)
        assert (await _round(http, me))["analysis"] == 0
        assert giver.analysis_asked == []
        await _analyser(None)
        out = await _round(http, me)
    assert out["analysis"] == 3
    asked = [a for a in giver.analysis_asked if "want" in a]
    assert sorted(asked[0]["want"]) == [PARANOID, KARMA, GLORY]
    assert asked[0]["models"] == {}  # (nothing of our own yet: any model will do)
    rows = await _rows(sid)
    assert set(rows) == {keys["Paranoid Android"], keys["Karma Police"], keys["Glory Box"]}
    paranoid = rows[keys["Paranoid Android"]]
    assert paranoid.audio_id == "theirs:1"
    assert paranoid.measures == {"loudness_lufs": -9.0, "key": "A minor"}
    assert await _given(sid) == dict.fromkeys(rows, giver.id)

    # It works with no analyser here: what sounds alike goes by the given numbers, and this
    # server goes by the giver's models from now on.
    async with get_sessionmaker()() as db:
        data_dir = get_settings().data_dir
        assert await sonic_file.read(db, tmp_path / "none.db", data_dir) == {}
        near = await sonic_file.sounds_like(
            db, data_dir, sid, keys["Paranoid Android"], "effnet_track", 5
        )
        assert near[0][0] == keys["Karma Police"]
        own = await open_analysis.own_library.find(db)
        assert own is not None
        assert await open_analysis.ours(db, data_dir, own) == (1, MODELS)
    seen = (await owner.get(URL)).json()
    assert (seen["give"], seen["take"], seen["taken"], seen["wanted"]) == (True, True, 3, 1)
    assert seen["offers"] == [
        {"version": 1, "models": MODELS, "servers": 1, "tracks": 5, "ours": True}
    ]

    # A server that analysed another way isn't asked.
    other = Other("Other")
    other.analysis = {"version": 1, "models": MODELS | {"effnet_track": "effnet-b"}, "items": {}}
    other.census = _figures(
        other, _ids(1, 10), analysis={"version": 1, "models": other.analysis["models"], "tracks": 9}
    )
    async with get_sessionmaker()() as db, _net(other, giver) as http:
        await open_network.add(db, http, me, other.address)
        await db.commit()
    await _stands(other)
    async with _net(other, giver) as http:
        await _round(http, me)
    assert other.analysis_asked == []

    # Our own analyser gets to the tracks: its analysis takes the place of what was given,
    # and what was given is held up against it. Paranoid Android's numbers were right;
    # Glory Box's were some other music's.
    monkeypatch.setattr(open_analysis, "LEAST_OTHERS", 2)
    album = folder / "Radiohead" / "OK Computer"
    dummy = folder / "Portishead" / "Dummy"
    _results(
        tmp_path / "sonic.db",
        {
            album / "02 Paranoid Android.flac": [1, 0.05, 0, 0],
            dummy / "11 Glory Box.flac": [0, 1, 0, 0],
            dummy / "01 Mysterons.flac": [0, 0.9, 0.2, 0],
            dummy / "11 Glory Box (copy).flac": [0.1, 0.8, 0.3, 0],
        },
    )
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    rows = await _rows(sid)
    assert rows[keys["Paranoid Android"]].audio_id.startswith("flac-md5:")
    assert rows[keys["Paranoid Android"]].measures == {"loudness_lufs": -7.5}
    assert rows[keys["Karma Police"]].audio_id == "theirs:2"  # (not heard here yet: it stays)
    assert await _given(sid) == {keys["Karma Police"]: giver.id}
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, giver.id)
        assert row is not None
        assert (row.checked, row.mismatches) == (standing.EARN + 2, 1)
        assert row.evidence[0]["key"] == "analysis:theirs:3"

    # A server stopped has what it gave taken out.
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, giver.id)
        assert row is not None
        await standing.stop(db, row, utcnow())
        await db.commit()
    assert await _given(sid) == {}
    assert keys["Karma Police"] not in await _rows(sid)

    # Taking turned off: nothing more is asked for.
    put = await owner.put(URL, json={"take": False}, headers=CSRF)
    assert put.status_code == 200 and put.json()["take"] is False


async def test_with_no_analysis_of_our_own_three_networks_must_agree(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    sonic_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server that has analysed nothing can't check what it's given, so it holds each
    server's numbers apart until servers on three unrelated networks gave numbers alike;
    a server saying something else isn't believed, and can't put its numbers in another's
    place by using the same audio id."""
    from humpback.db.models import NetworkAnalysisOffer

    _owner, _mine, sid = await _library(app, plex, folder)
    keys = await _recordings(sid, Paranoid_Android=PARANOID, Karma_Police=KARMA)
    await _on()
    me = await _me()
    others = [Other(name) for name in ("One", "Two", "Liar", "Three")]
    one, two, liar, three = others
    nets = {o.address: f"10.{n}.0.0/16" for n, o in enumerate(others)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    for other, paranoid, karma in (
        (one, [1, 0, 0, 0], [0, 1, 0, 0]),
        (two, [0.98, 0.05, 0, 0], [0, 1, 0.02, 0]),
        (liar, [0, 0, 0, 1], [0, 0, 1, 0]),
        (three, [0.99, 0, 0.04, 0], [0, 0, 0, 1]),
    ):
        other.analysis = {
            "version": 1,
            "models": MODELS,
            # (The same audio id from all of them: the very same file.)
            "items": {PARANOID: _item(paranoid, "same:1"), KARMA: _item(karma, "same:2")},
        }
        other.census = _figures(
            other, _ids(1, 10), analysis={"version": 1, "models": MODELS, "tracks": 2}
        )

    async def offers() -> dict[int, set[str]]:
        async with get_sessionmaker()() as db:
            out: dict[int, set[str]] = {}
            for row in await db.scalars(select(NetworkAnalysisOffer)):
                out.setdefault(row.item_key, set()).add(row.key_id)
            return out

    async with get_sessionmaker()() as db, _net(one, two, liar) as http:
        for other in (one, two, liar):
            await open_network.add(db, http, me, other.address)
        await db.commit()
    for other in (one, two, liar):
        await _stands(other)

    async def takes(*asked: Other) -> int:
        """Each server asked as after a meeting."""
        rng = random.Random(1)  # noqa: S311
        got = 0
        async with _net(*others) as http:
            for other in asked:
                async with get_sessionmaker()() as db:
                    row = await db.get(OpenServer, other.id)
                    assert row is not None
                    got += await open_analysis.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
        return got

    async def meets() -> int:
        """Rounds, so each server's record of itself is here."""
        got = 0
        async with _net(*others) as http:
            for seed in range(8):  # (two neighbours a round: others with another seed)
                async with get_sessionmaker()() as db:
                    out = await open_network.round_(
                        db,
                        http,
                        get_settings(),
                        me,
                        random.Random(seed),  # noqa: S311
                    )
                    for row in await db.scalars(select(OpenServer)):
                        row.busy_until = None
                    await db.commit()
                open_network.places = open_network.rounds.Places()
                got += out["analysis"]
        return got

    assert await meets() + await takes(one, two, liar) == 0
    # Three servers gave, but only two alike: held, and nothing goes by it.
    assert await _rows(sid) == {}
    held = await offers()
    assert held[keys["Paranoid Android"]] == {one.id, two.id, liar.id}

    # A third network gives numbers like the first two's for one track: that one is
    # believed, with the numbers most like the others'. The other track stays held.
    async with get_sessionmaker()() as db, _net(*others) as http:
        await open_network.add(db, http, me, three.address)
        await db.commit()
    await _stands(three)
    assert await meets() + await takes(three) == 1
    rows = await _rows(sid)
    assert set(rows) == {keys["Paranoid Android"]}
    assert rows[keys["Paranoid Android"]].audio_id == "same:1"
    assert (await _given(sid))[keys["Paranoid Android"]] in {one.id, two.id, three.id}
    held = await offers()
    assert set(held) == {keys["Karma Police"]}
    numbers = sonic_file.network_numbers(
        sonic_file.network_file(get_settings().data_dir), "effnet_track", ["same:1"]
    )
    assert numbers["same:1"][1][0] > 0.9  # (not the liar's)

    # Two servers on one network count once.
    nets[three.address] = nets[one.address]
    async with get_sessionmaker()() as db:
        own = await open_analysis.own_library.find(db)
        assert own is not None
        assert await open_analysis.agree(db, get_settings().data_dir, own) == 0


async def test_taking_is_only_offered_to_a_slow_analyser(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, _sid = await _library(app, plex, folder)
    seen = (await owner.get(URL)).json()
    assert (seen["offered"], seen["seconds_a_track"]) == (True, 9.0)  # (no analyser; timed slow)
    # No analyser, and this machine not timed yet: not offered till it's known to be slow.
    monkeypatch.undo()
    assert (await owner.get(URL)).json()["offered"] is False
    # Timed by the worker: a quick machine (its timing is made smaller here).
    monkeypatch.setattr(cpu_probe, "probe", lambda: 0.4)
    async with get_sessionmaker()() as db:
        assert await cpu_probe.due(db)
        timed = await cpu_probe.measure(db)
        await db.commit()
        assert not await cpu_probe.due(db)
    assert timed["seconds_a_track"] == round(0.4 * cpu_probe.CALIBRATION / timed["jobs"], 3)
    seen = (await owner.get(URL)).json()
    assert (seen["offered"], seen["seconds_a_track"]) == (False, round(timed["seconds_a_track"], 2))

    # An analyser here goes by its own timing; till it has one, not offered.
    await _analyser(timed=False)
    assert (await owner.get(URL)).json()["offered"] is False
    # Quick: half a second a track at the quick level, five at once.
    await _analyser(quick=0.5, jobs=5)
    seen = (await owner.get(URL)).json()
    assert (seen["offered"], seen["seconds_a_track"], seen["wanted"]) == (False, 0.1, 0)
    # A slow machine: twelve seconds a track, two at once.
    await _analyser(quick=12.0, jobs=2)
    seen = (await owner.get(URL)).json()
    assert (seen["offered"], seen["seconds_a_track"]) == (True, 6.0)
    # ...unless it's told to do more at once.
    async with get_sessionmaker()() as db:
        await sonic_settings.choose(db, jobs=4)
        await db.commit()
    assert (await owner.get(URL)).json()["offered"] is False


async def test_this_server_gives_its_own_analysis(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    tmp_path: Path,
    sonic_dir: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _recordings(sid, Paranoid_Android=PARANOID, Karma_Police=KARMA)
    album = folder / "Radiohead" / "OK Computer"
    _results(
        tmp_path / "sonic.db",
        {
            album / "02 Paranoid Android.flac": [1, 0, 0, 0],
            album / "06 Karma Police.flac": [0, 1, 0, 0],
        },
    )
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    me = await _me()
    asker = Other("Asker")

    async def ask(**more: Any) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), **more}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=open_analysis.PATH, body=body,
            to=me.id,
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            open_analysis.PATH,
            content=body,
            headers={**headers, "content-type": "application/json"},
        )

    assert (await ask(bucket=1)).status_code == 404  # (not in the open network)
    await _on()

    # Its record of itself says what it has.
    async with get_sessionmaker()() as db:
        record = json.loads((await census.make(db, me))["record"])
        await db.commit()
    assert record["analysis"] == {
        "version": 1,
        "models": {"effnet_track": "effnet-a", "clap": "clap-a"},
        "tracks": 2,
    }

    # The recordings of a bucket it has analysed, and nothing of the other buckets.
    which = open_analysis.bucket(PARANOID)
    listed = (await ask(bucket=which)).json()
    assert listed["models"] == record["analysis"]["models"]
    assert [PARANOID, 1.0] in listed["items"]
    assert all(open_analysis.bucket(mbid) == which for mbid, _ in listed["items"])
    assert (await ask()).status_code == 400
    assert (await ask(bucket=1, want=[PARANOID])).status_code == 400

    # The analysis of the ones asked for.
    got = (await ask(want=[PARANOID, ELSEWHERE])).json()
    (item,) = got["items"]
    assert item["id"] == PARANOID and item["measures"] == {"loudness_lufs": -7.5}
    numbers = np.frombuffer(base64.b64decode(item["numbers"]["effnet_track"]), dtype="<f2")
    assert numbers.tolist() == [1, 0, 0, 0]
    # An asker that goes by another model for a kind gets none of that kind.
    got = (await ask(want=[PARANOID], models={"effnet_track": "effnet-b"})).json()
    assert set(got["items"][0]["numbers"]) == {"clap"}

    # Giving turned off: nothing is given, and the record no longer says there's any.
    assert (await owner.put(URL, json={"give": False}, headers=CSRF)).json()["give"] is False
    assert (await ask(bucket=which)).status_code == 404
    async with get_sessionmaker()() as db:
        assert "analysis" not in json.loads((await census.make(db, me))["record"])
        await db.commit()
