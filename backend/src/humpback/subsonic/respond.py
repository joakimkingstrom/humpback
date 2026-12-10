"""A Subsonic answer, as JSON or as XML: the same data either way.

In XML, a plain value is an attribute, a list is the element repeated, and "value" is the
element's text: how the protocol's XML and JSON forms line up.
"""

from __future__ import annotations

import json
import re
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from fastapi import Response

from humpback import __version__
from humpback.subsonic import API_VERSION, SERVER

CALLBACK = re.compile(r"^[A-Za-z_$][\w$.]{0,80}$")


class Failed(Exception):
    """The call can't be answered: Subsonic's error code, and why in words."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _xml(tag: str, value: Any) -> str:
    if not isinstance(value, dict):
        return f"<{tag}>{escape(_text(value))}</{tag}>"
    attributes: list[str] = []
    children: list[str] = []
    text = ""
    for key, item in value.items():
        if item is None:
            continue
        if key == "value" and not isinstance(item, dict | list):
            text = escape(_text(item))
        elif isinstance(item, list):
            children.extend(_xml(key, each) for each in item)
        elif isinstance(item, dict):
            children.append(_xml(key, item))
        else:
            attributes.append(f" {key}={quoteattr(_text(item))}")
    inside = "".join(children) + text
    if not inside:
        return f"<{tag}{''.join(attributes)}/>"
    return f"<{tag}{''.join(attributes)}>{inside}</{tag}>"


def _present(value: Any) -> Any:
    """Without what there's nothing of: the protocol leaves a missing value out."""
    if isinstance(value, dict):
        return {k: _present(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_present(v) for v in value]
    return value


def answer(
    payload: dict[str, Any] | None,
    fmt: str | None,
    callback: str | None = None,
    failed: Failed | None = None,
) -> Response:
    body: dict[str, Any] = {
        "status": "failed" if failed else "ok",
        "version": API_VERSION,
        "type": SERVER,
        "serverVersion": __version__,
        "openSubsonic": True,
    }
    if failed:
        body["error"] = {"code": failed.code, "message": failed.message}
    body.update(_present(payload or {}))
    if fmt == "json":
        return Response(json.dumps({"subsonic-response": body}), media_type="application/json")
    if fmt == "jsonp" and callback and CALLBACK.match(callback):
        text = f"{callback}({json.dumps({'subsonic-response': body})});"
        return Response(text, media_type="application/javascript")
    xml = _xml("subsonic-response", {"xmlns": "http://subsonic.org/restapi", **body})
    return Response(f'<?xml version="1.0" encoding="UTF-8"?>\n{xml}', media_type="application/xml")
