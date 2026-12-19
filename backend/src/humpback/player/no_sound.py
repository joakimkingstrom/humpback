"""Without our own sound analysis (none yet, or none any more): the DJs and the dials that go
by the sound have nothing to go on, so they're left out, and a station plays on without them.

A station keeps its settings: as soon as tracks are analysed, they're used again. Until then
it plays as if it had no DJ, Heaviness and the server's own dials were at Any, and it had no
instrument. (Energy and the other dials have more to go on than the sound, and stay.)"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.schemas import StationSpec
from humpback.db.models import SonicImport


async def analysed(db: AsyncSession, library_id: int) -> bool:
    """Whether the library's tracks have their sound analysed: the worker read the analyser's
    results for it, and some of its tracks are in them."""
    found = await db.get(SonicImport, library_id)
    return found is not None and found.problem is None and found.matched > 0


def without_sound(spec: StationSpec) -> StationSpec:
    """The station as it plays without the analysis."""
    return spec.model_copy(
        update={
            "dj": "none",
            "dials": spec.dials.model_copy(update={"heavy": 0}),
            "own_dials": {},
            "instrument": None,
            "without": [],
        }
    )
