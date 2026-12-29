"""The DJs going by our own analysis of the sound.

The DJs ask two things: which tracks sound most like one, and which lie on the way from one
track to another (the sonic path). Our own analysis answers both from the numbers it keeps
for every track (humpback.sonic_file). Where a track hasn't been analysed yet, there's
nothing to go by.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file, work_pool
from humpback.db.models import Track, TrackAnalysis, UserItemState
from humpback.library.queries import long_enough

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
        """Those of them that can be picked: long enough, and the person can see them."""
        if not keys:
            return keys
        long = set(
            await self.db.scalars(
                select(Track.item_key).where(
                    Track.library_id == self.library_id, Track.item_key.in_(keys), long_enough()
                )
            )
        )
        keys = [key for key in keys if key in long]
        if self.user_id is None:
            return keys
        can = set(
            await self.db.scalars(
                select(UserItemState.item_key).where(
                    UserItemState.user_id == self.user_id,
                    UserItemState.library_id == self.library_id,
                    UserItemState.item_key.in_(keys),
                )
            )
        )
        return [key for key in keys if key in can]

    async def nearest(self, key: int, count: int = NEAREST) -> list[int]:
        """The `count` tracks that sound most like one, the closest first; none when it
        hasn't been analysed (or nothing sounds like it)."""
        found = await sonic_file.sounds_like(
            self.db, self.data_dir, self.library_id, key, KIND, count
        )
        return await self._seen([other for other, alike in found if alike >= ALIKE])

    async def path(self, start: int, end: int) -> list[int] | None:
        """The tracks on the way from one to the other (the two left out, and one track an
        album at most); None when either hasn't been analysed."""
        rows = await self.db.execute(
            select(TrackAnalysis.item_key, TrackAnalysis.audio_id).where(
                TrackAnalysis.library_id == self.library_id,
                TrackAnalysis.item_key.in_([start, end]),
            )
        )
        audio = dict(rows.all())
        if start not in audio or end not in audio:
            return None
        # (In a process of its own: see humpback.work_pool. Too slow, and there's no path
        # this time.)
        try:
            found = await work_pool.quick(
                sonic_file.between, self.data_dir, KIND, audio[start], audio[end]
            )
        except work_pool.Unanswered:
            return None
        if found is None:
            return None
        # (Some on the way may be other servers' tracks: they're left out.)
        keys = await self.db.execute(
            select(TrackAnalysis.audio_id, func.min(TrackAnalysis.item_key))
            .where(TrackAnalysis.library_id == self.library_id, TrackAnalysis.audio_id.in_(found))
            .group_by(TrackAnalysis.audio_id)
        )
        by_audio = dict(keys.all())
        way = [by_audio[a] for a in found if a in by_audio and by_audio[a] not in (start, end)]
        way = await self._seen(way)
        # One track an album, and none from the two's own albums: what's nearest a track is
        # mostly the rest of its album, and a path that lingers there leads nowhere.
        albums = await self.db.execute(
            select(Track.item_key, Track.album_item_key).where(
                Track.library_id == self.library_id, Track.item_key.in_([start, end, *way])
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
