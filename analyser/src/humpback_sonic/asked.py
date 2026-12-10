"""Words someone else wants worked out: a `words.json` beside the results file lists phrases
by name (`{"dial": {"heavy|high|0": "heavy music", ...}}`: a kind, then name → phrase), and
their numbers (CLAP's, the same 512 as the sound's) are kept in the results file's `words`
table under that kind, for whoever asked to read. Humpback asks this way for the words at
the two ends of its dials, to give a dial a first direction before anyone has taught it.

Only the kinds here are taken (the instruments are the analyser's own, see
humpback_sonic.instruments), and only so many phrases: the file is somebody else's."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from humpback_sonic import models
from humpback_sonic.instruments import Embeds
from humpback_sonic.store import Store

ASKED_FILE = "words.json"
KINDS = ("dial",)
MOST = 400
LONGEST = 200


def wanted(path: Path) -> dict[str, dict[str, str]] | None:
    """What the file asks for, by kind. None when there's no file, or it can't be made sense
    of (what's already worked out is then left alone)."""
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict):
        return None
    out: dict[str, dict[str, str]] = {}
    for kind in KINDS:
        asked = found.get(kind)
        if not isinstance(asked, dict):
            asked = {}
        fair = {
            name: phrase.strip()
            for name, phrase in asked.items()
            if isinstance(name, str)
            and isinstance(phrase, str)
            and phrase.strip()
            and len(name) <= LONGEST
            and len(phrase) <= LONGEST
        }
        out[kind] = dict(list(fair.items())[:MOST])
    return out


def learn(store: Store, path: Path, words: Callable[[], Embeds]) -> int:
    """Work out the numbers for the phrases asked for that lack them (`words` is only called
    when there are some), and take out the ones no longer asked for. Returns how many were
    worked out."""
    asked = wanted(path)
    if asked is None:
        return 0
    done = 0
    for kind, phrases in asked.items():
        have = store.words(kind)
        for name in set(have) - set(phrases):
            store.drop_word(name)
        todo = {
            name: phrase
            for name, phrase in phrases.items()
            if name not in have or have[name][:2] != (phrase, models.CLAP)
        }
        if todo:
            numbers = words().embed(list(todo.values()))
            for (name, phrase), row in zip(todo.items(), numbers, strict=True):
                store.put_word(name, kind, phrase, models.CLAP, row)
            done += len(todo)
    store.db.commit()
    return done
