"""The picture code writes to people's music files: what it does when things aren't as it
expects (a broken file, a kind of file it can't write, a cover that changed since the scan, a
write that fails), and the formats and sources the happy-path tests in test_files.py don't
reach."""

from __future__ import annotations

import base64
import io
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3
from mutagen.mp4 import MP4, MP4Cover
from PIL import Image

from plekstender.config import get_settings
from plekstender.db.models import MediaFile, TagChange
from plekstender.previews import ffmpeg_exe
from plekstender.tags import picture_changes, pictures
from plekstender.tags.picture_changes import Skip, _apply_image, _apply_picture
from plekstender.tags.pictures import PictureError, embed, embedded, info, prepare, sha1
from plekstender.tags.read import COVERS_READER

CODECS = {"flac": "flac", "mp3": "libmp3lame", "m4a": "aac", "ogg": "libvorbis", "opus": "libopus"}


def make_audio(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = path.suffix[1:]
    subprocess.run(  # noqa: S603 - test fixture, fixed arguments
        [
            ffmpeg_exe(get_settings()),
            "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            *(["-ar", "48000"] if fmt == "opus" else []),
            "-c:a", CODECS[fmt],
            "-y", str(path),
        ],
        check=True,
    )  # fmt: skip
    return path


def picture(width: int, height: int, fmt: str = "JPEG", colour: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, fmt)
    return buffer.getvalue()


def noise(side: int) -> bytes:
    """A picture that doesn't compress (so only a lower quality makes it smaller)."""
    buffer = io.BytesIO()
    Image.frombytes("RGB", (side, side), os.urandom(side * side * 3)).save(buffer, "PNG")
    return buffer.getvalue()


def block(kind: int, data: bytes, mime: str = "image/jpeg") -> Picture:
    pic = Picture()
    pic.type, pic.mime, pic.data = kind, mime, data
    return pic


# --- in music files ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["ogg", "opus"])
def test_ogg_covers(tmp_path: Path, fmt: str) -> None:
    """Ogg Vorbis and Opus keep pictures as text (a FLAC picture block in base64): the front
    cover is replaced and removed, a back cover stays, and a block that isn't one is passed
    over when reading and dropped when writing."""
    import mutagen

    path = make_audio(tmp_path / f"song.{fmt}")
    assert embedded(path) is None
    back = picture(10, 10, "PNG")
    audio: Any = mutagen.File(path)
    audio["metadata_block_picture"] = [
        "not a picture at all",
        base64.b64encode(block(4, back, "image/png").write()).decode("ascii"),
    ]
    audio.save()
    assert embedded(path) == (back, "image/png")  # (no front cover: the first there is)

    cover = picture(600, 400)
    embed(path, cover)
    assert embedded(path) == (cover, "image/jpeg")
    blocks = [Picture(base64.b64decode(b)) for b in mutagen.File(path)["metadata_block_picture"]]
    assert [(p.type, p.width, p.height) for p in blocks] == [(4, 0, 0), (3, 600, 400)]

    other = picture(300, 300, colour="blue")
    embed(path, other)  # (replaced, not added to)
    assert embedded(path) == (other, "image/jpeg")
    assert len(mutagen.File(path)["metadata_block_picture"]) == 2
    embed(path, None)
    assert embedded(path) == (back, "image/png")

    # With no other picture, removing the cover removes the tag itself.
    alone = make_audio(tmp_path / f"alone.{fmt}")
    embed(alone, cover)
    embed(alone, None)
    assert embedded(alone) is None
    assert "metadata_block_picture" not in mutagen.File(alone)
    assert mutagen.File(alone).info.length > 0.9  # (still music)


def test_mp3_covers_keep_the_tag_version_and_other_pictures(tmp_path: Path) -> None:
    path = make_audio(tmp_path / "song.mp3")
    cover, back = picture(500, 500), picture(20, 20, colour="green")

    # ID3v2.3 (what older players and car stereos read) stays 2.3.
    old = ID3()
    old.add(APIC(encoding=3, mime="image/jpeg", type=4, desc="back", data=back))
    old.update_to_v23()
    old.save(path, v2_version=3)
    assert ID3(path).version[:2] == (2, 3)
    embed(path, cover)
    tags = ID3(path)
    assert tags.version[:2] == (2, 3)
    assert sorted((f.type, f.data) for f in tags.getall("APIC")) == [(3, cover), (4, back)]
    embed(path, None)
    assert [f.type for f in ID3(path).getall("APIC")] == [4]

    # A file with no tag at all gets one.
    bare = make_audio(tmp_path / "bare.mp3")
    ID3(bare).delete()
    assert embedded(bare) is None
    embed(bare, cover)
    assert embedded(bare) == (cover, "image/jpeg")


def test_m4a_covers_say_what_they_are(tmp_path: Path) -> None:
    path = make_audio(tmp_path / "song.m4a")
    png = picture(64, 64, "PNG")
    embed(path, png, "image/png")
    assert embedded(path) == (png, "image/png")
    assert MP4(path).tags["covr"][0].imageformat == MP4Cover.FORMAT_PNG
    embed(path, None)
    embed(path, None)  # (none there: nothing to do, and no error)
    assert embedded(path) is None


def test_files_it_cannot_read_or_write(tmp_path: Path) -> None:
    cover = picture(100, 100)
    # A kind of file Plekstender doesn't put covers in: said so, and nothing is touched.
    wav = tmp_path / "song.wav"
    wav.write_bytes(b"RIFF....WAVE")
    assert not pictures.can_embed(wav)
    assert embedded(wav) is None
    with pytest.raises(PictureError, match="can't put a cover in this kind of file"):
        embed(wav, cover)
    assert wav.read_bytes() == b"RIFF....WAVE"

    # Files that aren't what their names say: an error of ours, not mutagen's, and the file
    # is as it was.
    for name in ("broken.flac", "broken.m4a", "broken.ogg", "broken.opus"):
        broken = tmp_path / name
        broken.write_bytes(b"not audio at all")
        with pytest.raises(PictureError, match="Couldn't read the file"):
            embedded(broken)
        with pytest.raises(PictureError, match="Couldn't write the cover"):
            embed(broken, cover)
        assert broken.read_bytes() == b"not audio at all"
        assert pictures.cover_of(broken, tmp_path / "data") is None  # (a scan goes on)

    # A file that's gone.
    with pytest.raises(PictureError):
        embedded(tmp_path / "gone.flac")
    with pytest.raises(PictureError):
        embed(tmp_path / "gone.flac", cover)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes to read-only files")
def test_a_file_that_cannot_be_written_is_left_as_it_was(tmp_path: Path) -> None:
    path = make_audio(tmp_path / "song.flac")
    embed(path, picture(100, 100))
    before = path.read_bytes()
    path.chmod(0o444)
    try:
        with pytest.raises(PictureError, match="Couldn't write the cover"):
            embed(path, picture(200, 200, colour="blue"))
        with pytest.raises(PictureError, match="Couldn't write the cover"):
            embed(path, None)
    finally:
        path.chmod(0o644)
    assert path.read_bytes() == before


def test_a_write_that_fails_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever goes wrong inside the tag library while it saves (a full disk, a network
    share that went away) comes out as a PictureError, which the worker records on the change."""
    path = make_audio(tmp_path / "song.flac")

    def full(self: Any, *args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(FLAC, "save", full)
    with pytest.raises(PictureError, match="No space left on device"):
        embed(path, picture(100, 100))


# --- making a picture players can show --------------------------------------------------------


def test_prepare() -> None:
    with pytest.raises(PictureError, match="isn't a picture"):
        prepare(b"<html>not a picture</html>")
    with pytest.raises(PictureError):
        prepare(b"")
    with pytest.raises(PictureError):
        prepare(picture(100, 100)[:200])  # (cut short)

    # Never made bigger; a see-through PNG becomes a plain JPEG.
    buffer = io.BytesIO()
    Image.new("RGBA", (300, 200), (255, 0, 0, 0)).save(buffer, "PNG")
    small = info(prepare(buffer.getvalue()))
    assert (small.mime, small.width, small.height) == ("image/jpeg", 300, 200)

    # Too many bytes: the quality is lowered until it fits, and if it never does the smallest
    # is what it gives (a picture is better than none).
    busy = noise(400)
    best = prepare(busy)
    fitted = prepare(busy, max_bytes=len(best) - 1)
    assert len(fitted) < len(best)
    least = prepare(busy, max_bytes=10)
    assert 10 < len(least) <= len(fitted)
    assert info(least).mime == "image/jpeg"


def test_describing_pictures() -> None:
    described = info(picture(40, 30, "PNG"))
    assert (described.mime, described.width, described.height) == ("image/png", 40, 30)
    # Not a picture (a broken cover in a file): still described, so the page can list it.
    unknown = info(b"garbage")
    assert (unknown.mime, unknown.width, unknown.height, unknown.bytes) == (
        "image/jpeg",
        None,
        None,
        7,
    )
    assert unknown.sha1 == sha1(b"garbage")

    assert not pictures.needs_shrinking(None)
    assert not pictures.needs_shrinking({"width": 1000, "height": 1000, "bytes": 900_000})
    assert pictures.needs_shrinking({"width": 1001, "height": 500, "bytes": 1000})
    assert pictures.needs_shrinking({"width": 500, "height": 500, "bytes": 1_000_001})
    assert not pictures.needs_shrinking({"width": None, "height": None, "bytes": None})

    assert pictures.image_kind("Cover.JPG") == "cover"
    assert pictures.image_kind("folder.png") == "cover"
    assert pictures.image_kind("artist.webp") == "artist"
    assert pictures.image_kind("cover.gif") is None
    assert pictures.image_kind("back.jpg") is None
    assert pictures.image_kind("cover") is None


def test_the_store(tmp_path: Path) -> None:
    data = picture(400, 400)
    digest = pictures.keep(tmp_path, data)
    assert digest == sha1(data)
    assert pictures.kept(tmp_path, digest) == data
    assert pictures.keep(tmp_path, data) == digest  # (once)
    assert [p.name for p in (tmp_path / "pictures").rglob("*") if p.is_file()] == [digest]

    # An ID is a SHA-1 and nothing else: not a way to read other files.
    for bad in ("../../etc/passwd", "A" * 40, digest[:39], digest + "0", ""):
        with pytest.raises(PictureError, match="Not a picture ID"):
            pictures.kept(tmp_path, bad)
        assert pictures.thumbnail_path(tmp_path, bad) is None
    with pytest.raises(PictureError, match="isn't kept any more"):
        pictures.kept(tmp_path, "0" * 40)

    # Thumbnails: small, made once, and not made of what isn't a picture.
    assert pictures.thumbnail_path(tmp_path, digest) is None
    assert pictures.thumbnail(tmp_path, data) == digest
    thumb = pictures.thumbnail_path(tmp_path, digest)
    assert thumb is not None
    assert Image.open(thumb).size == (300, 300)
    made = thumb.stat().st_mtime_ns
    pictures.thumbnail(tmp_path, data, digest)
    assert thumb.stat().st_mtime_ns == made
    junk = sha1(b"junk")
    assert pictures.thumbnail(tmp_path, b"junk") == junk
    assert pictures.thumbnail_path(tmp_path, junk) is None
    assert not list(tmp_path.rglob("*.part"))


def test_the_store_leaves_nothing_half_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(self: Path, target: Any) -> Any:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(OSError, match="No space left"):
        pictures.keep(tmp_path, picture(50, 50))
    monkeypatch.undo()
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
    # (And the next try works.)
    assert pictures.kept(tmp_path, pictures.keep(tmp_path, picture(50, 50)))


# --- applying changes -------------------------------------------------------------------------


@pytest.fixture
def album(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(the music folder, the data folder, a FLAC in it with a 1200 px cover)."""
    root, data = tmp_path / "music", tmp_path / "data"
    song = make_audio(root / "Album" / "01.flac")
    embed(song, picture(1200, 1200, colour="blue"))
    return root, data, song


def media(path: str = "Album/01.flac", reader: int = COVERS_READER) -> MediaFile:
    return MediaFile(path=path, reader=reader)


def change(old: Any, new: Any, path: str = "Album/01.flac", field: str = "picture") -> TagChange:
    return TagChange(path=path, field=field, old_value=old, new_value=new)


def skipped(run: Any) -> tuple[str, str]:
    with pytest.raises(Skip) as caught:
        run()
    return caught.value.status, str(caught.value)


def test_a_cover_is_shrunk_and_put_back(album: tuple[Path, Path, Path]) -> None:
    root, data, song = album
    before = embedded(song)
    assert before is not None
    was = sha1(before[0])

    shrink = change(was, {"from": "self", "max_px": 500})
    _apply_picture(root, data, media(), shrink, {})
    now = embedded(song)
    assert now is not None
    assert (info(now[0]).width, info(now[0]).mime) == (500, "image/jpeg")
    # The change says what was there and what's there now, and both are kept: that's undo.
    assert (shrink.old_value, shrink.new_value) == (was, sha1(now[0]))
    assert pictures.kept(data, was) == before[0]

    undo = change(shrink.new_value, shrink.old_value)
    _apply_picture(root, data, media(), undo, {})
    assert embedded(song) == before  # (the very bytes: a kept picture isn't made again)

    # Removing it keeps it too.
    remove = change(was, None)
    _apply_picture(root, data, media(), remove, {})
    assert embedded(song) is None
    assert (remove.old_value, remove.new_value) == (was, None)
    _apply_picture(root, data, media(), change(None, was), {})
    assert embedded(song) == before


def test_a_cover_that_changed_since_the_scan_is_left_alone(album: tuple[Path, Path, Path]) -> None:
    root, data, song = album
    there = song.read_bytes()
    stale = sha1(b"what the scan saw")
    status, message = skipped(
        lambda: _apply_picture(root, data, media(), change(stale, {"from": "self"}), {})
    )
    assert (status, message) == (
        "conflict",
        "The file's cover changed since it was scanned (scan again).",
    )
    status, _ = skipped(lambda: _apply_picture(root, data, media(), change(None, None), {}))
    assert status == "conflict"
    assert song.read_bytes() == there
    assert not (data / "pictures").exists()  # (nothing was about to be replaced)

    # A scan from before covers were described doesn't know what was there: whatever is, goes
    # (and is kept).
    was = sha1(embedded(song)[0])  # type: ignore[index]
    old_scan = change(None, None)
    _apply_picture(root, data, media(reader=COVERS_READER - 1), old_scan, {})
    assert embedded(song) is None
    assert old_scan.old_value == was
    assert pictures.kept(data, was)


def test_picture_changes_that_cannot_be_made(
    album: tuple[Path, Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, data, song = album
    there = song.read_bytes()
    was = sha1(embedded(song)[0])  # type: ignore[index]

    def fails(new: Any, file: str = "Album/01.flac", old: Any = was) -> tuple[str, str]:
        return skipped(lambda: _apply_picture(root, data, media(file), change(old, new), {}))

    # The file: gone, outside the music folder, or not music.
    assert fails(None, "Album/gone.flac") == (
        "failed",
        "The file isn't in the music folder any more.",
    )
    assert fails(None, "../outside.flac")[0] == "failed"
    make_audio(tmp_path / "outside" / "secret.flac")
    os.symlink(tmp_path / "outside", root / "link")
    assert fails(None, "link/secret.flac") == ("failed", "That's outside the music folder.")
    (root / "Album" / "broken.flac").write_bytes(b"not audio at all")
    status, message = fails(None, "Album/broken.flac")
    assert status == "failed" and message.startswith("Couldn't read the file")

    # The picture to write: not kept any more, from a file that changed or went, from
    # outside, of a kind nobody knows, or not a picture.
    assert fails("0" * 40) == ("failed", "That picture isn't kept any more.")
    (root / "Album" / "cover.jpg").write_bytes(picture(800, 800, colour="green"))
    folder = {"from": "folder", "path": "Album/cover.jpg", "sha1": sha1(b"another picture")}
    assert fails(folder) == (
        "conflict",
        "The picture in Album/cover.jpg changed since (scan again).",
    )
    assert fails({**folder, "path": "Album/folder.jpg"}) == (
        "conflict",
        "Album/folder.jpg isn't there any more.",
    )
    assert fails({**folder, "path": "../secret.jpg"})[0] == "failed"
    make_audio(root / "Album" / "02.flac")
    other = {"from": "embedded", "path": "Album/02.flac", "sha1": was}
    assert fails(other)[0] == "conflict"  # (that track has no cover any more)
    assert fails({"from": "somewhere"}) == ("failed", "Unknown picture source.")
    (root / "Album" / "folder.jpg").write_bytes(b"<html>")
    assert fails({"from": "folder", "path": "Album/folder.jpg", "sha1": sha1(b"<html>")}) == (
        "failed",
        "That isn't a picture Plekstender can read.",
    )
    # Shrinking the cover of a file that has none.
    assert fails({"from": "self"}, "Album/02.flac", None) == (
        "conflict",
        "The file has no cover any more.",
    )

    assert song.read_bytes() == there

    # The write itself fails (a full disk, a read-only share): the change says so, and the
    # cover that was there is in the store, whatever state the file was left in.
    def full(*args: Any, **kwargs: Any) -> None:
        raise PictureError("Couldn't write the cover: No space left on device")

    monkeypatch.setattr(picture_changes, "embed", full)
    good = {
        "from": "folder",
        "path": "Album/cover.jpg",
        "sha1": sha1((root / "Album" / "cover.jpg").read_bytes()),
    }
    assert fails(good) == ("failed", "Couldn't write the cover: No space left on device")
    assert info(pictures.kept(data, was)).width == 1200


def test_a_cover_from_another_track_or_the_folder(album: tuple[Path, Path, Path]) -> None:
    root, data, song = album
    was = sha1(embedded(song)[0])  # type: ignore[index]
    second = make_audio(root / "Album" / "02.flac")
    source = {"from": "embedded", "path": "Album/01.flac", "sha1": was}
    copied = change(None, source)
    _apply_picture(root, data, media("Album/02.flac"), copied, {})
    cover = embedded(second)
    assert cover is not None and info(cover[0]).width == 1000  # (made to fit, as any new one)
    assert copied.new_value == sha1(cover[0])

    # Plex's poster (fetched before, by its address).
    poster = picture(1500, 1500, "PNG", "yellow")
    plex = change(copied.new_value, {"from": "plex", "thumb": "/library/metadata/1/thumb/2"})
    _apply_picture(
        root, data, media("Album/02.flac"), plex, {"/library/metadata/1/thumb/2": poster}
    )
    cover = embedded(second)
    assert cover is not None
    assert (info(cover[0]).mime, info(cover[0]).width) == ("image/jpeg", 1000)


def test_folder_pictures(album: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root, data, _song = album
    cover = root / "Album" / "cover.jpg"
    poster = picture(1500, 1500, "PNG", "yellow")
    thumb = "/library/metadata/1/thumb/2"

    # A new cover.jpg from Plex's poster: a PNG, so it's made a JPEG (the name says it is).
    new = change(None, {"from": "plex", "thumb": thumb}, "Album/cover.jpg", "image")
    described = _apply_image(root, data, new, {thumb: poster})
    assert described is not None
    written = cover.read_bytes()
    assert (info(written).mime, info(written).width) == ("image/jpeg", 1500)
    assert (described["sha1"], described["width"], described["size"]) == (
        sha1(written),
        1500,
        len(written),
    )
    assert (new.old_value, new.new_value) == (None, sha1(written))
    assert pictures.thumbnail_path(data, sha1(written)) is not None
    # (A .png keeps what it's given.)
    as_png = change(None, {"from": "plex", "thumb": thumb}, "Album/folder.png", "image")
    _apply_image(root, data, as_png, {thumb: poster})
    assert (root / "Album" / "folder.png").read_bytes() == poster

    # Changed since the scan: left alone.
    stale = change(sha1(b"what the scan saw"), None, "Album/cover.jpg", "image")
    assert skipped(lambda: _apply_image(root, data, stale, {})) == (
        "conflict",
        "The picture there changed since it was scanned (scan again).",
    )
    gone = change(sha1(written), None, "Album/gone.jpg", "image")
    assert skipped(lambda: _apply_image(root, data, gone, {}))[0] == "conflict"
    assert cover.read_bytes() == written

    # Not a plain file there, or not in the music folder: never written to.
    (root / "Album" / "front.jpg").mkdir()
    folder = change(None, {"from": "plex", "thumb": thumb}, "Album/front.jpg", "image")
    assert skipped(lambda: _apply_image(root, data, folder, {thumb: poster})) == (
        "failed",
        "That isn't a plain file.",
    )
    elsewhere = root.parent / "elsewhere.jpg"
    elsewhere.write_bytes(written)
    os.symlink(elsewhere, root / "Album" / "album.jpg")
    link = change(sha1(written), None, "Album/album.jpg", "image")
    assert skipped(lambda: _apply_image(root, data, link, {})) == (
        "failed",
        "That isn't a plain file.",
    )
    outside = change(None, {"from": "plex", "thumb": thumb}, "../cover.jpg", "image")
    assert skipped(lambda: _apply_image(root, data, outside, {thumb: poster}))[0] == "failed"
    assert elsewhere.read_bytes() == written and not (root.parent / "cover.jpg").exists()

    # A write that fails halfway: the picture that was there is still there, whole, and
    # nothing half-written is left beside it in the music folder.
    other = picture(900, 900, colour="green")
    (root / "Album" / "artist.jpg").write_bytes(other)
    replace = Path.replace

    def fails(self: Path, target: Any) -> Any:
        if self.name.endswith(".plekstender"):
            raise OSError(28, "No space left on device")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fails)
    swap = change(
        sha1(written),
        {"from": "folder", "path": "Album/artist.jpg", "sha1": sha1(other)},
        "Album/cover.jpg",
        "image",
    )
    with pytest.raises(OSError, match="No space left"):
        _apply_image(root, data, swap, {})
    monkeypatch.undo()
    assert cover.read_bytes() == written
    assert sorted(p.name for p in (root / "Album").iterdir() if p.name.startswith(".")) == []
    assert swap.status is None and swap.old_value == sha1(written)  # (as it was asked)

    # Removed, and put back from the store (undo).
    remove = change(sha1(written), None, "Album/cover.jpg", "image")
    assert _apply_image(root, data, remove, {}) is None
    assert not cover.exists()
    back = change(None, remove.old_value, "Album/cover.jpg", "image")
    _apply_image(root, data, back, {})
    assert cover.read_bytes() == written
    # A new folder, for a picture where there was none.
    deep = change(None, sha1(written), "New/Album/cover.jpg", "image")
    _apply_image(root, data, deep, {})
    assert (root / "New" / "Album" / "cover.jpg").read_bytes() == written
