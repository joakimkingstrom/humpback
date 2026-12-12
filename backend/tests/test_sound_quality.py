"""Albums that don't sound as good as their format says (humpback.tags.sound_quality)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select, update

from humpback.db import get_sessionmaker
from humpback.db.models import Library, Track, TrackAnalysis
from tests.fakes import FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sync import run_queued_syncs

pytestmark = pytest.mark.db


async def _measured(tracks: dict[int, tuple[int, str, float, float]]) -> None:
    """Each track's album, format, and what was measured of it (reach, share clipped)."""
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        await db.execute(delete(TrackAnalysis))
        for key, (album, fmt, cutoff, clipped) in tracks.items():
            await db.execute(
                update(Track)
                .where(Track.rating_key == key)
                .values(album_rating_key=album, file_path=f"/m/{key}.{fmt}")
            )
            measures = {"cutoff_hz": cutoff, "crest_db": 12.0, "clipped_share": clipped}
            db.add(
                TrackAnalysis(
                    library_id=library_id, rating_key=key, audio_id=str(key), measures=measures
                )
            )
        await db.commit()


async def test_albums_by_their_sound(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/files/sound-quality"
    assert (await owner.get(url)).json() == {"tracks": 0, "lossy": [], "clipped": []}

    # OK Computer: three FLACs that all stop at 16 kHz (made from MP3s). OKNOTOK: MP3s, two
    # of the three clipped.
    await _measured(
        {
            300: (200, "flac", 16_010.0, 0.0),
            301: (200, "flac", 16_050.2, 0.0),
            302: (200, "flac", 16_120.0, 0.0001),
            303: (201, "mp3", 16_000.0, 0.01),
            304: (201, "mp3", 16_020.0, 0.004),
            305: (201, "mp3", 16_040.0, 0.0),
        }
    )
    got = (await owner.get(url)).json()
    assert got["tracks"] == 6
    assert [(a["rating_key"], a["tracks"], a["cutoff_hz"]) for a in got["lossy"]] == [
        (200, 3, 16_120)
    ]
    assert (got["lossy"][0]["title"], got["lossy"][0]["artist"]) == ("OK Computer", "Radiohead")
    assert [a["rating_key"] for a in got["clipped"]] == [201]
    assert got["clipped"][0]["clipped_share"] == pytest.approx(0.014 / 3)

    # A dark recording reaches low too, but each track differently; one that reaches all the
    # way up isn't from a lossy file; two tracks are too few to tell.
    for tracks in (
        {300: (200, "flac", 15_000.0, 0.0), 301: (200, "flac", 16_500.0, 0.0)},
        {300: (200, "flac", 16_000.0, 0.0), 301: (200, "flac", 22_000.0, 0.0)},
        {302: (201, "flac", 16_000.0, 0.0)},
    ):
        await _measured(
            {
                300: (200, "flac", 16_010.0, 0.0),
                301: (200, "flac", 16_050.0, 0.0),
                302: (200, "flac", 16_120.0, 0.0),
            }
            | tracks
        )
        assert (await owner.get(url)).json()["lossy"] == []

    # Only for the server's owner.
    friend = await signed_in(app, "friend", admin=owner)
    friend_sid = await connection(friend)
    await run_queued_syncs()
    got = await friend.get(f"/api/libraries/{friend_sid}/files/sound-quality")
    assert got.status_code == 403
