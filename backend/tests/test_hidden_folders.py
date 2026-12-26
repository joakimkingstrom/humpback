"""Folders and files whose names start with a dot, and folders starting with @ (a NAS's own,
such as Synology's @eaDir), are left out of every look at the disk: the full scan, a small
scan's folders, and the folder dates a small scan starts from."""

from pathlib import Path

from humpback.tags.look import walk_dirs
from humpback.tags.scan import Scope, walk_all

FILES = [
    "Artist/Album/01 Song.flac",
    "Artist/Album/cover.jpg",
    "Artist/Album/.02 Song.flac",  # a hidden file
    "Artist/Album/.tmp/03 Song.flac",  # in a hidden folder inside an album
    "Artist/.Album/01 Song.flac",  # a hidden album folder
    ".stfolder/01 Song.flac",  # a sync tool's folder at the top
    ".Trash-1000/Artist/Album/01 Song.flac",  # a deleted album, deep in a hidden folder
    "Artist/Album/@eaDir/01 Song.flac",  # Synology's thumbnails folder, inside an album
    "@Recycle/Artist/Album/01 Song.flac",  # a NAS's recycle bin at the top
]


def _music(root: Path) -> Path:
    for name in FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not really audio")
    return root


def test_the_full_scan_leaves_hidden_folders_out(tmp_path: Path) -> None:
    walked = walk_all(_music(tmp_path))
    assert [f.path for f in walked.audio] == ["Artist/Album/01 Song.flac"]
    assert [f.path for f in walked.images] == ["Artist/Album/cover.jpg"]
    assert set(walked.dirs) == {"", "Artist", "Artist/Album"}


def test_a_small_scan_leaves_hidden_folders_out(tmp_path: Path) -> None:
    root = _music(tmp_path)
    deep = walk_all(root, Scope(flat=frozenset(), deep=frozenset({"Artist"})))
    assert [f.path for f in deep.audio] == ["Artist/Album/01 Song.flac"]
    flat = walk_all(root, Scope(flat=frozenset({"Artist/Album"})))
    assert [f.path for f in flat.audio] == ["Artist/Album/01 Song.flac"]


def test_folder_dates_leave_hidden_folders_out(tmp_path: Path) -> None:
    assert set(walk_dirs(_music(tmp_path))) == {"", "Artist", "Artist/Album"}
