from __future__ import annotations

import shutil
from pathlib import Path

import av
import numpy as np
import pytest

from humpback_sonic import audio

from .conftest import tone, write_flac, write_wav


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))


def test_decode_gives_both_rates_at_the_level_the_models_expect(tmp_path: Path) -> None:
    # Left and right differ: the mono mix must be their plain average (FFmpeg's own downmix
    # is 3 dB louder, which the models read as different music).
    left, right = tone(440, 3, 44100, 0.2), tone(660, 3, 44100, 0.1)
    write_wav(tmp_path / "a.wav", left, right)
    d = audio.decode(tmp_path / "a.wav")
    assert (d.sample_rate, d.channels, d.codec) == (44100, 2, "pcm_s16le")
    assert d.duration_s == pytest.approx(3.0, abs=0.01)
    assert len(d.mono48) == pytest.approx(3 * 48000, abs=64)
    assert len(d.mono16) == pytest.approx(3 * 16000, abs=64)
    expected = rms((left + right) / 2)
    assert rms(d.mono48) == pytest.approx(expected, rel=0.01)
    assert rms(d.mono16) == pytest.approx(expected, rel=0.01)
    assert not d.truncated


def test_mono_files_are_not_made_quieter_or_louder(tmp_path: Path) -> None:
    mono = tone(440, 2, 44100, 0.2)
    with av.open(str(tmp_path / "m.flac"), "w") as out:
        stream = out.add_stream("flac", rate=44100, layout="mono")
        frame = av.AudioFrame.from_ndarray(
            (mono[None] * 32767).astype(np.int16), format="s16p", layout="mono"
        )
        frame.sample_rate = 44100
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            out.mux(packet)
    d = audio.decode(tmp_path / "m.flac")
    assert d.channels == 1
    assert rms(d.mono16) == pytest.approx(rms(mono), rel=0.01)
    assert d.stats.results()["stereo_width"] == pytest.approx(0, abs=1e-6)


def test_identity_survives_renaming_and_retagging(tmp_path: Path) -> None:
    sound = tone(440, 2, 44100)
    write_flac(tmp_path / "a.flac", sound, title="One name")
    write_flac(tmp_path / "b.flac", sound, title="Another name entirely, and longer")
    write_flac(tmp_path / "c.flac", tone(441, 2, 44100), title="One name")
    a, b, c = (audio.decode(tmp_path / f"{n}.flac") for n in "abc")
    assert a.audio_id.startswith("flac-md5:")
    assert a.audio_id == b.audio_id != c.audio_id
    assert audio.quick_id(tmp_path / "a.flac") == a.audio_id

    shutil.copy(tmp_path / "a.flac", tmp_path / "moved.flac")
    assert audio.decode(tmp_path / "moved.flac").audio_id == a.audio_id


def test_identity_of_other_formats_is_of_the_audio_packets(tmp_path: Path) -> None:
    write_wav(tmp_path / "a.wav", tone(440, 2, 44100))
    write_wav(tmp_path / "b.wav", tone(440, 2, 44100))
    write_wav(tmp_path / "c.wav", tone(445, 2, 44100))
    a, b, c = (audio.decode(tmp_path / f"{n}.wav") for n in "abc")
    assert a.audio_id.startswith("packets-sha256:")
    assert a.audio_id == b.audio_id != c.audio_id
    assert audio.quick_id(tmp_path / "a.wav") is None


def test_musicbrainz_ids_are_read_from_the_tags(tmp_path: Path) -> None:
    write_flac(tmp_path / "a.flac", tone(440, 2, 44100), title="Tagged")
    d = audio.decode(tmp_path / "a.flac")
    assert d.recording_mbid == "2d23539c-cf0a-4727-8b6c-8d6dff572c58"
    assert d.acoustid is None


def test_what_is_not_audio_is_unreadable(tmp_path: Path) -> None:
    (tmp_path / "x.mp3").write_bytes(b"nothing like music" * 50)
    with pytest.raises(audio.Unreadable):
        audio.decode(tmp_path / "x.mp3")
    write_wav(tmp_path / "short.wav", tone(440, 0.2, 44100))
    with pytest.raises(audio.Unreadable):
        audio.decode(tmp_path / "short.wav")
    with pytest.raises(audio.Unreadable):
        audio.decode(tmp_path / "missing.flac")


def test_long_files_are_cut_short_but_identified_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio, "MAX_SECONDS", 2)
    write_wav(tmp_path / "long.wav", tone(440, 6, 44100))
    write_wav(tmp_path / "other.wav", np.concatenate([tone(440, 3, 44100), tone(880, 3, 44100)]))
    long, other = audio.decode(tmp_path / "long.wav"), audio.decode(tmp_path / "other.wav")
    assert long.truncated
    assert len(long.mono48) < 4 * 48000
    assert long.duration_s == pytest.approx(6.0, abs=0.1)
    assert long.audio_id != other.audio_id  # they differ only after the cut


def test_only_the_loudest_part_is_kept_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The quick level's way of reading: the whole file skimmed for where its sound starts
    and ends and for its loudest stretch, and only that stretch kept."""
    monkeypatch.setattr(audio, "EXCERPT_MARGIN_S", 2.0)
    # A second of silence, quiet, loud for four seconds, quiet again, two seconds of silence.
    sound = np.concatenate(
        [
            np.zeros(44100, dtype=np.float32),
            tone(440, 3, 44100, 0.01),
            tone(440, 4, 44100),
            tone(440, 10, 44100, 0.01),
            np.zeros(2 * 44100, dtype=np.float32),
        ]
    )
    write_flac(tmp_path / "long.flac", sound)
    write_wav(tmp_path / "long.wav", sound)
    for name in ("long.flac", "long.wav"):
        whole = audio.decode(tmp_path / name)
        loud = audio.decode(tmp_path / name, loudest=4)
        assert loud.excerpt and not whole.excerpt
        assert len(loud.mono48) == pytest.approx(4 * 48000, rel=0.15)
        assert len(loud.mono16) == pytest.approx(4 * 16000, rel=0.15)
        assert float(np.abs(loud.mono48).max()) == pytest.approx(0.1, rel=0.05)
        assert float(np.abs(loud.mono48).mean()) > 3 * float(np.abs(whole.mono48).mean())
        assert loud.duration_s == pytest.approx(20.0, abs=0.2)
        assert loud.audio_id == whole.audio_id
        # From the skim: the silence at each end, and how much quieter the whole is.
        assert loud.bounds["start_s"] == pytest.approx(1.0, abs=0.1)
        assert loud.bounds["end_s"] == pytest.approx(18.0, abs=0.1)
        assert loud.quieter_db == pytest.approx(0.0, abs=0.5)  # (the quiet doesn't count)
    # A file not much longer than the stretch is read whole.
    assert not audio.decode(tmp_path / "long.wav", loudest=19).excerpt
