"""Talk at a track's edges: a spoken introduction before the music, a word to the crowd after
it, a skit at the end. A player can then start once the talk is over and end before it begins.

YAMNet hears each half second of the first and last minute (`EDGE_S`) as the likeliest of
talk, singing or rapping, a crowd, music without a voice, or quiet. Read from the edge in, a
run of talk lasts until there's music or singing for two seconds; quiet and a crowd don't end
it. Talk that only starts more than two seconds in isn't the edge's, and it takes at least
three half seconds of talk to count. (Tried on 150 tracks: no cut removed a sung line.)

The measures, in seconds: `talk_start_s` where the music starts after talk at the start,
`talk_end_s` how long before the end talk begins (both 0 when there's none), and
`talk_share` how much of what was heard (the edges, or all of a track two minutes long or
less) is talk: near 1 for a skit.
"""

from __future__ import annotations

from typing import Protocol

from humpback_sonic.mel import YAMNET_PATCH_S, YAMNET_RATE, Floats

EDGE_S = 60.0
TALK = ("Speech", "Conversation", "Narration, monologue")
SINGING = ("Singing", "Rapping", "Choir")
CROWD = ("Cheering", "Applause", "Crowd")
MUSIC = "Music"
SURE = 0.2  # the likeliest under this, and not music: quiet
MUSIC_SURE = 0.3
MUSIC_RUN = 4  # half seconds of music or singing that end a run of talk
LEAST = 3  # half seconds of talk it takes
NEAR_EDGE = 5  # talk must start within this many half seconds of the edge


class Hears(Protocol):
    event_index: dict[str, int]

    def events(self, mono16: Floats) -> Floats: ...


def letters(events: Floats, index: dict[str, int]) -> str:
    """Each half second as a letter: talk (T), singing or rapping (S), a crowd (C), music
    without a voice (m), or quiet (.)."""
    if not len(events):
        return ""
    talk = events[:, [index[n] for n in TALK]].max(axis=1)
    sing = events[:, [index[n] for n in SINGING]].max(axis=1)
    crowd = events[:, [index[n] for n in CROWD]].max(axis=1)
    music = events[:, index[MUSIC]]
    out = []
    for t, s, c, m in zip(talk, sing, crowd, music, strict=True):
        best = max(t, s, c, SURE)
        if best == t:
            out.append("T")
        elif best == s:
            out.append("S")
        elif best == c:
            out.append("C")
        else:
            out.append("m" if m > MUSIC_SURE else ".")
    return "".join(out)


def edge_talk(line: str) -> int:
    """How many half seconds from the edge (the line's start) the talk there lasts: 0 for
    none."""
    talk = run = last = 0
    for k, letter in enumerate(line):
        if letter == "T":
            talk += 1
            run = 0
            last = k + 1
        elif letter in "mS":
            run += 1
            if run >= MUSIC_RUN:
                break
        if k >= NEAR_EDGE and talk == 0:
            return 0
    return last if talk >= LEAST else 0


def measures(hears: Hears, start: Floats, end: Floats | None) -> dict[str, float]:
    """The talk measures, from the first and last `EDGE_S` of 16 kHz sound; `end` None when
    `start` is all of a short track."""
    first = letters(hears.events(start), hears.event_index)
    last = first if end is None else letters(hears.events(end), hears.event_index)
    heard = first if end is None else first + last
    if not heard:
        return {}
    return {
        "talk_start_s": round(edge_talk(first) * YAMNET_PATCH_S, 2),
        "talk_end_s": round(edge_talk(last[::-1]) * YAMNET_PATCH_S, 2),
        "talk_share": round(heard.count("T") / len(heard), 3),
    }


def edges(mono16: Floats) -> tuple[Floats, Floats | None]:
    """A whole track's first and last `EDGE_S` (16 kHz), or all of it when it's no longer than
    the two."""
    size = int(EDGE_S * YAMNET_RATE)
    if len(mono16) <= 2 * size:
        return mono16, None
    return mono16[:size], mono16[-size:]
