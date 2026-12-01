"""Lyrics for the player: read from Plex (a song's lyrics are a stream of its file, an LRC or a
text file) and made into lines, timed by the line or (enhanced LRC) by the word."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

TIME = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
WORD = re.compile(r"<(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)>")
TAG = re.compile(r"^\[(ar|ti|al|au|by|re|ve|length|offset|#):?.*\]$", re.IGNORECASE)
OFFSET = re.compile(r"^\[offset:\s*([+-]?\d+)\]$", re.IGNORECASE)

Kind = Literal["word", "synced", "plain", "none"]


@dataclass
class Word:
    time_ms: int
    text: str


@dataclass
class Line:
    time_ms: int | None
    text: str
    words: list[Word] = field(default_factory=list)


def _ms(minutes: str, seconds: str) -> int:
    sec = seconds.replace(":", ".")
    return round((int(minutes) * 60 + float(sec)) * 1000)


def parse(text: str) -> tuple[Kind, list[Line]]:
    """LRC (or plain text) into lines: each with its time, and its words' times when the file
    has them (enhanced LRC). Lines with several times are repeated at each; in time order."""
    offset = 0
    lines: list[Line] = []
    plain: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        row = raw.strip()
        if m := OFFSET.match(row):
            offset = int(m[1])  # (ms: positive makes the lyrics come sooner)
            continue
        if TAG.match(row):
            continue
        times = [_ms(m[1], m[2]) for m in TIME.finditer(row)]
        body = TIME.sub("", row).strip()
        if not times:
            plain.append(row)
            continue
        words = []
        if WORD.search(body):
            parts = WORD.split(body)  # text, m, s, text, m, s, text…
            lead = parts[0].strip()
            for i in range(1, len(parts) - 2, 3):
                word = parts[i + 2].strip()
                if word:
                    words.append(Word(max(0, _ms(parts[i], parts[i + 1]) - offset), word))
            if lead and words:
                words.insert(0, Word(max(0, times[0] - offset), lead))
            body = " ".join(w.text for w in words) if words else WORD.sub("", body).strip()
        for t in times:
            lines.append(Line(max(0, t - offset), body, list(words)))
    if lines:
        lines.sort(key=lambda line: line.time_ms or 0)
        return ("word" if any(line.words for line in lines) else "synced"), lines
    text_lines = [Line(None, row) for row in plain]
    while text_lines and not text_lines[0].text:
        text_lines.pop(0)
    while text_lines and not text_lines[-1].text:
        text_lines.pop()
    return ("plain" if text_lines else "none"), text_lines
