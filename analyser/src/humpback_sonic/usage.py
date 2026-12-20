"""What the analyser uses, kept beside its results for Humpback's Server stats: every minute,
usage.json says its CPU (as a share of the whole machine), its memory, and how many tracks
it has left, read from its container's own numbers (cgroup v2). Nothing is written where
they can't be read."""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")
EVERY = 60.0
FILE = "usage.json"

_left: int | None = None


def left(n: int | None) -> None:
    """How many tracks it has left (None: not working through any)."""
    global _left
    _left = n


def cpu_usec(root: Path = CGROUP) -> int | None:
    try:
        for line in (root / "cpu.stat").read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == "usage_usec":
                return int(value)
    except (OSError, ValueError):
        return None
    return None


def memory(root: Path = CGROUP) -> int | None:
    """In use, as `docker stats` counts it: without the file cache it could give back."""
    try:
        current = int((root / "memory.current").read_text().strip())
        inactive = 0
        for line in (root / "memory.stat").read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == "inactive_file":
                inactive = int(value)
    except (OSError, ValueError):
        return None
    return max(0, current - inactive)


def write(
    folder: Path, before: tuple[int, float] | None, root: Path = CGROUP
) -> tuple[int, float] | None:
    """Write usage.json in `folder`; returns this reading, for the next one's CPU."""
    used = cpu_usec(root)
    if used is None:
        return None
    now = (used, time.monotonic())
    cpu = None
    if before is not None and now[1] > before[1]:
        cpu = round(
            100 * (now[0] - before[0]) / 1e6 / ((now[1] - before[1]) * (os.cpu_count() or 1)), 1
        )
    data = {
        "at": dt.datetime.now(dt.UTC).isoformat(),
        "cpu": cpu,
        "memory": memory(root),
        "left": _left,
    }
    try:
        tmp = folder / f".{FILE}.tmp"
        tmp.write_text(json.dumps(data))
        tmp.replace(folder / FILE)
    except OSError:
        pass
    return now


def keep_writing(folder: Path) -> None:
    """Write usage.json every minute, in a thread of its own, for as long as the analyser runs."""

    if cpu_usec() is None:
        return  # (not in a container: nothing to say)
    # (An Event's wait, not time.sleep: that's the watch loop's to fake in tests.)
    pause = threading.Event()

    def run() -> None:
        before = write(folder, None)
        while True:
            pause.wait(EVERY)
            before = write(folder, before)

    threading.Thread(target=run, name="usage", daemon=True).start()
