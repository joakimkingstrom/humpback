"""Every analysed track's place on the dials, soft to heavy and calm to energetic, for the
playlist builder, the stations and the clients to pick by.

The dials are taught by the listening rounds (plekstender.sonic_rounds), from everyone's
answers on the server. Once a dial agrees well enough with answers it wasn't taught with, each
of the server's analysed tracks gets a place on it: -1 for the softest (or calmest) of them, 1
for the heaviest (or most energetic), by its rank, so the dial is spread evenly over the
library whatever the dial's own numbers bunch like. Until then the tracks have no place, and
what leans on the dial falls back on what it had before.

The places are worked out again when there are new answers or newly analysed tracks: by the
worker, after its hourly look at the analyser's results file."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import sonic_rounds
from plekstender.db.models import SonicHeavierRound, SonicImport, TrackAnalysis

# A dial is used once it agrees with this share of the answers it wasn't taught with. (The
# gate asks 0.8 of the soft-to-heavy dial; a little under that still beats the tags.)
GOOD_ENOUGH = 0.75
CHUNK = 5000


async def _answers(db: AsyncSession, server_id: int, dial: str) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(SonicHeavierRound)
            .where(
                SonicHeavierRound.server_id == server_id,
                SonicHeavierRound.dial == dial,
                SonicHeavierRound.choice.is_not(None),
            )
        )
        or 0
    )


def _places(scores: Any) -> Any:
    """Each score's place by rank, from -1 (the lowest) to 1 (the highest); equal scores
    share a place."""
    if len(scores) < 2:
        return np.zeros(len(scores))
    order = np.sort(scores)
    low = np.searchsorted(order, scores, side="left")
    high = np.searchsorted(order, scores, side="right") - 1
    return (low + high) / (len(scores) - 1) - 1


async def place(db: AsyncSession, data_dir: Path, server_id: int) -> dict[str, int]:
    """Work out the server's tracks' places on each dial that has new answers or newly
    analysed tracks. Returns the tracks placed, by dial (0: the dial isn't good enough yet,
    and its places were taken away)."""
    found = await db.get(SonicImport, server_id)
    if found is None:
        return {}
    audio_ids = list(
        await db.scalars(
            select(TrackAnalysis.audio_id)
            .where(TrackAnalysis.server_id == server_id)
            .distinct()
            .order_by(TrackAnalysis.audio_id)
        )
    )
    done: dict[str, int] = {}
    state = dict(found.dials or {})
    for dial in sonic_rounds.DIALS:
        answers = await _answers(db, server_id, dial)
        before = state.get(dial) or {}
        if (before.get("answers"), before.get("tracks")) == (answers, len(audio_ids)):
            continue
        known = await sonic_rounds.taught(db, data_dir, None, server_id, dial)
        agreement = dict(known.sets).get(known.best or "", 0.0)
        column = getattr(TrackAnalysis, dial)
        if not known.taught or agreement < GOOD_ENOUGH or len(audio_ids) < 2:
            await db.execute(
                update(TrackAnalysis)
                .where(TrackAnalysis.server_id == server_id, column.is_not(None))
                .values({dial: None})
            )
            placed = 0
        else:
            scores = []
            for start in range(0, len(audio_ids), CHUNK):
                ids = audio_ids[start : start + CHUNK]
                measures, vectors = await sonic_rounds.numbers(db, data_dir, server_id, ids)
                scores.append(await asyncio.to_thread(known.scores, measures, vectors, ids))
            places = _places(np.concatenate(scores))
            for start in range(0, len(audio_ids), CHUNK):
                await db.execute(
                    text(
                        f"UPDATE track_analyses t SET {dial} = v.place"  # noqa: S608 (a dial's name)
                        " FROM unnest(CAST(:ids AS text[]), CAST(:places AS float8[]))"
                        " AS v(audio_id, place)"
                        " WHERE t.server_id = :server_id AND t.audio_id = v.audio_id"
                    ),
                    {
                        "server_id": server_id,
                        "ids": audio_ids[start : start + CHUNK],
                        "places": [round(float(p), 4) for p in places[start : start + CHUNK]],
                    },
                )
            placed = len(audio_ids)
        state[dial] = {
            "answers": answers,
            "tracks": len(audio_ids),
            "placed": placed,
            "agreement": agreement,
            "set": known.best,
        }
        done[dial] = placed
    if done:
        found.dials = state
        await db.commit()
    return done
