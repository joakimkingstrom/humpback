"""Using the results: tracks that sound alike, and tracks found by a description.

Both go through every track's stored numbers, which for a library of 100,000 tracks takes a
second or so. Nothing here needs the audio or the sound models.
"""

from __future__ import annotations

import numpy as np

from humpback_sonic.mel import Floats
from humpback_sonic.models import Words
from humpback_sonic.store import Store

# How sharply CLAP was trained to tell a match from a miss (its "logit scale").
CLAP_SCALE = 18.66
# What a phrase is weighed against when nothing else is given: with only one phrase, every
# window "matches". These are deliberately plain.
DEFAULT_AGAINST = ("music", "a song", "sound")


def _unit(rows: Floats) -> Floats:
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.maximum(norms, 1e-9)


def similar(
    store: Store, audio_id: str, *, kind: str = "effnet_track", count: int = 10
) -> list[tuple[str, float]]:
    """The tracks nearest to one (cosine similarity, 1 = the same)."""
    ids, arrays = store.vectors(kind)
    if audio_id not in ids:
        return []
    matrix = _unit(np.stack([a[0] for a in arrays]))
    scores = matrix @ matrix[ids.index(audio_id)]
    order = np.argsort(scores)[::-1]
    return [(ids[i], float(scores[i])) for i in order if ids[i] != audio_id][:count]


def ask(
    store: Store,
    words: Words,
    phrase: str,
    *,
    against: list[str] | None = None,
    count: int = 20,
) -> list[tuple[str, float, float]]:
    """Tracks that fit a description, best first: (audio id, score, share of the track).

    Every ten-second window is asked how likely the phrase is, weighed against the others. The
    score is the average over the track; the share is how much of the track is more likely
    the phrase than not.
    """
    text = words.embed([phrase, *(against or DEFAULT_AGAINST)])
    ids, arrays = store.vectors("clap_windows")
    out = []
    for audio_id, windows in zip(ids, arrays, strict=True):
        logits = CLAP_SCALE * (_unit(windows) @ text.T)
        logits -= logits.max(axis=1, keepdims=True)
        likely = np.exp(logits[:, 0]) / np.exp(logits).sum(axis=1)
        out.append((audio_id, float(likely.mean()), float((likely > 0.5).mean())))
    out.sort(key=lambda row: -row[1])
    return out[:count]
