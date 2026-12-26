"""A folder analysed end to end (with the models stood in for), and what's read back."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from humpback_sonic import audio, benchmark, cli, instruments, search, store
from humpback_sonic.analyse import analyse_folder, music_files

from .conftest import FakeAnalyser, tone, write_flac, write_wav


def run(music: Path, db: Path, analyser: FakeAnalyser, **kwargs: object):  # type: ignore[no-untyped-def]
    s = store.Store(db)
    try:
        return analyse_folder(music, s, analyser=analyser, **kwargs)  # type: ignore[arg-type]
    finally:
        s.close()


def test_only_music_outside_hidden_folders_is_found(music: Path) -> None:
    assert [p.name for p in music_files(music)] == ["01 A.flac", "02 E.wav", "03 broken.mp3"]


def test_a_folder_is_analysed_once(music: Path, tmp_path: Path, analyser: FakeAnalyser) -> None:
    db = tmp_path / "out" / "sonic.db"
    first = run(music, db, analyser)
    assert (first.found, first.analysed, first.failed, first.known) == (3, 2, 1, 0)

    again = run(music, db, analyser)
    assert (again.analysed, again.failed, again.known) == (0, 0, 3)
    retried = run(music, db, analyser, retry_failed=True)
    assert (retried.analysed, retried.failed, retried.known) == (0, 1, 2)

    s = store.Store(db, readonly=True)
    assert s.counts() == {"tracks": 2, "files": 2, "failures": 1}
    flac = s.audio_id_of(str(music / "Artist" / "Album" / "01 A.flac"))
    assert flac and flac.startswith("flac-md5:")
    m = s.measures(flac)
    assert m["aggressive"] == 0.25
    # A 440 Hz tone of peak 0.1: 0.7 LU under a 1 kHz one, by the K-weighting.
    assert m["loudness_lufs"] == pytest.approx(-20.7, abs=0.2)
    assert m["key"] == "A"
    assert len(s.styles(flac)) == 10
    assert s.styles(flac)[0][0] == "Genre---Style 399"
    ids, windows = s.vectors("clap_windows")
    assert len(ids) == 2 and windows[0].shape == (1, 512)
    assert s.vectors("effnet")[1][0].shape == (1, 1280)


def test_the_file_can_be_read_with_nothing_but_sqlite(
    music: Path, tmp_path: Path, analyser: FakeAnalyser
) -> None:
    """FORMAT.md's promise: the examples there, as another program would run them."""
    db = tmp_path / "sonic.db"
    run(music, db, analyser)
    con = sqlite3.connect(db)
    assert con.execute("SELECT value FROM meta WHERE key = 'format'").fetchone() == ("2",)
    rows = con.execute(
        "SELECT f.path, m.value FROM files f JOIN measures m USING (audio_id) "
        "WHERE m.name = 'loudness_lufs' ORDER BY f.path"
    ).fetchall()
    assert [Path(p).name for p, _ in rows] == ["01 A.flac", "02 E.wav"]
    mbid = con.execute(
        "SELECT recording_mbid FROM tracks WHERE recording_mbid IS NOT NULL"
    ).fetchall()
    assert mbid == [("2d23539c-cf0a-4727-8b6c-8d6dff572c58",)]
    dims, count, data = con.execute(
        "SELECT dims, rows, data FROM vectors WHERE kind = 'effnet'"
    ).fetchone()
    vector = np.frombuffer(data, dtype="<f2").reshape(count, dims)
    assert vector.shape == (1, 1280)


def test_moved_retagged_and_removed_files(
    music: Path, tmp_path: Path, analyser: FakeAnalyser
) -> None:
    db = tmp_path / "sonic.db"
    run(music, db, analyser)
    album = music / "Artist" / "Album"

    # Renamed, and retagged (same sound written again with another title): no new analysis.
    (album / "01 A.flac").rename(album / "01 Renamed.flac")
    write_flac(album / "04 A again.flac", tone(440, 12, 44100), title="A, retagged")
    p = run(music, db, analyser)
    assert (p.analysed, p.moved, p.removed) == (0, 2, 1)

    # A changed file is analysed again; a removed one is forgotten, its analysis kept until pruned.
    write_flac(album / "01 Renamed.flac", tone(523, 12, 44100))
    (album / "02 E.wav").unlink()
    p = run(music, db, analyser)
    assert (p.analysed, p.removed) == (1, 1)
    s = store.Store(db)
    assert s.counts()["tracks"] == 3
    assert s.prune() == 1
    s.commit()
    assert s.counts() == {"tracks": 2, "files": 2, "failures": 1}


def _retag(path: Path, title: str) -> None:
    """New tags on a file, its audio left as it is: an ID3 tag put in front."""
    text = b"\x03" + title.encode()
    frame = b"TIT2" + len(text).to_bytes(4, "big") + b"\x00\x00" + text
    size = bytes((len(frame) >> shift) & 0x7F for shift in (21, 14, 7, 0))
    data = path.read_bytes()
    if data[:3] == b"ID3":  # (the tag it had goes)
        had = 0
        for b in data[6:10]:
            had = (had << 7) | (b & 0x7F)
        data = data[10 + had :]
    if data[-128:-125] == b"TAG":
        data = data[:-128]
    old = b"TAG" + title.encode()[:30].ljust(125, b"\x00")  # (and an ID3v1 tag after it)
    path.write_bytes(b"ID3\x04\x00\x00" + size + frame + data + old)


def test_a_retagged_file_that_is_not_flac(
    music: Path, tmp_path: Path, analyser: FakeAnalyser
) -> None:
    """New tags on an MP3 (no MD5 in its header to go by): known again by its packets,
    and before anything new is analysed."""
    album = music / "Artist" / "Album"
    song = album / "05 F.mp3"
    with av.open(str(song), "w") as out:
        stream = out.add_stream("libmp3lame", rate=44100, layout="stereo")
        mono = (np.clip(tone(700, 12, 44100), -1, 1) * 32767).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(np.stack([mono, mono]), format="s16p", layout="stereo")
        frame.sample_rate = 44100
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            out.mux(packet)
    db = tmp_path / "sonic.db"
    assert run(music, db, analyser).analysed == 3
    was = store.Store(db).audio_id_of(str(song))
    assert was and was.startswith("packets-sha256:")

    _retag(song, "F, retagged")
    write_wav(album / "00 New.wav", tone(300, 12, 44100))
    said: list[str] = []
    p = run(music, db, analyser, limit=1, report=lambda _, name: said.append(name))
    assert (p.analysed, p.moved, said) == (0, 1, [])  # (the retagged one came first)
    assert store.Store(db).audio_id_of(str(song)) == was
    p = run(music, db, analyser)
    assert (p.analysed, p.moved) == (1, 0)

    # The tags after the audio aren't part of what it is, whatever they say.
    _retag(song, "F, once more")
    assert audio.audio_end(song) == song.stat().st_size - 128
    p = run(music, db, analyser)
    assert (p.analysed, p.moved) == (0, 1)
    assert store.Store(db).audio_id_of(str(song)) == was

    # Analysed when those tags still counted (its record has another identity): written
    # again at the same size, it's the same audio, and stays so however it's tagged after.
    older = "packets-sha256:old"
    s = store.Store(db)
    s.db.execute("PRAGMA foreign_keys = OFF")
    for table in ("tracks", "files", "measures", "styles", "vectors"):
        s.db.execute(f"UPDATE {table} SET audio_id = ? WHERE audio_id = ?", (older, was))
    s.commit()
    s.close()
    data = song.read_bytes()
    song.write_bytes(data[:-100] + b"x" * 100)
    p = run(music, db, analyser)
    assert (p.analysed, p.moved) == (0, 1)
    _retag(song, "F, with a far longer title than it had before")
    p = run(music, db, analyser)
    assert (p.analysed, p.moved) == (0, 1)
    assert store.Store(db).audio_id_of(str(song)) == older


def test_an_older_analysis_is_done_again(
    music: Path, tmp_path: Path, analyser: FakeAnalyser, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "sonic.db"
    run(music, db, analyser)
    monkeypatch.setattr(store, "ANALYSIS_VERSION", store.ANALYSIS_VERSION + 1)
    p = run(music, db, analyser)
    assert (p.analysed, p.known) == (2, 1)


def test_a_newer_file_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "sonic.db"
    store.Store(db).close()
    con = sqlite3.connect(db)
    con.execute("UPDATE meta SET value = '99' WHERE key = 'format'")
    con.commit()
    with pytest.raises(RuntimeError, match="newer"):
        store.Store(db)


def test_limit_and_progress(music: Path, tmp_path: Path, analyser: FakeAnalyser) -> None:
    seen: list[str] = []
    p = run(
        music, tmp_path / "sonic.db", analyser, limit=1, report=lambda _p, what: seen.append(what)
    )
    assert p.analysed + p.failed == 1 and len(seen) == 1


def test_similar_and_ask(music: Path, tmp_path: Path, analyser: FakeAnalyser) -> None:
    album = music / "Artist" / "Album"
    write_flac(album / "05 quiet.flac", tone(440, 12, 44100, 0.01))
    db = tmp_path / "sonic.db"
    run(music, db, analyser)
    s = store.Store(db, readonly=True)
    a = s.audio_id_of(str(album / "01 A.flac"))
    assert a
    near = search.similar(s, a)
    assert len(near) == 2 and near[0][1] >= near[1][1]
    assert search.similar(s, "nothing") == []

    class Words:
        def embed(self, phrases: list[str]) -> np.ndarray:
            # "loud" points along the first number, which the stand-in ties to the level.
            out = np.zeros((len(phrases), 512), np.float32)
            for i, phrase in enumerate(phrases):
                out[i, 0 if phrase == "loud" else 1 + i] = 1
            return out

    found = search.ask(s, Words(), "loud")  # type: ignore[arg-type]
    quiet = s.audio_id_of(str(album / "05 quiet.flac"))
    assert found[-1][0] == quiet and found[0][1] > found[-1][1]


def test_the_command(
    music: Path, tmp_path: Path, analyser: FakeAnalyser, capsys: pytest.CaptureFixture[str]
) -> None:
    db = music / ".sonic" / "sonic.db"
    run(music, db, analyser)
    track = str(music / "Artist" / "Album" / "01 A.flac")

    assert cli.main(["--db", str(db), "stats"]) == 0
    assert "tracks     2" in capsys.readouterr().out
    assert cli.main(["--db", str(db), "show", track]) == 0
    shown = capsys.readouterr().out
    assert "flac-md5:" in shown and "loudness_lufs" in shown and "Style 399" in shown
    assert cli.main(["--db", str(db), "similar", track]) == 0
    assert "02 E.wav" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["--db", str(db), "show", "nowhere.flac"])
    with pytest.raises(SystemExit):
        cli.main(["stats"])

    # The default place for the file is inside the music folder, which isn't itself scanned.
    assert cli.main(["analyse", str(music), "--quiet", "--limit", "0"]) == 0
    assert "3 already known" in capsys.readouterr().out
    assert not any(".sonic" in str(p) for p in music_files(music))


def test_watching_tries_a_file_it_couldnt_read_again_only_once_it_changes(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No loop: not by the clock, however long it runs (Humpback tells its admins which, to
    fix). A file that changes is tried again."""
    db = tmp_path / "sonic.db"
    failed: list[int] = []

    def analysing(*args: Any, **kwargs: Any) -> Any:
        assert kwargs.get("retry_failed") is False
        progress = analyse_folder(*args, **kwargs | {"analyser": analyser})
        failed.append(progress.failed)
        return progress

    monkeypatch.setattr(cli, "analyse_folder", analysing)
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 30:
            broken = music / "Artist" / "Album" / "03 broken.mp3"
            broken.write_bytes(broken.read_bytes() + b"more")
        if len(naps) == 32:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", nap)
    argv = ["--db", str(db), "watch", str(music), "--every", "60", "--quiet", "--no-words"]
    assert cli.main(argv) == 0
    # Read and failed at first; then 29 hours of looks leave it alone; changed, tried again.
    assert failed[0] == 1 and failed[1:30] == [0] * 29 and failed[30] == 1


def test_watching_looks_again_and_says_only_what_is_new(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """As it runs as a service: a first look, then more, until it's told to stop."""
    db = tmp_path / "sonic.db"
    monkeypatch.setattr(
        cli, "analyse_folder", lambda *a, **k: analyse_folder(*a, **k | {"analyser": analyser})
    )
    asked: list[list[str]] = []

    class Words:
        def __init__(self, _folder: Path | None = None) -> None:
            pass

        def embed(self, phrases: list[str]) -> np.ndarray:
            asked.append(phrases)
            return np.eye(len(phrases), 512, dtype=np.float32)

    monkeypatch.setattr(cli.models, "Words", Words)
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 3:
            raise KeyboardInterrupt  # (what a stop turns into)

    monkeypatch.setattr(cli.time, "sleep", nap)
    assert cli.main(["--db", str(db), "watch", str(music), "--every", "30", "--quiet"]) == 0
    assert naps == [1800, 1800, 1800]
    out = capsys.readouterr().out
    # The first look reports; the two after it found nothing new and say nothing.
    assert out.count("Looking through") == 1
    assert out.count("2 analysed") == 1 and "0 analysed" not in out
    # The instruments' words are worked out once there's a results file, and kept.
    assert len(asked) == 1 and "a Hammond organ" in asked[0]
    assert out.count(f"Worked out the words for {len(instruments.INSTRUMENTS)} instruments.") == 1
    s = store.Store(db, readonly=True)
    phrase, model, numbers = s.words("instrument")["Hammond organ"]
    assert (phrase, model, numbers.shape) == ("a Hammond organ", "clap-htsat-unfused-q8", (512,))
    assert numbers[asked[0].index("a Hammond organ")] == 1 and numbers.sum() == 1
    s.close()
    # A phrase that changes is worked out again; an instrument off the list is taken out.
    listed = len(instruments.INSTRUMENTS)
    monkeypatch.setitem(instruments.INSTRUMENTS, "Piano", "a grand piano")
    monkeypatch.delitem(instruments.INSTRUMENTS, "Banjo")
    assert cli.main(["--db", str(db), "words"]) == 0
    assert asked[-1] == ["a grand piano"]
    s = store.Store(db, readonly=True)
    assert "Banjo" not in s.words("instrument") and len(s.words("instrument")) == listed - 1
    s.close()

    # Words someone else asks for (a `words.json` beside the results): worked out and kept
    # under their kind; changed ones again; the ones no longer asked for taken out.
    wanted = db.parent / "words.json"
    wanted.write_text(json.dumps({"dial": {"heavy|high|0": "heavy music", "x": 3}, "other": {}}))
    assert cli.main(["--db", str(db), "words"]) == 0
    assert asked[-1] == ["heavy music"]
    assert "Worked out 1 phrases that were asked for." in capsys.readouterr().out
    assert cli.main(["--db", str(db), "words"]) == 0 and asked[-1] == ["heavy music"]  # (kept)
    wanted.write_text(json.dumps({"dial": {"heavy|low|0": "soft music"}}))
    assert cli.main(["--db", str(db), "words"]) == 0
    s = store.Store(db, readonly=True)
    assert {n: w[0] for n, w in s.words("dial").items()} == {"heavy|low|0": "soft music"}
    assert len(s.words("instrument")) == listed - 1  # (the analyser's own are left alone)
    s.close()
    # A file that makes no sense changes nothing.
    wanted.write_text("{")
    assert cli.main(["--db", str(db), "words"]) == 0
    s = store.Store(db, readonly=True)
    assert len(s.words("dial")) == 1
    s.close()

    # No music there (the folder isn't mounted): it says so, and keeps waiting.
    monkeypatch.setattr(cli.time, "sleep", lambda _s: (_ for _ in ()).throw(KeyboardInterrupt))
    assert cli.main(["--db", str(db), "watch", str(tmp_path / "nowhere"), "--no-words"]) == 0
    assert "is the music folder mounted?" in capsys.readouterr().out


@pytest.mark.models
def test_the_real_models_on_a_made_up_sound(tmp_path: Path) -> None:
    """Only with HUMPBACK_SONIC_TEST_MODELS=1: downloads about 90 MB the first time."""
    if not os.environ.get("HUMPBACK_SONIC_TEST_MODELS"):
        pytest.skip("set HUMPBACK_SONIC_TEST_MODELS=1 to run")
    music = tmp_path / "music"
    music.mkdir()
    write_flac(music / "a.flac", tone(440, 25, 44100))
    shutil.copy(music / "a.flac", music / "b.flac")
    s = store.Store(tmp_path / "sonic.db")
    p = analyse_folder(music, s, jobs=1)
    assert (p.analysed, p.failed) == (2, 0)
    assert s.counts() == {"tracks": 1, "files": 2, "failures": 0}  # the same audio twice
    (audio_id,) = s.paths()
    assert 0 <= float(s.measures(audio_id)["relaxed"]) <= 1  # type: ignore[arg-type]
    assert s.vectors("clap_windows")[1][0].shape == (3, 512)


def _levels(db: Path) -> dict[str, int]:
    s = store.Store(db, readonly=True)
    try:
        return s.levels()
    finally:
        s.close()


def test_levels_go_up_and_never_down(music: Path, tmp_path: Path, analyser: FakeAnalyser) -> None:
    db = tmp_path / "sonic.db"
    first = run(music, db, analyser, level="quick")
    assert (first.analysed, first.failed) == (2, 1) and _levels(db) == {"quick": 2}
    s = store.Store(db, readonly=True)
    # Quick: the numbers for comparing tracks, and nothing for each ten seconds.
    assert len(s.vectors("clap")[0]) == 2 and s.vectors("clap_windows")[0] == []
    s.close()
    assert run(music, db, analyser, level="quick").analysed == 0

    # A better level is asked for: done again. A lower one afterwards: nothing to do.
    better = run(music, db, analyser, level="good")
    assert (better.analysed, better.known) == (2, 1) and _levels(db) == {"good": 2}
    assert run(music, db, analyser, level="quick").analysed == 0
    assert run(music, db, analyser, level="good").analysed == 0
    assert run(music, db, analyser).analysed == 2 and _levels(db) == {"thorough": 2}
    assert run(music, db, analyser, level="good").analysed == 0
    with pytest.raises(ValueError, match="no such level"):
        from humpback_sonic.analyse import analyse_file

        analyse_file(music / "Artist" / "Album" / "01 A.flac", analyser, "sloppy")  # type: ignore[arg-type]


def test_good_keeps_a_row_for_every_ten_seconds(tmp_path: Path, analyser: FakeAnalyser) -> None:
    from humpback_sonic.analyse import analyse_file

    write_flac(tmp_path / "long.flac", tone(440, 47, 44100))
    thorough = analyse_file(tmp_path / "long.flac", analyser)  # type: ignore[arg-type]
    good = analyse_file(tmp_path / "long.flac", analyser, "good")  # type: ignore[arg-type]
    quick = analyse_file(tmp_path / "long.flac", analyser, "quick")  # type: ignore[arg-type]
    assert thorough.vectors["clap_windows"][1].shape == good.vectors["clap_windows"][1].shape
    assert "clap_windows" not in quick.vectors
    assert "start_s" in good.measures and (good.level, quick.level) == ("good", "quick")


def test_the_loudest_part_of_a_long_track_at_the_quick_level(
    tmp_path: Path, analyser: FakeAnalyser, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback_sonic import analyse, audio

    monkeypatch.setattr(analyse, "QUICK_SECONDS", 4.0)
    monkeypatch.setattr(audio, "EXCERPT_MARGIN_S", 2.0)
    sound = np.concatenate(
        [np.zeros(44100, dtype=np.float32), tone(440, 15, 44100, 0.01), tone(440, 4, 44100)]
    )
    write_flac(tmp_path / "long.flac", sound)
    quick = analyse.analyse_file(tmp_path / "long.flac", analyser, "quick")  # type: ignore[arg-type]
    whole = analyse.analyse_file(tmp_path / "long.flac", analyser, "good")  # type: ignore[arg-type]
    # The whole track's length, and where its sound starts and ends, as at any level.
    assert quick.duration_s == pytest.approx(20.0, abs=0.2)
    for name in ("start_s", "end_s", "fade_out_s"):
        assert quick.measures[name] == pytest.approx(whole.measures[name], abs=0.1)
    assert quick.measures["start_s"] == pytest.approx(1.0, abs=0.1)
    # The whole track's loudness, near enough (its quiet passages don't count, as ever).
    assert quick.measures["loudness_lufs"] == pytest.approx(
        whole.measures["loudness_lufs"], abs=0.5
    )


def test_what_is_wanted_first_is_analysed_first(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `first.txt` beside the results: those files before the rest, in its order."""
    db = tmp_path / "out" / "sonic.db"
    monkeypatch.setattr(
        cli, "analyse_folder", lambda *a, **k: analyse_folder(*a, **k | {"analyser": analyser})
    )
    wav = music / "Artist" / "Album" / "02 E.wav"
    db.parent.mkdir()
    (db.parent / "first.txt").write_text(f"/music/gone.flac\n{wav}\n\n")
    argv = ["--db", str(db), "analyse", str(music), "--quiet", "--limit", "1"]
    assert cli.main(argv) == 0
    s = store.Store(db, readonly=True)
    assert s.audio_id_of(str(wav)) and not s.audio_id_of(str(music / "Artist/Album/01 A.flac"))
    s.close()
    # Without the list: as the folder has them.
    (db.parent / "first.txt").unlink()
    assert cli.main(argv) == 0
    s = store.Store(db, readonly=True)
    assert s.audio_id_of(str(music / "Artist/Album/01 A.flac"))
    s.close()


def test_watching_takes_up_changed_settings_at_once(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A look is cut short when the settings file changes, and the next goes by it."""
    db = tmp_path / "out" / "sonic.db"
    db.parent.mkdir()
    levels: list[str] = []

    def analysing(*a: object, **k: object) -> object:
        levels.append(str(k["level"]))

        def report(p: object, what: str) -> None:
            # (Mid-look, after the first track: someone chooses another level.)
            if len(levels) == 1 and not (db.parent / "settings.json").exists():
                (db.parent / "settings.json").write_text('{"level": "quick"}')

        return analyse_folder(*a, **k | {"analyser": analyser, "report": report})  # type: ignore[arg-type]

    monkeypatch.setattr(cli, "analyse_folder", analysing)
    monkeypatch.setattr(cli.time, "sleep", lambda _s: (_ for _ in ()).throw(KeyboardInterrupt))
    argv = ["--db", str(db), "watch", str(music), "--quiet", "--no-words"]
    assert cli.main(argv) == 0
    assert levels == ["thorough", "quick"]
    assert "looking again" in capsys.readouterr().out
    s = store.Store(db, readonly=True)
    assert s.levels() == {"thorough": 1, "quick": 1}
    s.close()


def test_the_levels_are_timed_on_a_few_of_the_folders_tracks(
    music: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "out" / "sonic.db"
    assert cli.main(["--db", str(db), "benchmark", str(music), "--jobs", "2"]) == 0
    found = json.loads((db.parent / "benchmark.json").read_text())
    # (The broken file is one of the folder's three, and isn't timed.)
    assert (found["tracks"], found["files"], found["jobs"]) == (2, 3, 2)
    assert set(found["seconds"]) == {"quick", "good", "thorough"}
    assert all(s > 0 for s in found["seconds"].values())
    assert not db.exists()  # (nothing is kept)
    assert "thorough" in capsys.readouterr().out
    # Evenly through the folder.
    files = [Path(str(i)) for i in range(100)]
    assert benchmark.spread(files, 4) == [files[0], files[25], files[50], files[75]]
    assert benchmark.spread(files[:3], 4) == files[:3]
    # Nothing to read: no file.
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.main(["--db", str(tmp_path / "e" / "sonic.db"), "benchmark", str(empty)]) == 1


def test_a_file_from_before_levels_is_all_thorough(
    music: Path, tmp_path: Path, analyser: FakeAnalyser
) -> None:
    db = tmp_path / "sonic.db"
    run(music, db, analyser)
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE tracks DROP COLUMN level")
    con.commit()
    con.close()
    assert _levels(db) == {"thorough": 2}  # (read as it is)
    assert run(music, db, analyser).analysed == 0  # (opened for writing: the column is added)
    assert _levels(db) == {"thorough": 2}


def test_quick_first_and_the_settings_file(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "out" / "sonic.db"
    jobs: list[int] = []

    def stand_in(*a: object, **k: object):  # type: ignore[no-untyped-def]
        jobs.append(k["jobs"])  # type: ignore[arg-type]
        return analyse_folder(*a, **k | {"analyser": analyser})  # type: ignore[arg-type]

    monkeypatch.setattr(cli, "analyse_folder", stand_in)
    monkeypatch.setenv("HUMPBACK_SONIC_JOBS", "2")
    # Everything quickly, then thoroughly, in one go.
    assert cli.main(["--db", str(db), "analyse", str(music), "--quiet", "--quick-first"]) == 0
    out = capsys.readouterr().out
    assert out.index("2 analysed (quick)") < out.index("2 analysed (thorough)")
    assert _levels(db) == {"thorough": 2} and jobs == [2, 2]
    assert cli.main(["--db", str(db), "stats"]) == 0
    assert "thorough 2" in capsys.readouterr().out

    # The settings file beside the results says otherwise, and is read at every look; the
    # command line still has the last word.
    (db.parent / "settings.json").write_text('{"jobs": 3, "level": "good", "quick_first": false}')
    write_flac(music / "Artist" / "Album" / "06 New.flac", tone(550, 12, 44100))
    assert cli.main(["--db", str(db), "analyse", str(music), "--quiet"]) == 0
    assert "1 analysed (good)" in capsys.readouterr().out and jobs[-1] == 3
    assert cli.main(["--db", str(db), "analyse", str(music), "--quiet", "--jobs", "1"]) == 0
    assert jobs[-1] == 1
    (db.parent / "settings.json").write_text("not json")
    assert cli.main(["--db", str(db), "analyse", str(music), "--quiet"]) == 0
    assert jobs[-1] == 2  # (unreadable: as if it weren't there)


def test_watching_does_the_better_level_a_round_at_a_time(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "sonic.db"
    monkeypatch.setattr(
        cli, "analyse_folder", lambda *a, **k: analyse_folder(*a, **k | {"analyser": analyser})
    )
    monkeypatch.setattr(cli, "ROUND", 1)
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", nap)
    argv = ["--db", str(db), "watch", str(music), "--no-words", "--quiet", "--quick-first"]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    # Both at the quick level first; then one a round, looking for new music in between,
    # and no rest until there's nothing left to do.
    assert out.count("2 analysed (quick)") == 1 and out.count("1 analysed (thorough)") == 2
    assert "1 still to do at this level" in out and len(naps) == 1
    assert _levels(db) == {"thorough": 2}


def test_results_from_before_are_put_right_where_they_stand(tmp_path: Path) -> None:
    db = tmp_path / "sonic.db"
    s = store.Store(db)
    numbers = np.zeros((1, 4), np.float32)
    for audio_id, tempo in (("a", 250.0), ("b", 40.32), ("c", 120.0)):
        s.save(
            store.Analysis(
                audio_id=audio_id,
                duration_s=1,
                sample_rate=44100,
                channels=2,
                codec="flac",
                measures={"bright": 0.5, "happy": 0.2, "tempo_bpm": tempo, "tempo_strength": 0.3},
                styles=[("Pop---K-pop", 0.4), ("Rock---Punk", 0.2)],
                vectors={"clap": ("m", numbers)},
            )
        )
    s.fail("/music/a/cover.mp4", 1, 1.0, "unreadable: no audio stream")
    s.fail("/music/a/broken.mp3", 1, 1.0, "unreadable: Invalid data")
    # (As an older one left it: neither tidied nor a revision.)
    s.db.execute("DELETE FROM meta WHERE key IN ('revision', 'tidied')")
    s.commit()
    s.close()

    s = store.Store(db)
    one = lambda sql: [row[0] for row in s.db.execute(sql)]  # noqa: E731
    assert one("SELECT DISTINCT style FROM styles ORDER BY 1") == [
        "Pop---Modern Pop",
        "Rock---Punk",
    ]
    assert one("SELECT DISTINCT name FROM measures ORDER BY 1") == [
        "happy",
        "tempo_bpm",
        "tempo_strength",
    ]
    assert one("SELECT audio_id FROM measures WHERE name = 'tempo_bpm'") == ["c"]
    assert one("SELECT audio_id FROM measures WHERE name = 'tempo_strength'") == ["c"]
    # The video cover isn't a failure, and isn't tried again even when the others are.
    assert s.counts()["failures"] == 1
    assert set(s.failed_files()) == {"/music/a/broken.mp3", "/music/a/cover.mp4"}
    assert list(s.failed_files(retry=True)) == ["/music/a/cover.mp4"]
    assert one("SELECT value FROM meta WHERE key = 'revision'") == [str(store.REVISION)]
    assert one("SELECT value FROM meta WHERE key = 'tidied'") == [str(store.REVISION)]
    s.close()


def test_more_folders_named_in_the_settings_are_analysed_too(
    music: Path,
    tmp_path: Path,
    analyser: FakeAnalyser,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`"folders"` in the settings file: analysed after the folder asked for, into the same
    results. One that isn't there is left alone: what was analysed in it is kept."""
    db = tmp_path / "out" / "sonic.db"
    db.parent.mkdir()
    monkeypatch.setattr(
        cli, "analyse_folder", lambda *a, **k: analyse_folder(*a, **k | {"analyser": analyser})
    )
    more = tmp_path / "more"
    (more / "Other").mkdir(parents=True)
    write_wav(more / "Other" / "01 G.wav", tone(784, 12, 44100), rate=44100)
    inside = music / "Artist"  # (inside the first: not read a second time)
    (db.parent / "settings.json").write_text(
        json.dumps({"folders": [str(more), str(inside), "relative", str(tmp_path / "nowhere")]})
    )
    argv = ["--db", str(db), "analyse", str(music), "--quiet"]
    assert cli.main(argv) == 0
    said = capsys.readouterr().out
    assert "3 files, 3 analysed" not in said and "4 files, 3 analysed" in said
    assert f"{tmp_path / 'nowhere'} is empty or missing here" in said
    s = store.Store(db, readonly=True)
    assert s.audio_id_of(str(more / "Other" / "01 G.wav"))
    assert s.audio_id_of(str(music / "Artist/Album/01 A.flac"))
    s.close()

    # The folder goes away (not mounted, say): nothing analysed in it is forgotten.
    shutil.move(more, tmp_path / "away")
    assert cli.main(argv) == 0
    s = store.Store(db, readonly=True)
    assert s.audio_id_of(str(more / "Other" / "01 G.wav"))
    s.close()
    # A file that goes from it while it's there is forgotten, as in the first folder.
    shutil.move(tmp_path / "away", more)
    write_wav(more / "Other" / "02 B.wav", tone(988, 12, 44100), rate=44100)
    (more / "Other" / "01 G.wav").unlink()
    assert cli.main(argv) == 0
    s = store.Store(db, readonly=True)
    assert not s.audio_id_of(str(more / "Other" / "01 G.wav"))
    assert s.audio_id_of(str(more / "Other" / "02 B.wav"))
    s.close()


def test_never_more_tracks_at_once_than_there_is_memory_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import argparse

    args = argparse.Namespace(jobs=None)
    # Asked for 8 (settings made on a bigger machine), with memory for 2: 2.
    monkeypatch.setattr(cli, "_settings", lambda _args: {"jobs": 8})
    monkeypatch.setattr(cli, "_free_memory", lambda: 2 * cli.WORKER_MEMORY + 1)
    assert cli._jobs(args) == 2
    monkeypatch.setattr(cli, "_free_memory", lambda: 16 * cli.WORKER_MEMORY)
    assert cli._jobs(args) == 8


def test_watching_can_wait_to_be_switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    import argparse

    monkeypatch.delenv("HUMPBACK_SONIC_WAIT", raising=False)
    settings: dict[str, object] = {}
    monkeypatch.setattr(cli, "_settings", lambda _args: settings)
    plain, waiting = argparse.Namespace(), argparse.Namespace(wait_to_start=True)
    # Started by hand: on, unless the settings say off. Started to wait: off till they say on.
    assert cli._on(plain) and not cli._on(waiting)
    monkeypatch.setenv("HUMPBACK_SONIC_WAIT", "1")
    assert not cli._on(plain)
    settings["on"] = True
    assert cli._on(plain) and cli._on(waiting)
    settings["on"] = False
    monkeypatch.delenv("HUMPBACK_SONIC_WAIT")
    assert not cli._on(plain)
