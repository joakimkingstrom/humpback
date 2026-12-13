"""An artist's round picture in a library of Humpback's own, as the artwork editor makes it:
one of fanart.tv's logos, a search find, an upload or a text, with a recipe (`Transform`).

A recipe made from one of **fanart.tv's** logos, chosen here by a person, is what other
servers are told about (humpback.federation.friends_pictures, `round`): fanart.tv's id
and the transform, which another server can make again with its own key. Uploads, search
finds and texts stay here. A logo the bulk job put on every artist isn't a person's choice
of that logo, so it isn't told.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.artwork.images import Transform
from humpback.db.models import Artist, ArtistArtwork, OwnChosenPicture

KIND = "round"
BY_JOB = "job"  # (ArtistArtwork.settings["by"]: put on by the bulk job, not chosen one by one)


def recipe(value: Any) -> dict[str, Any] | None:
    """A recipe from elsewhere, read strictly: fanart.tv's id and a transform as the editor
    makes them. None when there's nothing usable in it."""
    from humpback import artist_art

    if not isinstance(value, dict):
        return None
    pid = value.get("id")
    if not isinstance(pid, str) or not artist_art.PICTURE_ID.fullmatch(pid):
        return None
    shape = value.get("transform")
    if not isinstance(shape, dict) or set(shape) - set(Transform.model_fields):
        return None
    try:
        transform = Transform.model_validate(shape, strict=True)
    except ValidationError:
        return None
    return {"id": pid, "transform": transform.model_dump()}


async def own_choices(db: AsyncSession, library_id: int) -> dict[str, dict[str, Any]]:
    """The round pictures people here made from fanart.tv's logos, still the artists'
    pictures, by the artist's MusicBrainz ID: `{"id", "transform"}`."""
    rows = await db.execute(
        select(Artist.mbid, ArtistArtwork.mbid, ArtistArtwork.settings)
        .join(
            ArtistArtwork,
            and_(
                ArtistArtwork.library_id == Artist.library_id,
                ArtistArtwork.item_key == Artist.item_key,
            ),
        )
        .join(
            OwnChosenPicture,
            and_(
                OwnChosenPicture.library_id == Artist.library_id,
                OwnChosenPicture.kind == "artist",
                OwnChosenPicture.item_key == Artist.item_key,
            ),
        )
        .where(Artist.library_id == library_id, ArtistArtwork.source == "fanart")
    )
    out: dict[str, dict[str, Any]] = {}
    for own_mbid, found_mbid, kept in rows:
        mbid = own_mbid or found_mbid
        if not mbid or not musicbrainz.MBID.fullmatch(mbid) or not isinstance(kept, dict):
            continue
        if kept.get("by") == BY_JOB:
            continue
        one = recipe({"id": kept.get("fanart_id"), "transform": kept.get("transform")})
        if one is not None:
            out[mbid] = one
    return out
