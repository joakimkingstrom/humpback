"""Is it there? Rounds that check what the analysis hears (humpback.sonic_instruments).

A round is ten seconds of a track and an instrument; the listener says whether they hear it
there. The stretches are picked as contrasts, so the answers say where the analysis is right
and where it isn't: stretches it's sure of, stretches at the edge of what it counts, the
clearest stretches of the *other* instruments (where a church organ might pass for a
Hammond), and stretches from anywhere. One stretch of a track at most, so it's the sound
that's judged and not the record.

The answers are a yardstick: of the stretches the analysis said yes to, how many the
listener heard it in, and how many it missed. And they teach it: kept by the audio and the
stretch, with what the analysis said there, they move each instrument's line to where it
best agrees with them (sonic_instruments.learn). The stretches drawn follow the line.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from sqlalchemy import and_, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_instruments
from humpback.db.models import SonicHearRound, Track, TrackAnalysis, TrackInstrument

# A stretch is ten seconds, as the analyser cuts them.
STRETCH_S = 10
# The digit (0-9, along a track) from which the analysis says the instrument plays there, as
# it starts (each instrument's is taught by the answers: sonic_instruments.line)...
SAYS_YES = sonic_instruments.SAYS_YES
# ...and how far above that it's sure.
SURE_BY = 2
SURE = SAYS_YES + SURE_BY
# How often each kind of stretch is drawn: sure of, at the edge, another instrument's, any.
SHARES = (("sure", 0.4), ("edge", 0.3), ("other", 0.15), ("any", 0.15))
# Tracks looked through for a stretch of the kind wanted.
TRIED = 40


def _spots(along: str, low: int, high: int) -> list[int]:
    """The stretches with a digit from low to high; not the first or the last of a track
    when there are others (fades, silence, half a stretch)."""
    found = [i for i, digit in enumerate(along) if low <= int(digit) <= high]
    inner = [i for i in found if 0 < i < len(along) - 1]
    return inner or found


async def _draw(
    db: AsyncSession,
    library_id: int,
    name: str,
    kind: str,
    had: set[str],
    rng: random.Random,
    says_yes: int = SAYS_YES,
) -> tuple[str, int, int] | None:
    """A stretch of the kind wanted, from a track this listener hasn't had for the
    instrument: (audio, which stretch, the analysis's digit there). says_yes: the
    instrument's line."""
    sure = min(says_yes + SURE_BY, 9)
    if kind in ("sure", "edge"):
        low, high = (sure, 9) if kind == "sure" else (says_yes - 1, sure - 1)
        rows = await db.execute(
            select(TrackInstrument.audio_id, TrackInstrument.along)
            .where(TrackInstrument.library_id == library_id, TrackInstrument.name == name)
            .order_by(func.random())
            .limit(TRIED)
        )
        for audio, along in rows:
            spots = _spots(along, low, high)
            if audio not in had and spots:
                at = rng.choice(spots)
                return audio, at, int(along[at])
        return None
    if kind == "other":
        # Where another instrument is at its clearest: the likeliest to be mistaken for it.
        rows = await db.execute(
            select(TrackInstrument.audio_id, TrackInstrument.along)
            .where(TrackInstrument.library_id == library_id, TrackInstrument.name != name)
            .order_by(func.random())
            .limit(TRIED)
        )
        for audio, along in rows:
            spots = _spots(along, SURE, 9)  # (the clearest, whatever that one's own line)
            if audio not in had and spots:
                at = rng.choice(spots)
                return audio, at, await _guess(db, library_id, name, audio, at)
        return None
    tracks = (
        select(TrackAnalysis.audio_id, func.max(Track.duration_ms))
        .join(
            Track,
            and_(
                Track.library_id == TrackAnalysis.library_id,
                Track.item_key == TrackAnalysis.item_key,
            ),
        )
        .where(TrackAnalysis.library_id == library_id)
        .group_by(TrackAnalysis.audio_id)
        .order_by(func.random())
        .limit(TRIED)
    )
    for any_audio, duration_ms in await db.execute(tracks):
        stretches = (duration_ms or 0) // (STRETCH_S * 1000)
        if any_audio in had or stretches < 1:
            continue
        at = rng.randrange(1, stretches - 1) if stretches > 2 else 0
        return any_audio, at, await _guess(db, library_id, name, any_audio, at)
    return None


async def _guess(db: AsyncSession, library_id: int, name: str, audio: str, at: int) -> int:
    """What the analysis says of the instrument in a stretch: its digit there, 0 for a
    track it doesn't hear it in at all."""
    along = await db.scalar(
        select(TrackInstrument.along).where(
            TrackInstrument.library_id == library_id,
            TrackInstrument.audio_id == audio,
            TrackInstrument.name == name,
        )
    )
    return int(along[at]) if along and at < len(along) else 0


async def next_round(
    db: AsyncSession,
    user_id: int,
    library_id: int,
    name: str,
    rng: random.Random | None = None,
) -> SonicHearRound | None:
    """A new stretch for this listener and instrument (one left unanswered is dropped);
    None when there's nothing left to ask about."""
    rng = rng or random.Random()  # noqa: S311 (a game's draw)
    mine = (
        SonicHearRound.user_id == user_id,
        SonicHearRound.library_id == library_id,
        SonicHearRound.name == name,
    )
    await db.execute(delete(SonicHearRound).where(*mine, SonicHearRound.heard.is_(None)))
    had = set(await db.scalars(select(SonicHearRound.audio_id).where(*mine)))
    # The kind drawn, then the others in turn (a library may have none of a kind).
    kinds = [kind for kind, _ in SHARES]
    first = rng.choices(kinds, weights=[share for _, share in SHARES], k=1)[0]
    says_yes = await sonic_instruments.line(db, library_id, name)
    drawn = None
    for kind in [first, *(k for k in kinds if k != first)]:
        drawn = await _draw(db, library_id, name, kind, had, rng, says_yes)
        if drawn is not None:
            break
    if drawn is None:
        await db.commit()
        return None
    audio, at, guess = drawn
    key = await db.scalar(
        select(func.min(TrackAnalysis.item_key)).where(
            TrackAnalysis.library_id == library_id, TrackAnalysis.audio_id == audio
        )
    )
    if key is None:
        await db.commit()
        return None
    found = SonicHearRound(
        user_id=user_id,
        library_id=library_id,
        name=name,
        item_key=key,
        audio_id=audio,
        at=at,
        guess=guess,
    )
    db.add(found)
    await db.commit()
    return found


@dataclass(frozen=True)
class Tally:
    """A listener's answers for an instrument, against what the analysis said."""

    said_yes: int = 0  # stretches the analysis said the instrument plays in
    right_yes: int = 0  # ...where the listener heard it too
    said_no: int = 0  # stretches it said it doesn't
    missed: int = 0  # ...where the listener heard it


async def results(db: AsyncSession, user_id: int, library_id: int, name: str) -> Tally:
    """By the instrument's line now, whatever it was when the listener answered."""
    says_yes = await sonic_instruments.line(db, library_id, name)
    rows = await db.execute(
        select(SonicHearRound.guess, SonicHearRound.heard, func.count())
        .where(
            SonicHearRound.user_id == user_id,
            SonicHearRound.library_id == library_id,
            SonicHearRound.name == name,
            SonicHearRound.heard.is_not(None),
        )
        .group_by(SonicHearRound.guess, SonicHearRound.heard)
    )
    counts: dict[tuple[bool, bool], int] = {}
    for guess, heard, count in rows:
        said = (guess >= says_yes, bool(heard))
        counts[said] = counts.get(said, 0) + int(count)
    return Tally(
        said_yes=counts.get((True, True), 0) + counts.get((True, False), 0),
        right_yes=counts.get((True, True), 0),
        said_no=counts.get((False, True), 0) + counts.get((False, False), 0),
        missed=counts.get((False, True), 0),
    )
