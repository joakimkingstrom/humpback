"""The open network's routes all answer the same way (humpback.api.routes.network)."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from humpback.api.routes import network
from humpback.federation import keys, open_analysis, open_network, standing, texts
from humpback.federation.signing import BadSignature


def _request() -> Request:
    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"{}", "more_body": False}

    scope = {"type": "http", "method": "POST", "path": "/federation/open/dials",
             "query_string": b"", "headers": []}  # fmt: skip
    return Request(scope, receive)


@pytest.fixture(autouse=True)
def taking_part(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(open_network, "is_on", AsyncMock(return_value=True))
    monkeypatch.setattr(keys, "network", AsyncMock(return_value="our key"))


@pytest.mark.parametrize(
    ("raised", "status"),
    [
        (BadSignature("no"), 401),
        (standing.Stopped(), 403),
        (texts.NotGiven(), 404),
        (open_analysis.NotGiven(), 404),
        (ValueError("not a bucket"), 400),
        (open_network.Busy(2.5), 429),
    ],
)
async def test_a_refusal_says_why_and_counts_only_for_a_meeting(
    raised: Exception, status: int
) -> None:
    async def give(me: str, **asked: Any) -> dict[str, Any]:
        raise raised

    for counted in (False, True):
        db = AsyncMock()
        with pytest.raises(HTTPException) as refused:
            await network._answer(_request(), db, AsyncMock(), give, count_refusals=counted)
        assert refused.value.status_code == status
        assert db.commit.await_count == (1 if counted else 0)


async def test_an_answer_is_given_and_counted() -> None:
    asked: dict[str, Any] = {}

    async def give(me: str, **request: Any) -> dict[str, Any]:
        asked.update(request, me=me)
        return {"bucket": "ab"}

    db = AsyncMock()
    assert await network._answer(_request(), db, AsyncMock(), give) == {"bucket": "ab"}
    assert db.commit.await_count == 1
    assert asked["me"] == "our key" and asked["path"] == "/federation/open/dials"
    assert asked["body"] == b"{}" and asked["method"] == "POST"


async def test_nothing_is_answered_while_this_server_isnt_taking_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(open_network, "is_on", AsyncMock(return_value=False))
    give = AsyncMock()
    with pytest.raises(HTTPException) as refused:
        await network._answer(_request(), AsyncMock(), AsyncMock(), give)
    assert refused.value.status_code == 404
    give.assert_not_awaited()
