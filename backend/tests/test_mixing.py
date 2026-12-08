"""The DJ's ear for key and tempo: which track follows another well, and the radio's picks
leaning that way."""

from __future__ import annotations

import random
from collections import Counter

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from plekstender.db import get_sessionmaker
from plekstender.db.models import TrackAnalysis, UserServer
from plekstender.player.mixing import MOST, Mix, follows, key_fit, mix, mixes, tempo_fit
from plekstender.player.radio import _choose
from plekstender.playlists.builder import Song
from plekstender.playlists.definition import Dials
from tests.fakes import FakePlex
from tests.test_sync import owner_with_library


def test_keys_that_go_together() -> None:
    sure = (0.9, 120.0, 0.6)
    c, a_minor = mix("C", "major", *sure), mix("A", "minor", *sure)
    g, d, f_sharp = mix("G", "major", *sure), mix("D", "major", *sure), mix("F#", "major", *sure)
    assert c.wheel == a_minor.wheel  # relatives share their notes
    assert key_fit(c, c) == key_fit(c, a_minor) == 1.0
    assert key_fit(c, g) == key_fit(g, c) == key_fit(g, d) == 0.7  # a fifth either way
    assert key_fit(c, mix("F", "major", *sure)) == key_fit(a_minor, mix("E", "minor", *sure)) == 0.7
    assert key_fit(c, d) == key_fit(c, f_sharp) == 0.0
    # Less sure of either key: less of a fit; not sure at all, or not known: none.
    half = mix("C", "major", 0.675, 120.0, 0.6)
    assert key_fit(c, half) == pytest.approx(0.5)
    assert key_fit(c, mix("C", "major", 0.4, 120.0, 0.6)) == 0.0
    assert key_fit(c, mix(None, None, None, 120.0, 0.6)) == 0.0
    assert mix("H", "major", 0.9, None, None) == Mix()


def test_tempos_that_go_together() -> None:
    def at(bpm: float, strength: float = 0.6) -> Mix:
        return mix("C", "major", 0.9, bpm, strength)

    assert tempo_fit(at(120), at(120)) == 1.0
    # Half and double time count as the same (the measurement mixes them up itself).
    assert tempo_fit(at(120), at(60)) == tempo_fit(at(70), at(140)) == pytest.approx(1.0)
    assert 0.4 < tempo_fit(at(120), at(124.8)) < 0.6  # 4% off: about half
    assert tempo_fit(at(120), at(131)) == tempo_fit(at(120), at(90)) == 0.0
    assert tempo_fit(at(120), at(120, 0.3)) == pytest.approx(0.5)  # a beat less sure
    assert tempo_fit(at(120), mix("C", "major", 0.9, None, None)) == 0.0


def test_what_follows_is_likelier_never_ruled_out() -> None:
    last = mix("A", "minor", 0.9, 120.0, 0.6)
    assert follows(last, mix("C", "major", 0.9, 60.0, 0.6)) == pytest.approx(MOST**2)
    assert follows(last, mix("C", "major", 0.9, 97.0, 0.6)) == pytest.approx(MOST)
    assert follows(last, mix("F#", "major", 0.9, 97.0, 0.6)) == 1.0
    assert follows(last, None) == follows(None, last) == 1.0


def test_the_radio_leans_towards_what_follows_well() -> None:
    songs = [
        Song(rating_key=k, title=f"Track {k}", artist_key=k, artist="A", album=None, thumb=None,
             duration_ms=None, popularity=0, rating=None)
        for k in (1, 2, 3)
    ]  # fmt: skip
    known = {
        1: mix("C", "major", 0.9, 120.0, 0.6),  # fits by both
        2: mix("F#", "major", 0.9, 97.0, 0.6),  # by neither
    }  # (3 hasn't been analysed)
    last = mix("A", "minor", 0.9, 120.0, 0.6)
    rng = random.Random(3)  # noqa: S311
    picked: Counter[int] = Counter()
    for _ in range(600):
        found = _choose(songs, Dials(), rng, None, last, known)
        assert found is not None
        picked[found.rating_key] += 1
    assert picked[1] > 3 * picked[2] and picked[2] > 50 and picked[3] > 50
    # Nothing known of the last track: all the same.
    even = Counter(
        s.rating_key
        for s in (_choose(songs, Dials(), rng, None, None, known) for _ in range(600))
        if s
    )
    assert max(even.values()) < 2 * min(even.values())


@pytest.mark.db
async def test_reads_the_tracks_keys_and_tempos(app: FastAPI, plex: FakePlex) -> None:
    _, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        server_id = await db.scalar(select(UserServer.server_id).where(UserServer.id == sid))
        assert server_id is not None
        db.add_all([
            TrackAnalysis(server_id=server_id, rating_key=300, audio_id="a", measures={
                "key": "A", "mode": "minor", "key_strength": 0.9,
                "tempo_bpm": 120.0, "tempo_strength": 0.6,
            }),
            TrackAnalysis(server_id=server_id, rating_key=301, audio_id="b",
                          measures={"tempo_bpm": 97.5, "tempo_strength": 0.3}),
            TrackAnalysis(server_id=server_id, rating_key=303, audio_id="c", measures={}),
        ])  # fmt: skip
        await db.commit()
        found = await mixes(db, server_id, [300, 301, 303, 304])
    assert found == {
        300: Mix(wheel=0, key_sure=1.0, bpm=120.0, tempo_sure=1.0),
        301: Mix(bpm=97.5, tempo_sure=pytest.approx(0.5)),
    }
