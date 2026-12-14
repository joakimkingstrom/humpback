"""A kept copy of a cover is at most the size the admin chose; the picture's own size is
written down beside it, so a cover is measured as it is in the files."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from humpback import own_library
from humpback.tags import pictures

SHA1 = "ab" * 20


def jpeg(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "navy").save(out, "JPEG")
    return out.getvalue()


def test_the_pictures_own_size_is_kept_beside_the_copy(tmp_path: Path) -> None:
    assert pictures.keep_cover(tmp_path, jpeg(3000, 2000), SHA1, 1000)
    with Image.open(pictures.cover_file(tmp_path, SHA1)) as kept:
        assert max(kept.size) == 1000
    assert pictures.original_size(tmp_path, SHA1) == (3000, 2000)
    assert pictures.original_size(tmp_path, "cd" * 20) is None
    assert pictures.original_size(tmp_path, "../x") is None


def test_covers_kept_before_have_their_size_written_down_once(tmp_path: Path) -> None:
    music, data = tmp_path / "music", tmp_path / "data"
    music.mkdir()
    (music / "cover.jpg").write_bytes(jpeg(2400, 2400))
    todo = [(SHA1, str(music / "cover.jpg"), False)]
    # Kept before sizes were written down: the copy is there, the size isn't.
    assert pictures.keep_cover(data, jpeg(2400, 2400), SHA1, 1000)
    pictures.size_file(data, SHA1).unlink()
    before = pictures.cover_file(data, SHA1).stat().st_mtime_ns

    assert own_library._keep(Path("/"), data, todo, 1000, False) == (0, {SHA1})
    assert pictures.original_size(data, SHA1) == (2400, 2400)
    assert pictures.cover_file(data, SHA1).stat().st_mtime_ns == before  # (not made again)
    assert own_library._keep(Path("/"), data, todo, 1000, False) == (0, set())
    # Another size chosen: made again, and nothing to measure again for it.
    assert own_library._keep(Path("/"), data, todo, 600, True) == (1, set())
