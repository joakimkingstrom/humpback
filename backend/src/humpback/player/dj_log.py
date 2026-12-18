"""Why the DJs picked what they picked, for dev mode's panel (see private/dev-mode.md): a line
for each choice (a guest DJ's tracks, a station's picks and the bridges between them), the
latest MOST for each person, in this process's memory only. Nothing's noted outside dev mode.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Sequence

from humpback.config import get_settings

MOST = 200
_lines: dict[int, deque[tuple[float, str]]] = {}


def on() -> bool:
    return get_settings().mode.strip().lower() == "dev"


def note(user_id: int, text: str) -> None:
    """A line for the person's DJ log, now (in dev mode)."""
    if on():
        _lines.setdefault(user_id, deque(maxlen=MOST)).append((time.time(), text))


def read(user_id: int) -> list[tuple[float, str]]:
    """The person's DJ log, oldest first: (when, seconds since the epoch; the line)."""
    return list(_lines.get(user_id, ()))


def named(artist: str | None, title: str) -> str:
    """The track as "Artist · Title", big to small."""
    return f"{artist} · {title}" if artist else title


def nth(rank: int) -> str:
    """1 → "closest", 2 → "2nd closest", …"""
    if rank <= 1:
        return "closest"
    suffix = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{suffix} closest"


def rank_in(key: int, near: Sequence[int]) -> str:
    """Where a track is among another's nearest, in words."""
    return (
        f"the {nth(near.index(key) + 1)} of {len(near)}" if key in near else "not among its nearest"
    )
