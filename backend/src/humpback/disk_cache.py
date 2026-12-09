"""Folders under the data folder that only hold what can be made again (clips, conversions,
covers from Plex): kept under a size, the files least recently used going first."""

from __future__ import annotations

import time
from pathlib import Path

# A file still being written (".part") is left alone for this long (s).
STALE_PART = 24 * 3600.0


def trim(root: Path, max_bytes: int, pattern: str = "*") -> int:
    """Remove the files in `root` least recently made or used (by their modification time)
    until it's under `max_bytes`. Files still being written (".part") are left, unless they're
    a day old (a process stopped while writing). Returns how
    many were removed."""
    if not root.exists():
        return 0
    found = []
    for path in root.rglob(pattern):
        try:
            if not path.is_file():
                continue
            stat = path.stat()
            if path.suffix == ".part":
                # (Left by a process that stopped while writing it: gone after a day.)
                if time.time() - stat.st_mtime > STALE_PART:
                    path.unlink(missing_ok=True)
                continue
            found.append((stat.st_mtime, stat.st_size, path))
        except OSError:  # (gone meanwhile)
            continue
    found.sort(key=lambda f: f[0])
    total = sum(size for _, size, _ in found)
    removed = 0
    for _, size, path in found:
        if total <= max_bytes:
            break
        total -= size
        path.unlink(missing_ok=True)
        removed += 1
    return removed
