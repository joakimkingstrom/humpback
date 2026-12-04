"""Lyrics files (LRC, enhanced LRC, plain text) into lines and words."""

from __future__ import annotations

from plekstender.player.lyrics import parse


def test_synced_by_the_line() -> None:
    kind, lines = parse(
        "[ar: Radiohead]\n[ti: Airbag]\n"
        "[00:12.50]In the next world war\n[00:15.00]In a jackknifed juggernaut\n\n"
    )
    assert kind == "synced"
    assert [(line.time_ms, line.text) for line in lines] == [
        (12500, "In the next world war"),
        (15000, "In a jackknifed juggernaut"),
    ]


def test_synced_by_the_word() -> None:
    kind, lines = parse(
        "[00:01.00]<00:01.00>Hold <00:01.40>the <00:01.70>rope\n[00:03.00]Plain line"
    )
    assert kind == "word"
    assert lines[0].text == "Hold the rope"
    assert [(w.time_ms, w.text) for w in lines[0].words] == [
        (1000, "Hold"),
        (1400, "the"),
        (1700, "rope"),
    ]
    assert lines[1].words == []


def test_where_words_end() -> None:
    """A time with no word after it ends the word before: at a pause, and at the line's end."""
    _, lines = parse("[00:01.00]<00:01.00>Hold <00:01.40>on <00:01.90> <00:03.00>tight <00:03.60>")
    assert [(w.text, w.time_ms, w.end_ms) for w in lines[0].words] == [
        ("Hold", 1000, None),
        ("on", 1400, 1900),
        ("tight", 3000, 3600),
    ]
    assert lines[0].text == "Hold on tight"


def test_a_lyricsfiles_word_ends() -> None:
    from plekstender.player.lyrics import from_lyricsfile

    kind, lines = from_lyricsfile(
        "version: '1.0'\nlines:\n  - start_ms: 1000\n    text: Hold on\n    words:\n"
        "      - {start_ms: 1000, end_ms: 1300, text: Hold}\n"
        "      - {start_ms: 1400, text: 'on'}\n"
    )
    assert kind == "word"
    assert [(w.text, w.end_ms) for w in lines[0].words] == [("Hold", 1300), ("on", None)]


def test_a_line_sung_twice_and_an_offset() -> None:
    # The chorus at two times; an offset of +500 ms brings everything forward.
    kind, lines = parse("[offset:+500]\n[00:30.00][01:10.00]Chorus\n[00:20.00]Verse")
    assert kind == "synced"
    assert [(line.time_ms, line.text) for line in lines] == [
        (19500, "Verse"),
        (29500, "Chorus"),
        (69500, "Chorus"),
    ]


def test_plain_text_and_nothing() -> None:
    kind, lines = parse("\nFirst line\n\nSecond line\n")
    assert kind == "plain"
    assert [line.text for line in lines] == ["First line", "", "Second line"]
    assert all(line.time_ms is None for line in lines)
    assert parse("  \n ") == ("none", [])
