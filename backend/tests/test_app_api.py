"""The iPhone app's contract (humpback.api.app_api): the routes it uses keep their shapes, or
the API level says they changed.

When a test here fails because one of the app's routes changed:
1. Raise API_LEVEL in humpback/api/app_api.py.
2. If the change would break an app built before it (the failure lists what), make it
   compatible instead, or also set API_OLDEST to the new API_LEVEL.
3. Record it: `UPDATE_APP_API=1 uv run pytest tests/test_app_api.py`, and commit
   clients/app-api.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from humpback.api.app_api import API_LEVEL, API_OLDEST, OPERATIONS, breaking, contract
from tests.fakes import client_for

RECORDED = Path(__file__).resolve().parents[2] / "clients" / "app-api.json"
HOW = "Then record it: UPDATE_APP_API=1 uv run pytest tests/test_app_api.py"


def test_every_route_the_app_uses_is_there(app: FastAPI) -> None:
    paths = app.openapi()["paths"]
    missing = [f"{m.upper()} {p}" for m, p in OPERATIONS if m not in paths.get(p, {})]
    assert not missing, f"The iPhone app uses these, and they're gone: {missing}"


def test_the_app_routes_match_the_level(app: FastAPI) -> None:
    now = contract(app.openapi())
    if not RECORDED.exists():
        if os.environ.get("UPDATE_APP_API"):
            RECORDED.write_text(json.dumps(now, indent=2) + "\n")
            return
        raise AssertionError(f"No {RECORDED.name} yet. {HOW}")
    before: dict[str, Any] = json.loads(RECORDED.read_text())
    if now == before:
        return
    problems: list[str] = []
    level, oldest = before["x-humpback-api-level"], before["x-humpback-api-oldest"]
    if now["paths"] != before["paths"] or now["components"] != before["components"]:
        if API_LEVEL <= level:
            problems.append(f"A route the iPhone app uses changed: raise API_LEVEL above {level}.")
        breaks = breaking(before, now)
        if breaks and API_OLDEST <= level:
            problems.append(
                "These would break an app built for level "
                f"{level}: {breaks}. Keep them compatible, or set API_OLDEST to API_LEVEL."
            )
    if API_OLDEST < oldest or API_LEVEL < level:
        problems.append("The levels only go up.")
    assert not problems, " ".join(problems)
    if not os.environ.get("UPDATE_APP_API"):
        raise AssertionError(f"The levels are right. {HOW}")
    RECORDED.write_text(json.dumps(now, indent=2) + "\n")


async def test_health_tells_the_app_the_levels(app: FastAPI) -> None:
    health = (await client_for(app).get("/api/health")).json()
    assert (health["api_level"], health["api_oldest"]) == (API_LEVEL, API_OLDEST)


def test_what_breaks_an_older_app() -> None:
    """Taking away, retyping, or newly requiring breaks an older app; adding doesn't."""

    def doc(answer: dict[str, Any], body: dict[str, Any], params: list[Any]) -> dict[str, Any]:
        return {
            "paths": {
                "/x": {
                    "post": {
                        "parameters": params,
                        "requestBody": {"content": {"application/json": {"schema": body}}},
                        "responses": {"200": {"content": {"application/json": {"schema": answer}}}},
                    }
                }
            }
        }

    answer: dict[str, Any] = {
        "type": "object",
        "properties": {"title": {"type": "string"}, "year": {"type": "integer"}},
        "required": ["title", "year"],
    }
    body: dict[str, Any] = {
        "type": "object",
        "properties": {"key": {"type": "integer"}},
        "required": ["key"],
    }
    params = [{"in": "query", "name": "t", "required": False, "schema": {"type": "string"}}]
    before = doc(answer, body, params)

    more = doc(
        {**answer, "properties": {**answer["properties"], "new": {"type": "string"}}},
        {**body, "properties": {**body["properties"], "extra": {"type": "string"}}},
        [*params, {"in": "query", "name": "u", "required": False, "schema": {"type": "string"}}],
    )
    assert breaking(before, more) == []

    fewer = doc(
        {**answer, "properties": {"title": {"type": "string"}}, "required": ["title"]},
        {**body, "required": ["key", "other"], "properties": {**body["properties"], "other": {}}},
        [{"in": "query", "name": "must", "required": True, "schema": {"type": "string"}}],
    )
    assert breaking(before, fewer) == [
        "POST /x query t: gone",
        "POST /x query must: new and required",
        "POST /x body.other: new and required",
        "POST /x answer.year: gone",
    ]

    nullable = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    retyped = doc(
        {**answer, "properties": {"title": {"type": "integer"}, "year": nullable}},
        body,
        params,
    )
    assert breaking(before, retyped) == [
        "POST /x answer.title: was string, now integer",
        "POST /x answer.year: can be null now",
    ]
