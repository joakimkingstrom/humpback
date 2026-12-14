"""Every tag in a file, for the tag editor (humpback.tags.native)."""

from __future__ import annotations

from pathlib import Path

import pytest
from mutagen.flac import FLAC
from mutagen.id3 import COMM, ID3, POPM, TCON, TIT2, TMOO, TPE1, TXXX, UFID
from mutagen.mp4 import MP4, MP4FreeForm

from humpback.tags import native
from tests.test_files import make_audio


def _without_encoder(other: dict[str, list[str]]) -> dict[str, list[str]]:
    """(ffmpeg says it made the test files: ENCODER, TSSE, ©too.)"""
    return {k: v for k, v in other.items() if k not in ("encoder", "TSSE", "©too")}


def test_a_flacs_tags_known_and_other(tmp_path: Path) -> None:
    path = tmp_path / "a.flac"
    make_audio(path)
    audio = FLAC(path)
    audio["TITLE"] = "Airbag"
    audio["Artist"] = "Radiohead"
    audio["GENRE"] = ["Rock", "Alternative"]
    audio["RELEASETYPE"] = "album"
    audio["KEY"] = "A minor"
    audio["MY_OWN_TAG"] = "something"
    audio["LYRICS"] = "left out"
    audio.save()
    read = native.read_all(path)
    assert read is not None and read["family"] == "vorbis"
    assert read["known"]["title"] == ["Airbag"] and read["known"]["artist"] == ["Radiohead"]
    assert read["known"]["genre"] == ["Rock", "Alternative"]
    assert read["known"]["musicbrainz_albumtype"] == ["album"]
    assert read["known"]["initialkey"] == ["A minor"]
    assert _without_encoder(read["other"]) == {"MY_OWN_TAG": ["something"]}


def test_an_mp3s_frames(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    make_audio(path, "mp3")
    tags = ID3()
    tags.add(TIT2(encoding=3, text="Airbag"))
    tags.add(TPE1(encoding=3, text=["Radiohead"]))
    tags.add(TCON(encoding=3, text=["(17)Rock"]))
    tags.add(TMOO(encoding=3, text="Calm"))
    tags.add(TXXX(encoding=3, desc="MusicBrainz Album Id", text="abc"))
    tags.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text="-6.1 dB"))
    tags.add(UFID(owner="http://musicbrainz.org", data=b"rec-1"))
    tags.add(COMM(encoding=3, lang="eng", desc="", text="A comment"))
    tags.add(COMM(encoding=3, lang="eng", desc="iTunNORM", text="0000"))
    tags.add(POPM(email="Windows Media Player 9 Series", rating=196, count=0))
    tags.save(path)
    read = native.read_all(path)
    assert read is not None and read["family"] == "id3"
    known = read["known"]
    assert known["title"] == ["Airbag"] and known["genre"] == ["Rock"]
    assert known["mood"] == ["Calm"] and known["musicbrainz_albumid"] == ["abc"]
    assert known["musicbrainz_trackid"] == ["rec-1"] and known["comment"] == ["A comment"]
    assert known["rating"] == ["80"]
    assert _without_encoder(read["other"]) == {
        "TXXX:REPLAYGAIN_TRACK_GAIN": ["-6.1 dB"],
        "COMM:iTunNORM": ["0000"],
    }


def test_an_m4as_atoms(tmp_path: Path) -> None:
    path = tmp_path / "a.m4a"
    make_audio(path, "m4a")
    audio = MP4(path)
    audio["©nam"] = ["Airbag"]
    audio["trkn"] = [(1, 12)]
    audio["tmpo"] = [120]
    audio["cpil"] = True
    audio["----:com.apple.iTunes:MOOD"] = [MP4FreeForm(b"Calm")]
    audio["----:com.apple.iTunes:SOMETHING"] = [MP4FreeForm(b"else")]
    audio.save()
    read = native.read_all(path)
    assert read is not None and read["family"] == "mp4"
    known = read["known"]
    assert known["title"] == ["Airbag"] and known["tracknumber"] == ["1/12"]
    assert known["bpm"] == ["120"] and known["compilation"] == ["1"]
    assert known["mood"] == ["Calm"]
    assert _without_encoder(read["other"]) == {"----:com.apple.iTunes:SOMETHING": ["else"]}


@pytest.mark.parametrize("fmt", ["flac", "mp3", "m4a"])
def test_the_new_known_fields_are_written_the_same_way_everywhere(tmp_path: Path, fmt: str) -> None:
    from humpback.tags.keys import open_easy

    path = tmp_path / f"a.{fmt}"
    make_audio(path, fmt)
    audio = open_easy(path)
    if audio.tags is None:
        audio.add_tags()
    for field in ("mood", "isrc", "comment", "compilation", "initialkey", "script"):
        audio[native.easy_key(audio, field)] = ["1" if field == "compilation" else f"the {field}"]
    audio.save()
    read = native.read_all(path)
    assert read is not None
    assert read["known"]["mood"] == ["the mood"] and read["known"]["isrc"] == ["the isrc"]
    assert read["known"]["comment"] == ["the comment"]
    assert read["known"]["initialkey"] == ["the initialkey"]
    assert read["known"]["compilation"] == ["1"] and read["known"]["script"] == ["the script"]
    assert _without_encoder(read["other"]) == {}


def test_not_music(tmp_path: Path) -> None:
    path = tmp_path / "a.flac"
    path.write_bytes(b"not audio")
    assert native.read_all(path) is None


@pytest.mark.parametrize(
    ("fmt", "key"),
    [("flac", "MY_OWN_TAG"), ("mp3", "TXXX:MY_OWN_TAG"), ("m4a", "----:com.apple.iTunes:MINE")],
)
def test_other_tags_and_new_fields_are_written_safely(tmp_path: Path, fmt: str, key: str) -> None:
    from humpback.tags.write import Planned, apply

    path = tmp_path / f"a.{fmt}"
    make_audio(path, fmt)
    other = f"other:{key}"
    done = apply(
        path,
        [
            Planned(1, other, None, ["one", "two"]),
            Planned(2, "initialkey", None, "A minor"),
            Planned(3, "musicbrainz_albumtype", None, "album"),
        ],
    )
    assert [o.status for o in done] == ["applied"] * 3, [o.error for o in done]
    read = native.read_all(path)
    assert read is not None
    assert read["other"][key] == ["one", "two"]
    assert read["known"]["initialkey"] == ["A minor"]
    assert read["known"]["musicbrainz_albumtype"] == ["album"]
    if fmt == "flac":  # (by the names Picard gives them in Vorbis comments)
        assert FLAC(path)["KEY"] == ["A minor"] and FLAC(path)["RELEASETYPE"] == ["album"]

    # Changed elsewhere since: left alone. As expected: changed, and removed.
    [clash] = apply(path, [Planned(4, other, ["one"], ["three"])])
    assert clash.status == "conflict"
    done = apply(
        path, [Planned(5, other, ["one", "two"], None), Planned(6, "initialkey", "A minor", None)]
    )
    assert [o.status for o in done] == ["applied", "applied"]
    read = native.read_all(path)
    assert read is not None and key not in read["other"] and "initialkey" not in read["known"]


def test_an_mp3s_paired_frames_are_read_only(tmp_path: Path) -> None:
    from humpback.tags.write import Planned, apply

    path = tmp_path / "a.mp3"
    make_audio(path, "mp3")
    [outcome] = apply(path, [Planned(1, "other:TIPL", None, ["producer"])])
    assert outcome.status == "failed" and "isn't a text tag" in (outcome.error or "")
