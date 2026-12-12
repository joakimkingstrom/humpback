"""The DJs going by our own analysis of the sound, in place of Plex's (a beta setting).

Plex answers two things for the DJs: which tracks sound most like one, and which lie on the
way from one track to another (its sonic path). Our own analysis can answer both from the
numbers it keeps for every track (humpback.sonic_file). Where a track hasn't been
analysed yet, there's nothing to go by, and the DJ asks Plex as before.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file
from humpback.db.models import Track, TrackAnalysis, UserItemState

# The numbers made for "sounds alike" (the ones the likeness rounds judge by default).
KIND = "effnet_track"
NEAREST = 40
# How alike two must be to count as sounding alike at all (1 the same, about 0 for two taken
# at random): the nearest of a small library, or of an odd track, aren't near just for being
# the nearest. (On a real library the 40th nearest is about 0.6, and 19 in 20 random pairs
# are under 0.4.)
ALIKE = 0.4


@dataclass(frozen=True)
class OwnEars:
    db: AsyncSession
    data_dir: Path
    library_id: int
    # Whose listening it's for: only tracks they can see are answered with (a track a
    # paired server shares is seen by those it's shared with). None: any of the server's.
    user_id: int | None = None

    async def _seen(self, keys: list[int]) -> list[int]:
        if self.user_id is None or not keys:
            return keys
        can = set(
            await self.db.scalars(
                select(UserItemState.rating_key).where(
                    UserItemState.user_id == self.user_id,
                    UserItemState.library_id == self.library_id,
                    UserItemState.rating_key.in_(keys),
                )
            )
        )
        return [key for key in keys if key in can]

    async def nearest(self, key: int) -> list[int]:
        """The tracks that sound most like one, the closest first; none when it hasn't
        been analysed (or nothing sounds like it)."""
        found = await sonic_file.sounds_like(
            self.db, self.data_dir, self.library_id, key, KIND, NEAREST
        )
        return await self._seen([other for other, alike in found if alike >= ALIKE])

    async def path(self, start: int, end: int) -> list[int] | None:
        """The tracks on the way from one to the other (the two left out, and one track an
        album at most); None when either hasn't been analysed."""
        rows = await self.db.execute(
            select(TrackAnalysis.rating_key, TrackAnalysis.audio_id).where(
                TrackAnalysis.library_id == self.library_id,
                TrackAnalysis.rating_key.in_([start, end]),
            )
        )
        audio = dict(rows.all())
        if start not in audio or end not in audio:
            return None
        found = await asyncio.to_thread(
            sonic_file.between, self.data_dir, KIND, audio[start], audio[end]
        )
        if found is None:
            return None
        # (Some on the way may be other servers' tracks: they're left out.)
        keys = await self.db.execute(
            select(TrackAnalysis.audio_id, func.min(TrackAnalysis.rating_key))
            .where(TrackAnalysis.library_id == self.library_id, TrackAnalysis.audio_id.in_(found))
            .group_by(TrackAnalysis.audio_id)
        )
        by_audio = dict(keys.all())
        way = [by_audio[a] for a in found if a in by_audio and by_audio[a] not in (start, end)]
        way = await self._seen(way)
        # One track an album, and none from the two's own albums: what's nearest a track is
        # mostly the rest of its album, and a path that lingers there leads nowhere.
        albums = await self.db.execute(
            select(Track.rating_key, Track.album_rating_key).where(
                Track.library_id == self.library_id, Track.rating_key.in_([start, end, *way])
            )
        )
        album = dict(albums.all())
        seen = {album.get(start), album.get(end)} - {None}
        out: list[int] = []
        for key in way:
            if (on := album.get(key)) in seen:
                continue
            if on is not None:
                seen.add(on)
            out.append(key)
        return out
