"""Files kept for a MusicBrainz id stay in their folder, whatever id is sent."""

from __future__ import annotations

from pathlib import Path

from humpback import musicbrainz

MBID = "a74b1b7f-71a5-4011-9441-d0b5e4122711"


def test_a_file_kept_for_an_mbid_is_named_after_it(tmp_path: Path) -> None:
    assert musicbrainz.file_in(tmp_path, MBID, "-logo.img") == tmp_path / f"{MBID}-logo.img"
    assert musicbrainz.file_in(tmp_path, MBID) == tmp_path / MBID


def test_anything_else_is_named_by_its_hash_in_the_same_folder(tmp_path: Path) -> None:
    for sent, rest in [("../../etc/passwd", ".img"), (MBID, "/../../x"), ("", "-logo.img")]:
        made = musicbrainz.file_in(tmp_path, sent, rest)
        assert made.parent == tmp_path
        assert made.name.startswith(("not-an-mbid-", MBID)) and ".." not in made.name
