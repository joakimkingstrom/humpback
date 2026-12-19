"""What MOAR! has added lately (left out for 30 days), and forgetting it. What it adds goes
in through the queue (POST …/player/queues/{queue_id}/moar)."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import MoarSeenOut
from humpback.player import moar

router = APIRouter(prefix="/api/libraries/{library_id}/player/moar", tags=["player"])


@router.get("/seen", response_model=MoarSeenOut)
async def moar_seen(library_id: int, db: DbDep, user: UserDep) -> MoarSeenOut:
    conn = await get_connection(db, user, library_id)
    count = len(await moar.seen(db, user.id, conn.library_id))
    await db.commit()
    return MoarSeenOut(count=count)


@router.delete("/seen", status_code=status.HTTP_204_NO_CONTENT)
async def moar_forget(library_id: int, db: DbDep, user: UserDep) -> Response:
    """Forget what MOAR! has added (it may pick those again)."""
    conn = await get_connection(db, user, library_id)
    await moar.forget(db, user.id, conn.library_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
