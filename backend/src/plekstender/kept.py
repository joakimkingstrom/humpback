"""Numbers a web process keeps for a while between requests, instead of working them out
again each time: the ones that are slow to count and slow to change ("Heard so far", the
achievements' numbers). Each process has its own (see "More than one web process" in
docs/architecture.md): two of them may be up to the keeping time apart, which is the same
as one of them being that old."""

from __future__ import annotations

import time
from collections.abc import Hashable

_all: list[Kept] = []  # type: ignore[type-arg]


class Kept[V]:
    def __init__(self, keep_for: float = 3600.0, most: int = 1024) -> None:
        self.keep_for = keep_for
        self.most = most
        self._kept: dict[Hashable, tuple[float, V]] = {}
        _all.append(self)

    def get(self, key: Hashable) -> V | None:
        hit = self._kept.get(key)
        return hit[1] if hit is not None and time.monotonic() - hit[0] < self.keep_for else None

    def put(self, key: Hashable, value: V) -> V:
        self._kept.pop(key, None)  # (so it's the newest)
        self._kept[key] = (time.monotonic(), value)
        while len(self._kept) > self.most:  # (the oldest goes)
            self._kept.pop(next(iter(self._kept)))
        return value

    def forget(self) -> None:
        self._kept.clear()


def forget_all() -> None:
    """(For tests: nothing kept.)"""
    for kept in _all:
        kept.forget()
