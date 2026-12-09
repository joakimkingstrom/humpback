"""Lyrics for the player, made into lines timed by the line or (enhanced LRC, a word-synced
Lyricsfile) by the word: from the song's own files when the music folder is mapped (a
Lyricsfile, an LRC or text file beside it, or its tags: Plex doesn't read Lyricsfiles, and
may not have the rest), else from Plex (a song's lyrics are a stream of its file)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from plekstender.tags import embedded_lyrics
from plekstender.tags.lyrics_kinds import LYRICSFILE, MAX_BYTES, parse_lyricsfile, sidecar_path

TIME = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
WORD = re.compile(r"<(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)>")
TAG = re.compile(r"^\[(ar|ti|al|au|by|re|ve|length|offset|#):?.*\]$", re.IGNORECASE)
OFFSET = re.compile(r"^\[offset:\s*([+-]?\d+)\]$", re.IGNORECASE)

Kind = Literal["word", "synced", "plain", "none"]


@dataclass
class Word:
    time_ms: int
    text: str
    # When it ends, when the file says (enhanced LRC: a time with no word after it, at the
    # line's end or before a pause; a Lyricsfile's `end_ms`).
    end_ms: int | None = None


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
                at = max(0, _ms(parts[i], parts[i + 1]) - offset)
                if word:
                    words.append(Word(at, word))
                elif words and words[-1].end_ms is None:
                    words[-1].end_ms = at  # (no word after it: where the one before ends)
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


# --- from the song's own files --------------------------------------------------------------------

RANK: tuple[Kind, ...] = ("word", "synced", "plain", "none")


def _ms_of(value: Any) -> int | None:
    return round(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def from_lyricsfile(text: str) -> tuple[Kind, list[Line]]:
    """A Lyricsfile (YAML: `lines`, each with `start_ms`, `text` and, word-synced, `words`
    with theirs; or `plain`) into lines."""
    doc = parse_lyricsfile(text)
    if doc is None:
        return "none", []
    lines: list[Line] = []
    for raw in doc.get("lines") or []:
        if not isinstance(raw, dict):
            continue
        start = _ms_of(raw.get("start_ms"))
        if start is None:
            continue
        words = [
            Word(t, str(w.get("text") or "").strip(), _ms_of(w.get("end_ms")))
            for w in raw.get("words") or []
            if isinstance(w, dict) and (t := _ms_of(w.get("start_ms"))) is not None
        ]
        words = [w for w in words if w.text]
        body = str(raw.get("text") or "").strip() or " ".join(w.text for w in words)
        lines.append(Line(max(0, start), body, words))
    if lines:
        lines.sort(key=lambda line: line.time_ms or 0)
        return ("word" if any(line.words for line in lines) else "synced"), lines
    plain = doc.get("plain")
    if isinstance(plain, str) and plain.strip():
        return parse(plain)
    return "none", []


def _read(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        return path.read_text("utf-8", errors="replace")
    except OSError:
        return None


def from_files(root: Path, media_path: str) -> tuple[Kind, list[Line]]:
    """The best lyrics a song has in its own files (blocking: reads the disk)."""
    found: list[tuple[Kind, list[Line]]] = []
    if text := _read(root / sidecar_path(media_path, LYRICSFILE)):
        found.append(from_lyricsfile(text))
    for suffix in (".lrc", ".txt"):
        if text := _read(root / sidecar_path(media_path, suffix)):
            found.append(parse(text))
    try:
        if text := embedded_lyrics.read(root / media_path):
            found.append(parse(text))
    except embedded_lyrics.LyricsError:
        pass
    found = [f for f in found if f[0] != "none"]
    return min(found, key=lambda f: RANK.index(f[0])) if found else ("none", [])
