"""What the machine and this container use, read from Linux's own numbers: /proc for the whole
machine (a container sees the machine's there), and the container's cgroup (v2) for its own.
None where they can't be read: not Linux, or no cgroup v2."""

from __future__ import annotations

import math
import os
from pathlib import Path

PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")


def cores() -> int:
    return os.cpu_count() or 1


def cpu_times(root: Path = PROC) -> tuple[int, int] | None:
    """The machine's CPU time so far, busy and in all (in clock ticks, all cores together)."""
    try:
        first = (root / "stat").read_text().splitlines()[0].split()
    except OSError, IndexError:
        return None
    if not first or first[0] != "cpu":
        return None
    ticks = [int(x) for x in first[1:9]]  # user nice system idle iowait irq softirq steal
    idle = ticks[3] + (ticks[4] if len(ticks) > 4 else 0)
    total = sum(ticks)
    return total - idle, total


def busy_share(before: tuple[int, int] | None, after: tuple[int, int] | None) -> float | None:
    """How busy the machine was between two readings of `cpu_times`, in percent."""
    if before is None or after is None or after[1] <= before[1]:
        return None
    return round(100 * (after[0] - before[0]) / (after[1] - before[1]), 1)


def memory(root: Path = PROC) -> tuple[int, int] | None:
    """The machine's memory in use and in all (bytes): in use leaves out what the system
    keeps as cache and would give back (MemAvailable)."""
    try:
        lines = (root / "meminfo").read_text().splitlines()
    except OSError:
        return None
    values: dict[str, int] = {}
    for line in lines:
        name, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            values[name] = int(parts[0]) * 1024
    total, available = values.get("MemTotal"), values.get("MemAvailable")
    if not total or available is None:
        return None
    return total - available, total


def own_cpu_usec(root: Path = CGROUP) -> int | None:
    """The CPU time this container has used so far (microseconds, all cores together)."""
    try:
        for line in (root / "cpu.stat").read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == "usage_usec":
                return int(value)
    except OSError, ValueError:
        return None
    return None


def own_memory(root: Path = CGROUP) -> int | None:
    """The memory this container uses (bytes), as `docker stats` counts it: without the file
    cache it could give back."""
    try:
        current = int((root / "memory.current").read_text().strip())
    except OSError, ValueError:
        return None
    inactive = 0
    try:
        for line in (root / "memory.stat").read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == "inactive_file":
                inactive = int(value)
    except OSError, ValueError:
        pass
    return max(0, current - inactive)


def own_share(before: tuple[int, float] | None, after: tuple[int, float] | None) -> float | None:
    """This container's CPU between two readings of (`own_cpu_usec`, monotonic seconds), as a
    share of the whole machine (percent)."""
    if before is None or after is None or after[1] <= before[1]:
        return None
    used = (after[0] - before[0]) / 1_000_000
    return round(100 * used / ((after[1] - before[1]) * cores()), 1)


def own_cores(root: Path = CGROUP) -> int:
    """The cores this container may use: the machine's, or fewer when its cgroup gives it
    less time (cpu.max, "quota period": a quota of two periods is two cores' worth)."""
    try:
        quota, _, period = (root / "cpu.max").read_text().strip().partition(" ")
        if quota != "max":
            return max(1, min(cores(), math.ceil(int(quota) / int(period))))
    except OSError, ValueError, ZeroDivisionError:
        pass
    return cores()
