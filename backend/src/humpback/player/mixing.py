"""How well one track follows another by key and tempo, the way DJs mix: a pick that's in a
key that fits the last track's, or at about its tempo, is likelier.

Both come from our own analysis of the tracks (humpback-sonic's measurements, in
track_analyses), and both are sometimes wrong (the tempo by a factor of two), so this only
leans a pick, never rules one out, and leans less the less sure the measurement was. A track
that hasn't been analysed is neither likelier nor less likely.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

KEYS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# How much likelier the best fit is, for each of key and tempo (so 4 times for both).
MOST = 2.0
# How well keys go together: the same key or its relative (C major and A minor share their
# notes); a fifth either way (one note differs).
SAME, FIFTH = 1.0, 0.7
# Tempos this close fit (as a share of the tempo); half and double time count as the same.
TEMPO_NEAR = 0.08
# A key's strength is how well the track's notes fit the key's (most are 0.5 to 0.9); a
# tempo's is how strongly the beat repeats (most are 0.2 to 0.6). Sure from here up, and
# not at all from here down:
KEY_SURE, KEY_UNSURE = 0.85, 0.5
TEMPO_SURE, TEMPO_UNSURE = 0.5, 0.1


@dataclass(frozen=True)
class Mix:
    """What a DJ needs to know of a track: its key as a place on the circle of fifths (a
    minor key at its relative major's), its tempo, and how sure each is (0 to 1)."""

    wheel: int | None = None
    key_sure: float = 0.0
    bpm: float | None = None
    tempo_sure: float = 0.0


def _sure(strength: float | None, unsure: float, sure: float) -> float:
    if strength is None:
        return 0.0
    return max(0.0, min(1.0, (strength - unsure) / (sure - unsure)))


def mix(
    key: str | None,
    mode: str | None,
    key_strength: float | None,
    bpm: float | None,
    tempo_strength: float | None,
) -> Mix:
    """A track's Mix from its measurements (any of them missing)."""
    wheel = None
    if key in KEYS and mode in ("major", "minor"):
        tonic = KEYS.index(key)
        if mode == "minor":
            tonic = (tonic + 3) % 12  # its relative major
        wheel = tonic * 7 % 12  # semitones to steps round the circle of fifths
    return Mix(
        wheel=wheel,
        key_sure=_sure(key_strength, KEY_UNSURE, KEY_SURE) if wheel is not None else 0.0,
        bpm=bpm if bpm and bpm > 0 else None,
        tempo_sure=_sure(tempo_strength, TEMPO_UNSURE, TEMPO_SURE) if bpm and bpm > 0 else 0.0,
    )


def key_fit(a: Mix, b: Mix) -> float:
    """0 to 1: how well the keys go together, less when either is unsure."""
    if a.wheel is None or b.wheel is None:
        return 0.0
    apart = min((a.wheel - b.wheel) % 12, (b.wheel - a.wheel) % 12)
    fit = SAME if apart == 0 else FIFTH if apart == 1 else 0.0
    return fit * min(a.key_sure, b.key_sure)


def tempo_fit(a: Mix, b: Mix) -> float:
    """0 to 1: how close the tempos are (half and double time too), less when either is
    unsure."""
    if a.bpm is None or b.bpm is None:
        return 0.0
    octaves = math.log2(b.bpm / a.bpm)
    off = min(abs(octaves - k) for k in (-1, 0, 1))
    near = max(0.0, 1 - off / math.log2(1 + TEMPO_NEAR))
    return near * min(a.tempo_sure, b.tempo_sure)


def follows(after: Mix | None, song: Mix | None) -> float:
    """How much likelier `song` is after `after`: 1 (nothing known, or nothing fits) up to
    MOST squared (its key fits and its tempo's the same, both surely)."""
    if after is None or song is None:
        return 1.0
    return float(MOST ** (key_fit(after, song) + tempo_fit(after, song)))


_MIXES = """
    SELECT rating_key, measures->>'key', measures->>'mode',
           CAST(measures->>'key_strength' AS float8), CAST(measures->>'tempo_bpm' AS float8),
           CAST(measures->>'tempo_strength' AS float8)
    FROM track_analyses
    WHERE library_id = :library_id AND rating_key = ANY(:keys)
"""


async def mixes(db: AsyncSession, library_id: int, keys: list[int]) -> dict[int, Mix]:
    """The Mix of each of these tracks that has been analysed."""
    out: dict[int, Mix] = {}
    for start in range(0, len(keys), 20_000):
        rows = await db.execute(
            text(_MIXES), {"library_id": library_id, "keys": keys[start : start + 20_000]}
        )
        for key, *measured in rows.all():
            found = mix(*measured)
            if found.wheel is not None or found.bpm is not None:
                out[int(key)] = found
    return out
