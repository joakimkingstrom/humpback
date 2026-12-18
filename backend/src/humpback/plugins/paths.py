"""Where a value is in a JSON answer: a small part of JSONPath.

`$` is the whole answer (or, in a field, the result it's in); then `.name`, `['name']`,
`[2]` (from the start; `[-1]` from the end), and `[*]` (each one). Nothing else: no filters,
no scripts, no recursion. A path that doesn't fit gives nothing, never an error.
"""

from __future__ import annotations

import re
from typing import Any

_STEP = re.compile(
    r"""\.(?P<name>[A-Za-z_][A-Za-z0-9_-]*)
      |\[\s*'(?P<quoted>[^'\\]*)'\s*\]
      |\[\s*"(?P<dquoted>[^"\\]*)"\s*\]
      |\[\s*(?P<index>-?\d+)\s*\]
      |\[\s*(?P<all>\*)\s*\]
      |\.(?P<dotall>\*)""",
    re.VERBOSE,
)
Step = tuple[str, str | int | None]


def steps(path: str) -> list[Step]:
    """A path's steps. Raises ValueError when it isn't one."""
    path = path.strip()
    if not path.startswith("$"):
        raise ValueError(f'"{path}" should start with $')
    out: list[Step] = []
    at = 1
    while at < len(path):
        match = _STEP.match(path, at)
        if match is None:
            raise ValueError(f'"{path}" can\'t be read from "{path[at:]}"')
        if match["name"] is not None:
            out.append(("key", match["name"]))
        elif match["quoted"] is not None:
            out.append(("key", match["quoted"]))
        elif match["dquoted"] is not None:
            out.append(("key", match["dquoted"]))
        elif match["index"] is not None:
            out.append(("index", int(match["index"])))
        else:
            out.append(("all", None))
        at = match.end()
    if len(out) > 12:
        raise ValueError(f'"{path}" has more steps than there can be (12)')
    return out


def problem(path: str) -> str | None:
    try:
        steps(path)
    except ValueError as exc:
        return str(exc)
    return None


def find(data: Any, path: str) -> list[Any]:
    """Every value at the path (one, unless it has `[*]`)."""
    found = [data]
    for kind, arg in steps(path):
        out: list[Any] = []
        for value in found:
            if kind == "key" and isinstance(value, dict) and arg in value:
                out.append(value[arg])
            elif kind == "index" and isinstance(value, list) and isinstance(arg, int):
                if -len(value) <= arg < len(value):
                    out.append(value[arg])
            elif kind == "all":
                if isinstance(value, list):
                    out.extend(value)
                elif isinstance(value, dict):
                    out.extend(value.values())
        found = out[:1000]
    return found


def first(data: Any, path: str) -> Any:
    """The first value at the path, or None."""
    found = find(data, path)
    return found[0] if found else None
