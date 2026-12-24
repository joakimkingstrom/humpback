"""Talk at a track's edges: the rule, the edges read from a file, and the top-up for tracks
analysed before. (The stand-in for YAMNet hears talk where the sound is quiet.)"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from humpback_sonic import audio, store, talk
from humpback_sonic.analyse import analyse_folder

from .conftest import FakeAnalyser, tone, write_flac


@pytest.mark.parametrize(
    ("line", "half_seconds"),
    [
        ("TTTTTTmmmmmmmm", 6),  # talk, then music
        ("TT..TTT.mmmmSmm", 7),  # quiet doesn't end it
        ("TTTCCTTmSmmmmm", 7),  # nor does a crowd; singing is music
        ("TTTmmmTTmmmmmm", 8),  # under two seconds of music: still talk
        ("mmmmmmTTTTTmmm", 0),  # talk that only starts later isn't the edge's
        ("TTmmmmmmmmmmmm", 0),  # too little to count
        ("", 0),
    ],
)
def test_talk_at_an_edge_lasts_until_two_seconds_of_music(line: str, half_seconds: int) -> None:
    assert talk.edge_talk(line) == half_seconds


def test_each_half_second_is_its_likeliest_sound() -> None:
    index = FakeAnalyser.event_index
    events = np.zeros((5, len(index)), np.float32)
    events[0, index["Narration, monologue"]] = 0.6
    events[1, index["Rapping"]] = 0.5
    events[2, index["Applause"]] = 0.4
    events[3, index["Music"]] = 0.9
    events[4, index["Music"]] = 0.1  # (nothing sure: quiet)
    assert talk.letters(events, index) == "TSCm."


def _talky(path: Path, rate: int = 16000) -> None:
    """Ten seconds of "talk" (quiet), two minutes of "music" (loud), then five of talk."""
    quiet, loud = tone(300, 10, rate, level=0.02), tone(440, 120, rate, level=0.3)
    write_flac(path, np.concatenate([quiet, loud, tone(300, 5, rate, level=0.02)]), rate)


def test_a_track_says_where_its_talk_is(tmp_path: Path, analyser: FakeAnalyser) -> None:
    music = tmp_path / "music"
    music.mkdir()
    _talky(music / "intro.flac")
    for level in ("thorough", "quick"):
        s = store.Store(tmp_path / f"{level}.db")
        analyse_folder(music, s, analyser=analyser, level=level)  # type: ignore[arg-type]
        [audio_id] = list(s.paths())
        found = s.measures(audio_id)
        assert found["talk_start_s"] == pytest.approx(10, abs=1.5)
        assert found["talk_end_s"] == pytest.approx(5, abs=1.5)
        assert 0.05 < float(found["talk_share"]) < 0.2  # (of the two minutes heard)
        s.close()


def test_the_edges_are_read_without_the_middle(tmp_path: Path) -> None:
    rate = 16000
    sweep = np.linspace(0.01, 0.5, rate * 150, dtype=np.float32)  # (louder all along)
    write_flac(tmp_path / "long.flac", sweep * tone(440, 150, rate, level=1.0), rate)
    start, end = audio.edges(tmp_path / "long.flac", 60)
    assert end is not None and len(start) == len(end) == 60 * rate
    assert np.abs(start).max() == pytest.approx(0.2, abs=0.02)  # (60 s of 150 in)
    assert np.abs(end).max() == pytest.approx(0.5, abs=0.02)
    assert np.abs(end[: rate // 2]).max() == pytest.approx(0.31, abs=0.02)  # (90 s in)

    write_flac(tmp_path / "short.flac", tone(440, 100, rate), rate)
    whole, none = audio.edges(tmp_path / "short.flac", 60)
    assert none is None and len(whole) == 100 * rate


def test_tracks_analysed_before_are_topped_up(tmp_path: Path, analyser: FakeAnalyser) -> None:
    music = tmp_path / "music"
    music.mkdir()
    _talky(music / "intro.flac")
    db = tmp_path / "sonic.db"
    s = store.Store(db)
    analyse_folder(music, s, analyser=analyser)  # type: ignore[arg-type]
    # (As one analysed before there was talk to hear.)
    s.db.execute("DELETE FROM measures WHERE name LIKE 'talk_%'")
    s.commit()
    revision = s.db.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()[0]

    done = analyse_folder(music, s, analyser=analyser)  # type: ignore[arg-type]
    assert (done.analysed, done.topped_up) == (0, 1)
    [audio_id] = list(s.paths())
    assert s.measures(audio_id)["talk_start_s"] == pytest.approx(10, abs=1.5)
    # The file's revision goes up, so a reader that keeps a copy reads it again.
    now = s.db.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()[0]
    assert int(now) == int(revision) + 1
    # ...once: nothing's left to top up.
    assert analyse_folder(music, s, analyser=analyser).topped_up == 0  # type: ignore[arg-type]
    s.close()
