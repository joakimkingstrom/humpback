"""Which instruments are heard in each track, and where: for the instrument rule in
playlists, instrument radios, and checking by ear (the Sonic page).

The analyser keeps CLAP's numbers for every ten seconds of a track, and the numbers of each
instrument's phrase ("a Hammond organ"; humpback-sonic's `words` table). A stretch and a phrase
that point the same way match. But a phrase's score alone says little: some phrases score
high on everything. So each stretch's score for an instrument is measured against how
stretches usually score for it, across the library: an instrument "plays" in a stretch that
scores well above its usual (PLAYS spreads above the middle).

This is the analysis's own guess, from words alone, before anyone has told it what's right:
it hears some instruments well and confuses others.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file
from humpback.db.models import SonicImport, TrackAnalysis, TrackInstrument

KIND = "instrument"
# A stretch has the instrument when it scores this many spreads above the library's middle.
PLAYS = 2.0
# Kept: tracks with the instrument in at least this share of their stretches.
KEPT = 0.1
# A track "has" it (counts, lists) from this share.
HAS = 0.2
# "How much" of a track, for filters and radios: the share of its stretches, from a touch
# to all through (Instrument.much, 0-4).
MUCH = (KEPT, HAS, 0.35, 0.5, 0.7)
# The top of the digits' scale, in spreads.
MOST = 4.5


def _heard(
    path: Path, ours: set[str]
) -> tuple[list[str], list[tuple[str, int, float, float, str]]]:
    """(the instruments, [(audio id, which instrument, share, peak, along)])."""
    found = sonic_file.words(path, KIND)
    if not found:
        return [], []
    names = [name for name, _ in found]
    phrases = np.stack([numbers for _, numbers in found])
    scores: dict[str, Any] = {}
    after = ""
    while batch := sonic_file.windows(path, after, 500):
        after = batch[-1][0]
        for audio_id, stretches in batch:
            if audio_id in ours and stretches.shape[1] == phrases.shape[1]:
                lengths = np.maximum(np.linalg.norm(stretches, axis=1, keepdims=True), 1e-9)
                scores[audio_id] = ((stretches / lengths) @ phrases.T).astype(np.float16)
    if not scores:
        return names, []
    every = np.concatenate(list(scores.values())).astype(np.float32)
    middle = every.mean(axis=0)
    spread = np.maximum(every.std(axis=0), 1e-6)
    del every
    out = []
    for audio_id, raw in scores.items():
        above = (raw.astype(np.float32) - middle) / spread
        share = (above >= PLAYS).mean(axis=0)
        clearest = max(1, len(above) // 5)
        for which in np.flatnonzero(share >= KEPT):
            column = above[:, which]
            digits = np.clip(column / MOST * 9, 0, 9).astype(int)
            out.append(
                (
                    audio_id,
                    int(which),
                    round(float(share[which]), 4),
                    round(float(np.sort(column)[-clearest:].mean()), 3),
                    "".join(str(d) for d in digits),
                )
            )
    return names, out


def _mark(path: Path) -> str | None:
    found = sonic_file.words(path, KIND)
    if not found:
        return None
    seen = hashlib.sha256()
    for name, numbers in found:
        seen.update(name.encode())
        seen.update(np.asarray(numbers, dtype="<f4").tobytes())
    return seen.hexdigest()[:16]


async def hear(db: AsyncSession, sonic_db: Path, library_id: int) -> int | None:
    """Work out which instruments are heard in each of the server's analysed tracks, when
    the analyser's words or the analysed tracks have changed. Returns how many (track,
    instrument) pairs were kept; None when nothing was done."""
    found = await db.get(SonicImport, library_id)
    if found is None:
        return None
    try:
        mark = await asyncio.to_thread(_mark, sonic_db)
    except sonic_file.Unreadable:
        return None
    ours = set(
        await db.scalars(
            select(TrackAnalysis.audio_id).where(TrackAnalysis.library_id == library_id).distinct()
        )
    )
    state = dict(found.dials or {})
    now = {"words": mark, "tracks": len(ours)}
    before = state.get("instruments") or {}
    if {k: before.get(k) for k in now} == now:
        return None
    rows: list[tuple[str, int, float, float, str]] = []
    names: list[str] = []
    if mark is not None:
        try:
            names, rows = await asyncio.to_thread(_heard, sonic_db, ours)
        except sonic_file.Unreadable:
            return None
    await db.execute(delete(TrackInstrument).where(TrackInstrument.library_id == library_id))
    for start in range(0, len(rows), 5000):
        await db.execute(
            insert(TrackInstrument),
            [
                {
                    "library_id": library_id,
                    "audio_id": audio_id,
                    "name": names[which],
                    "share": share,
                    "peak": peak,
                    "along": along,
                }
                for audio_id, which, share, peak, along in rows[start : start + 5000]
            ],
        )
    found.dials = {**state, "instruments": {**now, "heard": len(rows), "names": names}}
    await db.commit()
    return len(rows)


async def instruments(db: AsyncSession, library_id: int) -> list[tuple[str, int]]:
    """Every instrument the analyser knows, with how many of the server's tracks have it."""
    found = await db.get(SonicImport, library_id)
    names = ((found.dials if found else None) or {}).get("instruments", {}).get("names") or []
    counts = dict(
        (
            await db.execute(
                select(TrackInstrument.name, func.count())
                .where(TrackInstrument.library_id == library_id, TrackInstrument.share >= HAS)
                .group_by(TrackInstrument.name)
            )
        ).all()
    )
    return [(name, int(counts.get(name, 0))) for name in names]


async def having(db: AsyncSession, library_id: int, name: str, much: int) -> dict[int, float]:
    """Every track the instrument is heard in at least that much (MUCH), each copy of it:
    {rating key: the share of the track it's heard in}."""
    rows = await db.execute(
        select(TrackAnalysis.rating_key, TrackInstrument.share)
        .join(
            TrackInstrument,
            (TrackAnalysis.library_id == TrackInstrument.library_id)
            & (TrackAnalysis.audio_id == TrackInstrument.audio_id),
        )
        .where(
            TrackInstrument.library_id == library_id,
            TrackInstrument.name == name,
            TrackInstrument.share >= MUCH[much],
        )
    )
    return {int(key): float(share) for key, share in rows}


async def in_track(
    db: AsyncSession, library_id: int, audio_id: str, count: int = 6
) -> list[tuple[str, float, str]]:
    """The instruments a track has (HAS or more of it): (name, share, along), the most first."""
    rows = await db.execute(
        select(TrackInstrument.name, TrackInstrument.share, TrackInstrument.along)
        .where(
            TrackInstrument.library_id == library_id,
            TrackInstrument.audio_id == audio_id,
            TrackInstrument.share >= HAS,
        )
        .order_by(TrackInstrument.share.desc(), TrackInstrument.peak.desc())
        .limit(count)
    )
    return [(name, float(share), along) for name, share, along in rows]


async def tracks(
    db: AsyncSession, library_id: int, name: str, count: int
) -> list[tuple[int, float, str]]:
    """The tracks with the most of an instrument: (rating key, share, along), the most
    first; one copy of each audio."""
    rows = await db.execute(
        select(func.min(TrackAnalysis.rating_key), TrackInstrument.share, TrackInstrument.along)
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == TrackInstrument.library_id)
            & (TrackAnalysis.audio_id == TrackInstrument.audio_id),
        )
        .where(
            TrackInstrument.library_id == library_id,
            TrackInstrument.name == name,
            TrackInstrument.share >= HAS,
        )
        .group_by(
            TrackInstrument.audio_id,
            TrackInstrument.share,
            TrackInstrument.peak,
            TrackInstrument.along,
        )
        .order_by(TrackInstrument.share.desc(), TrackInstrument.peak.desc())
        .limit(count)
    )
    return [(int(key), float(share), along) for key, share, along in rows]
