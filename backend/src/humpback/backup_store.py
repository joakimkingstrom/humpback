"""What the scheduled backups of a folder share: `.humpback-backup/files`, where each file is kept
once, however many of them have it. So a new backup only adds what has changed.

A file goes by the SHA-256 of what's in it (`ab/ab12…`, with `.gz` when it's packed), so the same
file is never there twice, and one that's damaged can be told. Each backup lists the files it
needs (`LIST`, in its zip). None depends on another backup: any can be deleted, and then what no
list in the folder names goes too (`clear`).

Only files a finished backup names count as being there. Others may be half written, from a
worker that was stopped, and are written again."""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import logging
import os
import re
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, cast

log = logging.getLogger(__name__)

FOLDER = "files"
LIST = "files.json"  # in a backup's zip
CHUNK = 1024 * 1024
# Each backup reads one part in so many of what was there again: all of it, over that many.
PARTS = 16
_ID = re.compile(r"[0-9a-f]{64}(\.gz)?")


@dataclass(frozen=True)
class Kept:
    """A file of the data folder, as a backup has it."""

    name: str  # under the data folder
    size: int
    mtime: int  # in nanoseconds
    id: str


@dataclass
class Listing:
    """What a backup needs of the shared files."""

    files: list[Kept] = field(default_factory=list)
    sonic: list[str] = field(default_factory=list)
    part: int = 0  # the part of the files that was read again for it

    def ids(self) -> set[str]:
        return {f.id for f in self.files} | set(self.sonic)

    def dumps(self) -> str:
        files = [[f.name, f.size, f.mtime, f.id] for f in self.files]
        return json.dumps({"part": self.part, "files": files, "sonic": self.sonic})


def listing(z: zipfile.ZipFile) -> Listing | None:
    """What this backup needs of the shared files; none if it's whole by itself. Raises
    ValueError for a list that's no good."""
    if LIST not in z.namelist():
        return None
    try:
        said = json.loads(z.read(LIST))
        files = [Kept(str(n), int(s), int(m), str(i)) for n, s, m, i in said["files"]]
        found = Listing(files, [str(i) for i in said["sonic"]], int(said["part"]))
    except (KeyError, TypeError, ValueError, zipfile.BadZipFile, zlib.error) as exc:
        raise ValueError("The list of files is damaged") from exc
    if not all(_ID.fullmatch(i) for i in found.ids()):
        raise ValueError("The list of files is damaged")
    return found


def _read(path: Path) -> Listing | None:
    with zipfile.ZipFile(path) as z:
        return listing(z)


class Store:
    """The shared files of one folder (`.humpback-backup`)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.root = folder / FOLDER

    def path(self, id_: str) -> Path:
        return self.root / id_[:2] / id_

    def there(self) -> set[str]:
        """The files that are there, by their names alone."""
        found: set[str] = set()
        with contextlib.suppress(FileNotFoundError):
            for at in self.root.iterdir():
                if at.is_dir():
                    found.update(p.name for p in at.iterdir() if _ID.fullmatch(p.name))
        return found

    def open(self, id_: str) -> IO[bytes]:
        path = self.path(id_)
        return cast(IO[bytes], gzip.open(path)) if id_.endswith(".gz") else path.open("rb")

    def right(self, id_: str, on_read: Callable[[int], None] = lambda _: None) -> bool:
        """Whether what's in it is still what was put there."""
        said = hashlib.sha256()
        try:
            with self.open(id_) as source:
                while chunk := source.read(CHUNK):
                    said.update(chunk)
                    on_read(len(chunk))
        except OSError, EOFError, zlib.error:
            return False
        return said.hexdigest() == id_[:64]

    def clear(self) -> None:
        """Delete what no backup in the folder needs. While one is being made, its new files look
        just like that: only between them."""
        if not self.root.is_dir():
            return
        needed: set[str] = set()
        try:
            for backup in self.folder.glob("*.zip"):
                if found := _read(backup):
                    needed |= found.ids()
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            log.warning("a backup's list can't be read, so no shared files are deleted: %s", exc)
            return
        for at in self.root.iterdir():
            if not at.is_dir():
                at.unlink(missing_ok=True)  # (half written)
                continue
            for path in at.iterdir():
                if path.name not in needed:
                    path.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                at.rmdir()  # (only if it's empty)
        with contextlib.suppress(OSError):
            self.root.rmdir()


class Adding:
    """A backup being made: what's there already, and what it adds."""

    def __init__(self, store: Store, on_write: Callable[[int], None] = lambda _: None) -> None:
        self.store = store
        self.list = Listing()
        self.added: dict[str, int] = {}  # with their sizes on the disk
        self._on_write = on_write
        self.last: Listing | None = None
        self._named: set[str] = set()  # by the backups there are
        for path in sorted(store.folder.glob("*.zip"), key=lambda p: p.stat().st_mtime):
            try:
                found = _read(path)
            except (OSError, ValueError, zipfile.BadZipFile) as exc:
                log.warning("%s can't be read: %s", path, exc)
                continue
            if found is not None:
                self._named |= found.ids()
                self.last = found
        self.known = self._named & store.there()
        before = self.last.files if self.last else []
        self._before = {f.name: f for f in before if f.id in self.known}
        self.list.part = (self.last.part + 1) % PARTS if self.last else 0

    def again(self) -> list[str]:
        """Those whose turn it is to be read again."""
        return sorted(i for i in self.known if int(i[:4], 16) % PARTS == self.list.part)

    def damaged(self, id_: str) -> None:
        """It's written again if it's still needed. (Not deleted: perhaps it only couldn't be read
        just now, and an older backup has it.)"""
        log.warning("a shared file of the backups is damaged, or can't be read: %s", id_)
        self.known.discard(id_)
        self._before = {n: f for n, f in self._before.items() if f.id != id_}

    def unchanged(self, name: str, path: Path) -> Kept | None:
        """The file as the last backup has it, if it hasn't changed since (going by its size and
        date). Raises FileNotFoundError."""
        was, at = self._before.get(name), path.stat()
        same = was is not None and (was.size, was.mtime) == (at.st_size, at.st_mtime_ns)
        return was if same else None

    def file(self, name: str, source: IO[bytes], pack: bool, read: Callable[[int], None]) -> None:
        """Take this file of the data folder, reading it whole."""
        at = os.fstat(source.fileno())
        self.list.files.append(
            Kept(name, at.st_size, at.st_mtime_ns, self._put(source, pack, read))
        )

    def sonic(self, piece: bytes) -> None:
        id_ = hashlib.sha256(piece).hexdigest() + ".gz"
        if id_ not in self.known:
            with self._written() as (part, out):
                with gzip.GzipFile("", "wb", 1, out, 0) as packed:
                    packed.write(piece)
                out.flush()
                self._keep(part, id_)
        self.list.sonic.append(id_)

    def _put(self, source: IO[bytes], pack: bool, read: Callable[[int], None]) -> str:
        said = hashlib.sha256()
        with self._written() as (part, out):
            into: IO[bytes] = gzip.GzipFile("", "wb", 6, out, 0) if pack else out  # type: ignore[assignment]
            while chunk := source.read(CHUNK):
                said.update(chunk)
                into.write(chunk)
                read(len(chunk))
            if pack:
                into.close()
            out.flush()
            id_ = said.hexdigest() + (".gz" if pack else "")
            if id_ not in self.known:
                self._keep(part, id_)
        return id_

    @contextlib.contextmanager
    def _written(self) -> Iterator[tuple[Path, IO[bytes]]]:
        """A file to write in, gone afterwards unless it's kept."""
        self.store.root.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.store.root, delete=False) as out:  # (0600)
            part = Path(out.name)
            try:
                yield part, out
            finally:
                part.unlink(missing_ok=True)

    def _keep(self, part: Path, id_: str) -> None:
        size = part.stat().st_size
        path = self.store.path(id_)
        path.parent.mkdir(mode=0o700, exist_ok=True)
        part.replace(path)
        self.known.add(id_)
        self.added[id_] = size
        self._on_write(size)

    def undo(self) -> None:
        """It isn't finished: what it added goes, but for what it repaired."""
        for id_ in self.added.keys() - self._named:
            with contextlib.suppress(OSError):
                self.store.path(id_).unlink(missing_ok=True)

    def missing(self) -> set[str]:
        return self.list.ids() - self.store.there()
