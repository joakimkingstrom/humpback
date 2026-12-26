"""Talk at a track's edges, as the player is given it to skip."""

from __future__ import annotations

from humpback.player.talk_edges import music_between


def test_only_talk_long_enough_and_never_a_skit_is_skipped() -> None:
    talk = {"talk_start_s": 12.0, "talk_end_s": 20.0, "talk_share": 0.15}
    assert music_between(talk, 200.0) == (12.0, 180.0)
    assert music_between({**talk, "talk_end_s": 2.9}, 200.0) == (12.0, None)  # (a hook)
    assert music_between({**talk, "talk_start_s": 0.0}, 200.0) == (None, 180.0)
    assert music_between({**talk, "talk_share": 0.85}, 200.0) == (None, None)  # a skit
    # Never so much that under 30 seconds of music is left.
    assert music_between({**talk, "talk_start_s": 50.0, "talk_end_s": 40.0}, 110.0) == (
        None,
        None,
    )
    assert music_between({}, 200.0) == (None, None)  # (not heard for talk)
