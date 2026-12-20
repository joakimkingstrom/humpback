"""/metrics: Humpback's numbers for Prometheus (humpback.metrics), for admins. Prometheus signs
in with an API token that can read the server's settings."""

from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST

from humpback import metrics as numbers
from humpback.api.deps import AdminDep, DbDep, SettingsDep

router = APIRouter(tags=["metrics"])


@router.get("/metrics", include_in_schema=False)
async def metrics(db: DbDep, settings: SettingsDep, _: AdminDep) -> Response:
    return Response(await numbers.exposition(db, settings), media_type=CONTENT_TYPE_LATEST)
