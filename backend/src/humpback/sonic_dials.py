"""Every analysed track's place on the dials, soft to heavy and calm to energetic, for the
playlist builder, the stations and the clients to pick by.

The dials are taught by the listening rounds (humpback.sonic_rounds), from everyone's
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

from humpback import sonic_file, sonic_own, sonic_rounds, sonic_words, work_pool
from humpback.db.models import SonicHeavierRound, SonicImport, TrackAnalysis

# A dial is used once it agrees with this share of the answers it wasn't taught with. (The
# gate asks 0.8 of the soft-to-heavy dial; a little under that still beats the tags.)
GOOD_ENOUGH = 0.75
CHUNK = 5000


async def _answers(db: AsyncSession, library_id: int, dial: str) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(SonicHeavierRound)
            .where(
                SonicHeavierRound.library_id == library_id,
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


async def place(db: AsyncSession, data_dir: Path, library_id: int) -> dict[str, int]:
    """Work out the server's tracks' places on each dial that has new answers or newly
    analysed tracks. Returns the tracks placed, by dial (0: the dial isn't good enough yet,
    and its places were taken away)."""
    found = await db.get(SonicImport, library_id)
    if found is None:
        return {}
    audio_ids = list(
        await db.scalars(
            select(TrackAnalysis.audio_id)
            .where(TrackAnalysis.library_id == library_id)
            .distinct()
            .order_by(TrackAnalysis.audio_id)
        )
    )
    from humpback.federation import open_dials  # (built on this)

    done: dict[str, int] = {}
    state = dict(found.dials or {})
    model = open_dials.model(data_dir)
    for dial in sonic_rounds.DIALS:
        answers = await _answers(db, library_id, dial)
        before = state.get(dial) or {}
        # (The words at its ends, once the analyser has worked them out: a first guess.)
        words = sonic_words.start(data_dir, dial) is not None
        # (...and the direction humpback.network agrees on, when it changes.)
        network = open_dials.digest(await open_dials.direction(db, data_dir, dial))
        if (
            before.get("answers"),
            before.get("tracks"),
            bool(before.get("words")),
            before.get("network", "?"),
        ) == (answers, len(audio_ids), words, network):
            continue
        known = await sonic_rounds.taught(db, data_dir, None, library_id, dial)
        agreement = dict(known.sets).get(known.best or "", 0.0)
        column = getattr(TrackAnalysis, dial)
        good = known.guess or agreement >= GOOD_ENOUGH
        if not known.taught or not good or len(audio_ids) < 2:
            await db.execute(
                update(TrackAnalysis)
                .where(TrackAnalysis.library_id == library_id, column.is_not(None))
                .values({dial: None})
            )
            placed = 0
        else:
            places = await _all(db, data_dir, library_id, audio_ids, known)
            for start in range(0, len(audio_ids), CHUNK):
                await db.execute(
                    text(
                        f"UPDATE track_analyses t SET {dial} = v.place"  # noqa: S608 (a dial's name)
                        " FROM unnest(CAST(:ids AS text[]), CAST(:places AS float8[]))"
                        " AS v(audio_id, place)"
                        " WHERE t.library_id = :library_id AND t.audio_id = v.audio_id"
                    ),
                    {
                        "library_id": library_id,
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
            "guess": known.guess,
            "words": words,
            "network": network,
            # What this server's own listeners taught it, as it's given to the network.
            "given": open_dials.own_word(known, model),
        }
        done[dial] = placed
    if done:
        found.dials = state
    done |= await _place_own(db, data_dir, library_id, audio_ids)
    if done:
        await db.commit()
    return done


async def _all(
    db: AsyncSession, data_dir: Path, library_id: int, audio_ids: list[str], known: Any
) -> Any:
    """Every one of these tracks' place on a taught dial."""
    scores = []
    for start in range(0, len(audio_ids), CHUNK):
        ids = audio_ids[start : start + CHUNK]
        measures = await sonic_rounds.measures_of(db, library_id, ids)
        scores.append(await work_pool.slow(sonic_rounds.scored, known, measures, data_dir, ids))
    return _places(np.concatenate(scores))


async def _place_own(
    db: AsyncSession, data_dir: Path, library_id: int, audio_ids: list[str]
) -> dict[str, int]:
    """The same for the server's own dials (humpback.sonic_own), into
    `track_analyses.own`. One made from examples is used as a first guess until it has
    answers enough to be scored; from then on it has to be good enough, as the others."""
    done: dict[str, int] = {}
    for own in await sonic_own.dials(db, library_id):
        answers = await _answers(db, library_id, own.slug)
        before = own.state or {}
        words = sonic_words.start(data_dir, own.slug) is not None
        if (before.get("answers"), before.get("tracks"), bool(before.get("words"))) == (
            answers,
            len(audio_ids),
            words,
        ):
            continue
        known = await sonic_rounds.taught(db, data_dir, None, library_id, own.slug)
        agreement = dict(known.sets).get(known.best or "", 0.0)
        use = known.taught and len(audio_ids) >= 2 and (known.guess or agreement >= GOOD_ENOUGH)
        if not use:
            await db.execute(
                text(
                    "UPDATE track_analyses SET own = own - CAST(:slug AS text)"
                    " WHERE library_id = :library_id AND own ? CAST(:slug AS text)"
                ),
                {"library_id": library_id, "slug": own.slug},
            )
        else:
            places = await _all(db, data_dir, library_id, audio_ids, known)
            for start in range(0, len(audio_ids), CHUNK):
                await db.execute(
                    text(
                        "UPDATE track_analyses t SET own = coalesce(t.own, '{}'::jsonb)"
                        " || jsonb_build_object(CAST(:slug AS text), v.place)"
                        " FROM unnest(CAST(:ids AS text[]), CAST(:places AS float8[]))"
                        " AS v(audio_id, place)"
                        " WHERE t.library_id = :library_id AND t.audio_id = v.audio_id"
                    ),
                    {
                        "library_id": library_id,
                        "slug": own.slug,
                        "ids": audio_ids[start : start + CHUNK],
                        "places": [round(float(p), 4) for p in places[start : start + CHUNK]],
                    },
                )
        own.state = {
            "answers": answers,
            "tracks": len(audio_ids),
            "placed": len(audio_ids) if use else 0,
            "agreement": agreement,
            "set": known.best,
            "guess": known.guess,
            "words": words,
        }
        done[own.slug] = len(audio_ids) if use else 0
    return done


# --- the dials along a track -------------------------------------------------------------

# A stretch's place on a dial is written as one digit, 0 (the softest, the calmest) to 9.
STEPS = 10
# What counts as 0 and as 9: these shares of all the library's stretches lie beyond them.
ENDS = (5, 95)


def _digits(scores: Any, low: float, high: float) -> str:
    places = (scores - low) / max(high - low, 1e-9) * STEPS
    return "".join(str(int(p)) for p in np.clip(places, 0, STEPS - 1))


async def draw(db: AsyncSession, data_dir: Path, sonic_db: Path, library_id: int) -> dict[str, int]:
    """Work out each dial along every analysed track, a digit for every ten seconds of it
    (`track_analyses.curves`: {"heavy": "0013468…", "energy": …}), for the player's progress
    bar. Only CLAP's numbers are kept for every ten seconds, so a dial is drawn only when
    CLAP's numbers alone agree well enough with the answers, or while the dial goes by the
    network's direction or the words at its ends (CLAP's numbers too: see `_along`);
    otherwise its curves are taken away. Done again when there are new answers, newly
    analysed tracks, or the dial goes by something else (`place`, just before, says what).
    Returns the tracks drawn, by dial."""
    found = await db.get(SonicImport, library_id)
    if found is None:
        return {}
    tracks = (
        await db.scalar(
            select(func.count(TrackAnalysis.audio_id.distinct())).where(
                TrackAnalysis.library_id == library_id
            )
        )
        or 0
    )
    done: dict[str, int] = {}
    state = dict(found.dials or {})
    for dial in sonic_rounds.DIALS:
        answers = await _answers(db, library_id, dial)
        placing = state.get(dial) or {}
        went_by = f"{placing.get('set')}:{placing.get('network')}:{bool(placing.get('words'))}"
        before = placing.get("curve") or {}
        if (before.get("answers"), before.get("tracks"), before.get("by")) == (
            answers,
            tracks,
            went_by,
        ):
            continue
        known = await sonic_rounds.taught(db, data_dir, None, library_id, dial)
        drawn = 0
        weights = _along(known)
        if weights is not None:
            drawn = await _draw(db, sonic_db, library_id, dial, weights)
        else:
            await db.execute(
                text(
                    "UPDATE track_analyses SET curves = curves - :dial"
                    " WHERE library_id = :library_id AND curves ? :dial"
                ),
                {"library_id": library_id, "dial": dial},
            )
        state[dial] = {
            **(state.get(dial) or {}),
            "curve": {"answers": answers, "tracks": tracks, "by": went_by, "drawn": drawn},
        }
        done[dial] = drawn
    if done:
        found.dials = state
        await db.commit()
    return done


def _along(known: sonic_rounds.Dial) -> Any:
    """The weights for a dial along a track (one for each of CLAP's numbers), or None: the
    dial as taught here, when CLAP's numbers alone are good enough; else, while the dial goes
    by the network's direction or the words at its ends (with too few answers to teach it,
    or when they do better than anything taught), that direction, so the curve follows the
    places the tracks have on the dial."""
    if known.clap is not None and known.clap[0] >= GOOD_ENOUGH:
        return known.clap[1]
    agreement = dict(known.sets).get(known.best or "", 0.0)
    if known.best in (sonic_rounds.NETWORK, sonic_rounds.WORDS) and known.weights is not None:
        return known.weights if known.guess or agreement >= GOOD_ENOUGH else None
    return None


async def _draw(db: AsyncSession, sonic_db: Path, library_id: int, dial: str, weights: Any) -> int:
    ours = set(
        await db.scalars(
            select(TrackAnalysis.audio_id).where(TrackAnalysis.library_id == library_id).distinct()
        )
    )
    weights = np.asarray(weights, dtype=np.float32)
    scores: dict[str, Any] = {}
    after = ""
    while True:
        try:
            batch = await asyncio.to_thread(sonic_file.windows, sonic_db, after, 500)
        except sonic_file.Unreadable:
            return 0
        if not batch:
            break
        after = batch[-1][0]
        for audio_id, stretches in batch:
            if audio_id in ours and stretches.shape[1] == len(weights):
                scores[audio_id] = stretches @ weights
    if not scores:
        return 0
    low, high = np.percentile(np.concatenate(list(scores.values())), ENDS)
    ids = sorted(scores)
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start : start + CHUNK]
        await db.execute(
            text(
                "UPDATE track_analyses t SET curves ="
                " coalesce(t.curves, '{}'::jsonb)"
                " || jsonb_build_object(CAST(:dial AS text), v.curve)"
                " FROM unnest(CAST(:ids AS text[]), CAST(:curves AS text[])) AS v(audio_id, curve)"
                " WHERE t.library_id = :library_id AND t.audio_id = v.audio_id"
            ),
            {
                "library_id": library_id,
                "dial": dial,
                "ids": chunk,
                "curves": [_digits(scores[a], float(low), float(high)) for a in chunk],
            },
        )
    return len(ids)
