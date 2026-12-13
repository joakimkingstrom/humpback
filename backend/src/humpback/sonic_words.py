"""A dial's first direction, from the words at its two ends: "soft" and "heavy", "calm" and
"energetic", or whatever the owner called the ends of a dial of their own.

CLAP puts words and sound in the same 512 numbers, so the difference between a few phrasings
of the two ends ("heavy music" less "soft music", ...) points along the dial. Tried on this
library on 9 December 2026: it agreed with 74% of the soft-to-heavy answers and 78% of the
calm-to-energetic ones, about what a hundred answers teach. So every dial has a first guess
before anyone has taught it (humpback.sonic_rounds), and the answers take over once they
do better.

The server can't run that model; the analyser can. The worker asks for the phrases in
`words.json` beside the analyser's results, reads the numbers back from its results file an
hour or so later, and keeps each dial's direction in DATA_DIR/sonic for the app to use."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_own
from humpback.db.models import SonicOwnDial

KIND = "dial"
ASKED_FILE = "words.json"
KEPT_FILE = "dial-words.json"
# The two dials everyone has: the words at their ends.
FIXED: dict[str, tuple[str, str]] = {"heavy": ("soft", "heavy"), "energy": ("calm", "energetic")}
# Each end is put a few ways (one phrasing alone is less steady: 60-79% by the words chosen,
# 72-78% with these together).
TEMPLATES = ("{}", "{} music", "a {} song", "music that sounds {}", "a {} track")


async def ends(db: AsyncSession) -> dict[str, tuple[str, str]]:
    """Every dial's two ends, in words: the ones everyone has (the two fixed and the
    ready-made), and each server's own (by slug)."""
    out = dict(FIXED)
    out |= {slug: (low.lower(), high.lower()) for slug, (low, high) in sonic_own.PRESETS.items()}
    for slug, low, high in await db.execute(
        select(SonicOwnDial.slug, SonicOwnDial.low, SonicOwnDial.high)
        .where(SonicOwnDial.slug.not_in(sonic_own.PRESETS))
        .order_by(SonicOwnDial.id)
    ):
        out[slug] = (low.strip().lower(), high.strip().lower())
    return out


def phrases(dials: dict[str, tuple[str, str]]) -> dict[str, str]:
    """What to ask the analyser for: name ("heavy|high|1") → phrase ("heavy music")."""
    return {
        f"{dial}|{end}|{i}": template.format(word)
        for dial, (low, high) in dials.items()
        for end, word in (("low", low), ("high", high))
        for i, template in enumerate(TEMPLATES)
    }


def directions(
    found: list[tuple[str, Any]], dials: dict[str, tuple[str, str]]
) -> dict[str, list[float]]:
    """Each dial's direction from the words' numbers (the analyser's, by name): its high
    end's phrasings less its low end's. Only dials with every phrase worked out."""
    have = dict(found)
    out: dict[str, list[float]] = {}
    for dial in dials:
        names = [(f"{dial}|low|{i}", f"{dial}|high|{i}") for i in range(len(TEMPLATES))]
        if all(low in have and high in have for low, high in names):
            apart = np.mean([have[high] - have[low] for low, high in names], axis=0)
            out[dial] = [round(float(x), 5) for x in apart]
    return out


def keep(data_dir: Path, found: dict[str, list[float]]) -> None:
    folder = data_dir / "sonic"
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (KEPT_FILE + ".partial")
    partial.write_text(json.dumps(found))
    os.replace(partial, folder / KEPT_FILE)


def start(data_dir: Path, dial: str) -> Any:
    """A dial's direction from its words (CLAP's numbers), or None when the analyser hasn't
    worked them out."""
    try:
        found = json.loads((data_dir / "sonic" / KEPT_FILE).read_text()).get(dial)
    except OSError, ValueError, AttributeError:
        return None
    return np.array(found, np.float64) if isinstance(found, list) and found else None
