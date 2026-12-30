"""The files that scheduled backups share (humpback.backup_store): only what has changed is added,
and each backup can be deleted, or restored, without the others."""

from __future__ import annotations

import os
import shutil
import sqlite3
import zipfile
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from humpback import backup, backup_store, restore, sonic_copy
from humpback.backup import BackupError, Plan, Progress
from humpback.backup_store import Store
from tests.test_backup import _dumped, _fake_plan, _results, _touch


@pytest.fixture
def plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Plan:
    monkeypatch.setattr(sonic_copy, "TRACKS", 3)
    plan = _fake_plan(tmp_path, "echo dumped")  # (with fonts/one.ttf)
    _touch(plan.data_dir / "covers" / "ab" / "ab.jpg", b"a cover" * 100)
    _touch(plan.data_dir / "covers" / "cd" / "cd.jpg", b"another" * 100)
    plan.sonic = _results(tmp_path / "sonic" / "sonic.db", 7)
    plan.shared = True
    (tmp_path / "music").mkdir()
    return plan


def _made(plan: Plan, tmp_path: Path, name: str) -> tuple[Path, set[str]]:
    """A backup of that name, and the shared files it added."""
    target = tmp_path / "music" / backup.FOLDER / f"{name}.zip"
    store = Store(target.parent)
    before = store.there()
    size = backup.make(plan, target, Progress())
    added = store.there() - before
    assert size == target.stat().st_size + sum(store.path(i).stat().st_size for i in added)
    return target, added


def _restored(file: Path, to: Path) -> tuple[dict[str, bytes], list[str]]:
    """The data folder and the sonic analysis, put back somewhere else."""
    with zipfile.ZipFile(file) as z:
        found = restore._shared(z)
        assert found is not None
        restore._check_shared(*found)
        restore._files(z, to / "data")
        assert restore._sonic(z, _touch(to / "sonic.db"))
    files = {
        p.relative_to(to / "data").as_posix(): p.read_bytes()
        for p in (to / "data").rglob("*")
        if p.is_file()
    }
    return files, _dumped(to / "sonic.db")


def _data(plan: Plan) -> dict[str, bytes]:
    root = plan.data_dir
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_only_what_has_changed(plan: Plan, tmp_path: Path) -> None:
    assert plan.sonic is not None
    one, added = _made(plan, tmp_path, "one")
    # Three files, and the analysis: what isn't by track, and three tables for 3, 3 and 1.
    assert len(added) == 3 + 10
    store = Store(one.parent)
    assert {store.path(i).stat().st_mode & 0o777 for i in added} == {0o600}
    assert store.root.stat().st_mode & 0o777 == 0o700
    first = (_data(plan), _dumped(plan.sonic))

    assert _made(plan, tmp_path, "two")[1] == set()

    # A cover changes, one goes, and a new one is like one that's there. A track is analysed, and
    # another's file gets a new name.
    _touch(plan.data_dir / "covers" / "ab" / "ab.jpg", b"changed")
    (plan.data_dir / "covers" / "cd" / "cd.jpg").unlink()
    _touch(plan.data_dir / "covers" / "ef" / "ef.jpg", b"another" * 100)
    with closing(sqlite3.connect(plan.sonic)) as db:
        db.execute("INSERT INTO tracks VALUES ('aaa', 1)")
        db.execute("UPDATE files SET path = 'new.flac' WHERE audio_id = 'id001'")
        db.commit()
    three, added = _made(plan, tmp_path, "three")
    assert len(added) == 3  # the cover, the last tracks, and the first files

    # Each is as things were when it was made.
    assert _restored(one, tmp_path / "back" / "1") == first
    assert _restored(three, tmp_path / "back" / "3") == (_data(plan), _dumped(plan.sonic))
    # And a copy of a restored analysis is cut where it was.
    plan.sonic = tmp_path / "back" / "3" / "sonic.db"
    assert _made(plan, tmp_path, "four")[1] == set()


def test_a_file_that_only_looks_changed(plan: Plan, tmp_path: Path) -> None:
    _made(plan, tmp_path, "one")
    os.utime(plan.data_dir / "covers" / "ab" / "ab.jpg", (1, 1))
    assert _made(plan, tmp_path, "two")[1] == set()


def test_what_no_backup_needs_goes(plan: Plan, tmp_path: Path) -> None:
    one, first = _made(plan, tmp_path, "one")
    _touch(plan.data_dir / "covers" / "ab" / "ab.jpg", b"changed")
    two, added = _made(plan, tmp_path, "two")
    store = Store(one.parent)
    _touch(store.root / "half-written")
    store.clear()
    assert store.there() == first | added
    assert not (store.root / "half-written").exists()

    # The first goes: the second is still whole.
    one.unlink()
    store.clear()
    assert len(first - store.there()) == 1  # (the cover, as it was)
    assert _restored(two, tmp_path / "back")[0] == _data(plan)

    # While there's a backup that can't be read, nothing is deleted.
    bad = _touch(one.with_name("bad.zip"), b"no zip")
    two.rename(tmp_path / "elsewhere.zip")
    store.clear()
    assert store.there()
    bad.unlink()
    store.clear()
    assert not store.root.exists()


def test_stopped_or_failed_leaves_the_others(plan: Plan, tmp_path: Path) -> None:
    one, first = _made(plan, tmp_path, "one")
    _touch(plan.data_dir / "covers" / "ab" / "ab.jpg", b"changed")

    class Stops(Progress):
        def add(self, size: int) -> None:
            self.stop = self.step == "sonic"
            super().add(size)

    with pytest.raises(backup.Stopped):
        backup.make(plan, one.with_name("two.zip"), Stops())
    assert Store(one.parent).there() == first
    assert sorted(p.name for p in one.parent.iterdir()) == ["files", "one.zip"]
    # What a stopped worker leaves isn't taken for the real thing.
    [new] = _made(plan, tmp_path, "two")[1]
    one.with_name("two.zip").unlink()
    path = Store(one.parent).path(new)
    path.write_bytes(b"")
    two = one.with_name("two.zip")
    backup.make(plan, two, Progress())
    assert path.read_bytes() == b"changed"


def _fails() -> Iterator[bytes]:
    raise sqlite3.OperationalError("locked")
    yield b""


def test_damaged_ones_are_found_and_written_again(
    plan: Plan, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, first = _made(plan, tmp_path, "one")
    store = Store(one.parent)
    for id_ in first:
        store.path(id_).write_bytes(b"spoilt")
    with zipfile.ZipFile(one) as z, pytest.raises(BackupError, match="13 of the backup's 13"):
        restore._check_shared(*(restore._shared(z) or pytest.fail()))
    # Each is read again within so many backups. It's never deleted for it, even if the backup
    # then fails: it may only have been unreadable for a moment.
    with monkeypatch.context() as m:
        m.setattr(backup_store, "PARTS", 1)
        m.setattr(plan, "pg_dump", "/nowhere")
        with pytest.raises(BackupError, match="pg_dump"):
            backup.make(plan, one.with_name("fails.zip"), Progress())
        assert store.there() == first
        m.setattr(plan, "pg_dump", str(tmp_path / "pg_dump"))
        m.setattr(sonic_copy, "pieces", lambda _: _fails())
        with pytest.raises(BackupError, match="sonic"):
            backup.make(plan, one.with_name("fails.zip"), Progress())
        assert store.there() == first
    for n in range(backup_store.PARTS):
        backup.make(plan, one.with_name(f"again-{n}.zip"), Progress())
    assert all(store.right(i) for i in first)
    assert _restored(one, tmp_path / "back")[0] == _data(plan)
    # One that's gone altogether is there again after the next.
    store.path(min(first)).unlink()
    assert _made(plan, tmp_path, "last")[1] == {min(first)}

    monkeypatch.setattr(Store, "right", lambda *_: False)
    _touch(plan.data_dir / "fonts" / "two.ttf", b"more")
    with pytest.raises(BackupError, match="read back"):
        _made(plan, tmp_path, "not-read-back")


def test_not_without_its_files(plan: Plan, tmp_path: Path) -> None:
    one, _ = _made(plan, tmp_path, "one")
    alone = tmp_path / "alone" / "one.zip"
    alone.parent.mkdir()
    shutil.copy(one, alone)
    with zipfile.ZipFile(alone) as z, pytest.raises(BackupError, match="copy the whole"):
        restore._check_shared(*(restore._shared(z) or pytest.fail()))


def test_a_list_cant_point_elsewhere(tmp_path: Path) -> None:
    for id_ in ("../../etc/passwd", "ab", "A" * 64):
        with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
            z.writestr("files.json", f'{{"part": 0, "sonic": [], "files": [["x", 1, 1, "{id_}"]]}}')
        with zipfile.ZipFile(tmp_path / "a.zip") as z, pytest.raises(BackupError, match="damaged"):
            restore._shared(z)
