"""MOAR! (the bar and now playing): one more song like this one, next."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.routes.servers import get_user_server, server_client
from humpback.api.schemas import MoarIn, MoarOut, MoarSeenOut, PlayerSettings
from humpback.player import moar
from humpback.player.own_ears import OwnEars

router = APIRouter(prefix="/api/servers/{server_id}/player/moar", tags=["player"])


@router.post("", response_model=MoarOut)
async def moar_pick(
    server_id: int,
    body: MoarIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> MoarOut:
    """The song MOAR! adds after this one, by the person's MOAR! settings (it's remembered,
    and left out for 30 days). 404: nothing new to add."""
    us = await get_user_server(db, user, server_id)
    client = server_client(us, cipher, settings, http)
    prefs = PlayerSettings.model_validate((user.preferences or {}).get("player") or {})
    found = await moar.pick(
        db,
        client,
        us,
        user.id,
        body.rating_key,
        prefs.moar_mode,
        prefs.moar_pick,
        set(body.exclude),
        own=(
            OwnEars(db, settings.data_dir, us.server_id, user.id)
            if prefs.own_ears or us.server.kind != "plex"
            else None
        ),
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "MOAR! has nothing new to add for this one")
    return MoarOut(rating_key=found.rating_key, title=found.title, artist=found.artist)


@router.get("/seen", response_model=MoarSeenOut)
async def moar_seen(server_id: int, db: DbDep, user: UserDep) -> MoarSeenOut:
    us = await get_user_server(db, user, server_id)
    count = len(await moar.seen(db, user.id, us.server_id))
    await db.commit()
    return MoarSeenOut(count=count)


@router.delete("/seen", status_code=status.HTTP_204_NO_CONTENT)
async def moar_forget(server_id: int, db: DbDep, user: UserDep) -> Response:
    """Forget what MOAR! has added (it may pick those again)."""
    us = await get_user_server(db, user, server_id)
    await moar.forget(db, user.id, us.server_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
