"""The instruments a track's windows can be asked about, as words.

CLAP hears sound and reads words into the same 512 numbers, so "is this a Hammond organ?" can
be asked of every ten seconds of a track long after it was analysed: compare the window's
numbers with the phrase's. The phrases' numbers are worked out here, once (it needs CLAP's
text half, a 500 MB download the analysis itself doesn't), and kept in the results file's
`words` table for whatever reads it.

A phrase alone says little: compare a window with all of them, and each with how windows
usually score for it (some phrases score high on everything).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from humpback_sonic import models
from humpback_sonic.mel import Floats
from humpback_sonic.store import Store

KIND = "instrument"
# name → the phrase CLAP is asked. Names are what's shown; a changed phrase is worked out
# again, and a name taken off the list is taken out of the file.
INSTRUMENTS: dict[str, str] = {
    "Hammond organ": "a Hammond organ",
    "Church organ": "a church organ",
    "Piano": "a piano",
    "Electric piano": "an electric piano",
    "Synthesizer": "a synthesizer",
    "Mellotron": "a Mellotron",
    "Acoustic guitar": "an acoustic guitar",
    "Distorted guitar": "a distorted electric guitar",
    "Clean electric guitar": "a clean electric guitar",
    "Bass guitar": "a bass guitar",
    "Drums": "drums",
    "Saxophone": "a saxophone",
    "Trumpet": "a trumpet",
    "Violin": "a violin",
    "Strings": "a string orchestra",
    "Flute": "a flute",
    "Harmonica": "a harmonica",
    "Banjo": "a banjo",
    "Accordion": "an accordion",
    "Singing": "a person singing",
    "Choir": "a choir",
    # Not instruments, but heard the same way: for leaving skits, introductions and live
    # recordings out of a radio.
    "Talking": "a person talking",
    "Live audience": "a live concert recording with an audience cheering",
}


class Embeds(Protocol):
    def embed(self, phrases: list[str]) -> Floats: ...


def missing(store: Store) -> dict[str, str]:
    """The instruments whose phrase hasn't been worked out with the current model."""
    have = store.words(KIND)
    return {
        name: phrase
        for name, phrase in INSTRUMENTS.items()
        if name not in have or have[name][:2] != (phrase, models.CLAP)
    }


def learn(store: Store, words: Callable[[], Embeds]) -> int:
    """Work out the numbers for the instruments that lack them (`words` is only called, and
    its model only downloaded, when there are some), and take out the ones no longer listed.
    Returns how many were worked out."""
    for name in set(store.words(KIND)) - set(INSTRUMENTS):
        store.drop_word(name)
    todo = missing(store)
    if todo:
        numbers = words().embed(list(todo.values()))
        for (name, phrase), row in zip(todo.items(), numbers, strict=True):
            store.put_word(name, KIND, phrase, models.CLAP, row)
    store.db.commit()
    return len(todo)
