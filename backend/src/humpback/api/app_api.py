"""The iPhone app's contract with the server: which routes it uses, and the API level.

The app is a second interface, released on its own, so it meets servers older and newer than
itself. Two numbers in `GET /api/health` say whether it can work with this one:

- `api_level`: raised whenever a route the app uses changes, additions included. An app that
  needs something added at level 3 asks for 3 or more.
- `api_oldest`: the oldest level an app may have been built for and still work here. Raised
  only when a change would break an older app (a field taken away, a type changed, a new
  required parameter). Apps built for an older level then ask for an update.

The routes are in OPERATIONS. Their shapes at the current level are kept in
`clients/app-api.json`: an OpenAPI document with those routes and the schemas they use (no
descriptions), which the iPhone app generates its client from. `tests/test_app_api.py` compares
the live API with it; a change to one of these routes fails it until the level is raised and the
file recorded again (`UPDATE_APP_API=1`). A change that would break an older app also needs
`api_oldest` raised.
"""

from __future__ import annotations

import copy
from typing import Any

API_LEVEL = 67
API_OLDEST = 48

L = "/api/libraries/{library_id}"

# (method, path) of every route the iPhone app uses.
OPERATIONS: tuple[tuple[str, str], ...] = (
    # The server, and signing in.
    ("get", "/api/health"),
    ("post", "/api/auth/app-sign-in/redeem"),
    ("get", "/api/auth/me"),
    ("post", "/api/auth/logout"),
    ("get", "/api/libraries"),
    # The library.
    ("get", f"{L}/library/artists"),
    ("get", f"{L}/library/artists/{{item_key}}"),
    ("get", f"{L}/library/albums"),
    ("get", f"{L}/library/albums/{{item_key}}"),
    ("get", f"{L}/library/search"),
    ("get", f"{L}/image"),
    ("get", f"{L}/library/tracks"),
    # Where each letter starts in Artists, Albums and Tracks (the A to Z down their side).
    ("get", f"{L}/library/artists/index"),
    ("get", f"{L}/library/albums/index"),
    ("get", f"{L}/library/tracks/index"),
    # Tracks grouped by artist or year, with how many each has.
    ("get", f"{L}/library/tracks/groups"),
    # Countries: how many artists each has, and a country's artists.
    ("get", f"{L}/library/stats/countries"),
    ("get", f"{L}/library/stats/countries/{{code}}"),
    # Playlists: made by hand in the app (named, tracks taken out and moved), or deleted.
    ("get", f"{L}/playlists"),
    ("post", f"{L}/playlists"),
    ("put", f"{L}/playlists/{{playlist_id}}"),
    ("delete", f"{L}/playlists/{{playlist_id}}"),
    ("get", f"{L}/playlists/{{playlist_id}}/songs"),
    ("post", f"{L}/playlists/{{playlist_id}}/songs"),
    ("put", f"{L}/playlists/{{playlist_id}}/songs"),
    ("get", f"{L}/playlists/{{playlist_id}}/image"),
    # Playing, and the queue.
    ("get", f"{L}/player/tracks/{{item_key}}/stream"),
    ("get", f"{L}/player/tracks/{{item_key}}/levels"),
    ("post", f"{L}/player/tracks/described"),
    ("get", f"{L}/player/albums/{{item_key}}/neighbour"),
    ("get", f"{L}/player/recent"),
    ("post", f"{L}/player/queues"),
    ("get", f"{L}/player/queues/{{queue_id}}"),
    ("post", f"{L}/player/queues/{{queue_id}}/items"),
    ("post", f"{L}/player/queues/{{queue_id}}/items/{{item_id}}/move"),
    ("post", f"{L}/player/queues/{{queue_id}}/shuffle"),
    ("delete", f"{L}/player/queues/{{queue_id}}/items/{{item_id}}"),
    ("post", f"{L}/player/timeline"),
    # Plays with no connection, told later (level 66).
    ("post", f"{L}/player/plays"),
    # Carrying on from another player (the browser): where it is, in which queue.
    ("get", f"{L}/player/elsewhere"),
    # Taking over from another player, and being taken over: told to pause, then to stop.
    ("post", f"{L}/player/take-over"),
    ("post", f"{L}/player/commands/{{command_id}}/done"),
    # Remote control: your other players, telling one what to do, and the line that says what
    # it's told, what the others do and the answers (level 40). Level 41: the line says
    # whether the player can start sound (`can_start`), and a command who sent it (`by_player`).
    # Level 42: a carry_on can be something new to play there (`moved` false): the player
    # that sent it plays on. Level 48: GET …/player/commands, the line's first form, is gone.
    ("get", f"{L}/player/players"),
    ("post", f"{L}/player/players/{{player}}/commands"),
    ("get", f"{L}/player/line"),
    # The DJs on the server: a queue's DJ, its station's dials, and MOAR!.
    ("put", f"{L}/player/queues/{{queue_id}}/dj"),
    ("post", f"{L}/player/queues/{{queue_id}}/station"),
    ("post", f"{L}/player/queues/{{queue_id}}/moar"),
    # Radios and DJs.
    ("get", f"{L}/radio/stations"),
    ("get", f"{L}/radio/stations/{{station_id}}/picture"),
    # Ratings.
    ("post", f"{L}/ratings"),
    ("get", f"{L}/ratings/{{item_key}}"),
    ("post", f"{L}/ratings/{{item_key}}/undo"),
    ("get", f"{L}/ratings"),
    # Rate: its cards, a clip of each to listen to, and Undo going further back each time.
    ("post", f"{L}/rate/queue"),
    ("get", f"{L}/rate/sample"),
    ("get", f"{L}/tracks/{{item_key}}/preview.m4a"),
    ("post", f"{L}/ratings/undo"),
    # Guess the intro: a round, the search for a guess, checking it, its playlist, and the scores.
    ("get", f"{L}/game/round"),
    ("get", f"{L}/game/search"),
    ("post", f"{L}/game/check"),
    ("post", f"{L}/game/playlist"),
    ("get", "/api/game/stats"),
    ("post", "/api/game/results"),
    # Guess the intro offline: rounds made ahead with their answers, and the names to guess from.
    ("post", f"{L}/game/packs"),
    ("get", f"{L}/game/names"),
    ("get", "/api/game/leaderboard"),
    # About and lyrics.
    ("get", f"{L}/player/tracks/{{item_key}}/lyrics"),
    ("post", f"{L}/player/tracks/{{item_key}}/lyrics/search"),
    ("get", f"{L}/library/artists/{{item_key}}/members"),
    ("get", f"{L}/library/albums/{{item_key}}/credits"),
    ("get", f"{L}/library/albums/{{item_key}}/liner-notes"),
    # Saved sessions, and the person's preferences (pins among them).
    ("get", f"{L}/player/sessions"),
    ("post", f"{L}/player/sessions"),
    ("delete", f"{L}/player/sessions/{{session_id}}"),
    ("put", "/api/auth/me/preferences"),
    # The station editor.
    ("post", f"{L}/radio/stations"),
    ("put", f"{L}/radio/stations/{{station_id}}"),
    ("delete", f"{L}/radio/stations/{{station_id}}"),
    # Your stations dragged into order (Home's Your stations, in full).
    ("put", f"{L}/radio/stations/order"),
    ("get", f"{L}/sonic/dials"),
    ("get", f"{L}/sonic"),  # the analysis: there or not, its dials learnt, their words
    ("get", f"{L}/sonic/instruments"),
    # A track's sound along it, for the sound curve (beta) on Now playing.
    ("get", f"{L}/sonic/tracks/{{item_key}}"),
    ("get", f"{L}/playlist-art/presets"),
    ("post", f"{L}/playlist-art/preview"),
    # Artist pages in full.
    ("get", f"{L}/library/artists/{{item_key}}/appears-on"),
    ("get", f"{L}/library/artists/{{item_key}}/covers"),
    ("get", f"{L}/library/artists/{{item_key}}/neighbours"),
    ("get", f"{L}/library/artists/{{item_key}}/sounds-like"),
    ("get", "/api/live/artists/{library_id}/{item_key}/gigs"),
    ("get", "/api/gigs/artist/{library_id}/{item_key}"),
    ("get", f"{L}/library/artists/{{item_key}}/fanart/{{kind}}"),  # the header and the logo
    # Lidarr, to add a similar artist who isn't in the library; and whether the person may
    # ask for music (the request itself is made on the web page).
    ("get", "/api/lidarr"),
    ("get", "/api/lidarr/artists/lookup"),
    ("post", "/api/lidarr/artists"),
    ("get", "/api/requests/me"),
    # A quality upgrade of an album through Lidarr (admins): how good Lidarr's copy is, the
    # better copies its indexers have, choosing one (put in place by the worker when Lidarr's
    # profile won't), or Lidarr looking by itself.
    ("get", f"{L}/library/albums/{{item_key}}/better-copy"),
    ("get", f"{L}/library/albums/{{item_key}}/better-copy/releases"),
    ("post", f"{L}/library/albums/{{item_key}}/better-copy/grab"),
    ("post", f"{L}/library/albums/{{item_key}}/better-copy/search"),
    ("post", "/api/lidarr/releases"),
    # Collections and tags.
    ("get", f"{L}/collections"),
    ("get", f"{L}/collections/{{collection_id}}"),
    ("get", f"{L}/library/tags"),
    ("get", f"{L}/library/tags/{{tag_id}}"),
    # Rediscover.
    ("get", "/api/stats/rediscover"),
    ("put", "/api/stats/rediscover/hidden/{item_key}"),
    ("delete", "/api/stats/rediscover/hidden/{item_key}"),
    # Home's widgets.
    ("get", "/api/stats/overview"),
    ("get", "/api/stats/activity"),
    ("get", "/api/stats/on-this-day"),
    ("get", "/api/today"),
    ("get", "/api/news"),
    ("get", f"{L}/library/heard"),
    ("get", "/api/live/shows"),
    ("get", "/api/live/settings"),
    # Friends: their libraries, and whose music the library shows (everything, only the
    # person's own, or one friend's: a friend's music is in the person's own library).
    ("get", "/api/shared-libraries"),
    ("put", f"{L}/shared"),
    # Share links: made, listed, changed (what a soniverse's shows), and stopped; the
    # address and default expiry they're made with.
    ("get", "/api/sharing"),
    ("post", f"{L}/shares"),
    ("get", "/api/shares"),
    ("patch", "/api/shares/{share_id}"),
    ("delete", "/api/shares/{share_id}"),
    # A public link opened in the app: what it is in the person's own library, else what it
    # shows anyone, from the server it's on (level 49).
    ("get", "/api/shares/here/{token}"),
    ("get", "/api/s/{token}"),
    ("get", "/api/s/{token}/cover"),
    ("get", "/api/s/{token}/tracks/{n}/stream"),
    ("post", "/api/s/{token}/listened"),
    # Your broadcast (level 58): started, changed and stopped, and what listeners ask for.
    ("get", f"{L}/broadcast"),
    ("post", f"{L}/broadcast"),
    ("patch", f"{L}/broadcast"),
    ("delete", f"{L}/broadcast"),
    ("post", f"{L}/broadcast/requests/{{request_id}}/add"),
    ("delete", f"{L}/broadcast/requests/{{request_id}}"),
    ("post", f"{L}/broadcast/requests/{{request_id}}/block"),
    # And the tracks they've added themselves (level 61).
    ("delete", f"{L}/broadcast/added/{{item_id}}"),
    ("post", f"{L}/broadcast/added/{{item_id}}/block"),
    # Someone's broadcast, listened to in the app: from the server it's on, as anyone with
    # the link.
    ("get", "/api/broadcast/{token}/line"),
    ("get", "/api/broadcast/{token}/tracks/{item}/stream"),
    ("get", "/api/broadcast/{token}/tracks/{item}/cover"),
    ("get", "/api/broadcast/{token}/tracks/{item}/levels"),
    ("get", "/api/broadcast/{token}/tracks/{item}/lyrics"),
    ("get", "/api/broadcast/{token}/tracks/{item}/about"),
    ("get", "/api/broadcast/{token}/tracks/{item}/artist"),
    ("get", "/api/broadcast/{token}/search"),
    ("get", "/api/broadcast/{token}/found/{key}/cover"),
    ("post", "/api/broadcast/{token}/requests"),
    ("put", "/api/broadcast/{token}/requests/{request_id}/vote"),
    # The soniverse: the map, and the chosen artists' tracks to play.
    ("get", f"{L}/soniverse"),
    ("post", f"{L}/soniverse/tracks"),
    # My library (level 52): the person's own part of the library, switched to and from
    # (from: PUT …/shared), made by the wizard, and changed artist by artist.
    ("put", f"{L}/shared"),
    ("get", f"{L}/my-library"),
    ("put", f"{L}/my-library"),
    ("delete", f"{L}/my-library"),
    ("put", f"{L}/my-library/on"),
    ("put", f"{L}/my-library/radios"),
    ("get", f"{L}/my-library/artists"),
    ("put", f"{L}/my-library/artists/{{item_key}}"),
    ("post", f"{L}/my-library/preview"),
    ("post", f"{L}/my-library/examples"),
    # Games: the quiz (its kinds, a game, each answer, the scores) and Six degrees (whether it
    # can be played, a game, each click, undo, giving up, the scores).
    ("get", f"{L}/quiz/kinds"),
    ("post", f"{L}/quiz"),
    ("post", "/api/quiz/{game_id}/answers"),
    ("get", "/api/quiz/{game_id}/questions/{question}/sound.m4a"),
    ("get", "/api/quiz/leaderboard"),
    # Offline quiz packs: games with their answers to play offline, and each one played.
    ("post", f"{L}/quiz/packs"),
    ("post", "/api/quiz/{game_id}/played"),
    ("get", f"{L}/six-degrees"),
    ("post", f"{L}/six-degrees"),
    ("post", "/api/six-degrees/{game_id}/moves"),
    ("post", "/api/six-degrees/{game_id}/undo"),
    ("post", "/api/six-degrees/{game_id}/give-up"),
    ("get", "/api/six-degrees/leaderboard"),
    # Offline Six degrees packs: games with their ways to play offline, and each one played.
    ("post", f"{L}/six-degrees/packs"),
    ("post", "/api/six-degrees/{game_id}/played"),
    ("get", "/api/parties"),
)

# Words for people, not shapes: left out of the contract, so rewording a docstring isn't a change.
_WORDS = {"description", "summary", "title", "examples", "example"}


# Keys whose values are maps of names (a property called "title" is a field, not a word).
_NAMES = {"properties", "schemas", "paths", "responses", "content", "patternProperties", "$defs"}


def _plain(node: Any, names: bool = False) -> Any:
    if isinstance(node, dict):
        return {
            k: _plain(v, k in _NAMES and not names)
            for k, v in sorted(node.items())
            if names or k not in _WORDS
        }
    if isinstance(node, list):
        return [_plain(v) for v in node]
    return node


def _refs(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            found.add(ref.rsplit("/", 1)[1])
        for v in node.values():
            _refs(v, found)
    elif isinstance(node, list):
        for v in node:
            _refs(v, found)


def contract(openapi: dict[str, Any]) -> dict[str, Any]:
    """The app's part of the server's OpenAPI document: its routes and every schema they use,
    without descriptions, with the levels beside them. Raises KeyError for a route that's gone."""
    paths: dict[str, dict[str, Any]] = {}
    for method, path in OPERATIONS:
        paths.setdefault(path, {})[method] = copy.deepcopy(openapi["paths"][path][method])
    schemas = openapi.get("components", {}).get("schemas", {})
    wanted: set[str] = set()
    _refs(paths, wanted)
    todo = list(wanted)
    while todo:
        more: set[str] = set()
        _refs(schemas[todo.pop()], more)
        todo.extend(more - wanted)
        wanted |= more
    plain: dict[str, Any] = _plain(
        {
            "openapi": openapi["openapi"],
            "x-humpback-api-level": API_LEVEL,
            "x-humpback-api-oldest": API_OLDEST,
            "paths": paths,
            "components": {"schemas": {name: schemas[name] for name in sorted(wanted)}},
        }
    )
    # (OpenAPI needs the document's title and each answer's description, so they're there,
    # the descriptions empty: they're wording.)
    for ops in plain["paths"].values():
        for op in ops.values():
            for answer in op.get("responses", {}).values():
                answer["description"] = ""
    return {
        "info": {"title": "Humpback: the iPhone app's routes", "version": str(API_LEVEL)},
        **plain,
    }


# --- What would break an older app -------------------------------------------------------


class _Doc:
    def __init__(self, doc: dict[str, Any]) -> None:
        self.schemas: dict[str, Any] = doc.get("components", {}).get("schemas", {})
        self.paths: dict[str, Any] = doc.get("paths", {})

    def resolve(self, schema: Any) -> dict[str, Any]:
        """A schema with its $ref followed, and `anyOf: [X, null]` as X marked nullable."""
        seen = 0
        while isinstance(schema, dict) and "$ref" in schema and seen < 50:
            schema = self.schemas.get(schema["$ref"].rsplit("/", 1)[1], {})
            seen += 1
        if not isinstance(schema, dict):
            return {}
        options = schema.get("anyOf") or schema.get("oneOf")
        if options:
            real = [o for o in options if o != {"type": "null"}]
            if len(real) == 1 and len(real) < len(options):
                return {**self.resolve(real[0]), "nullable": True}
        return schema


def _kind(s: dict[str, Any]) -> str:
    if "anyOf" in s or "oneOf" in s:
        return "union"
    kind = s.get("type")
    if isinstance(kind, list):
        return "|".join(sorted(k for k in kind if k != "null"))
    if kind is None and "properties" in s:
        return "object"
    return str(kind)


def _compare(
    old: _Doc,
    new: _Doc,
    a: Any,
    b: Any,
    where: str,
    sent: bool,
    out: list[str],
    depth: int = 0,
) -> None:
    """`sent`: the app sends this (a body or parameter), else the server answers with it."""
    if depth > 12:
        return
    x, y = old.resolve(a), new.resolve(b)
    if not x or not y:
        return
    if _kind(x) != _kind(y):
        out.append(f"{where}: was {_kind(x)}, now {_kind(y)}")
        return
    if not sent and y.get("nullable") and not x.get("nullable"):
        out.append(f"{where}: can be null now")
    if sent and x.get("nullable") and not y.get("nullable"):
        out.append(f"{where}: no longer takes null")
    if sent and "enum" in x and "enum" in y:
        gone = sorted(set(map(str, x["enum"])) - set(map(str, y["enum"])))
        if gone:
            out.append(f"{where}: no longer takes {', '.join(gone)}")
    if _kind(x) == "array":
        _compare(old, new, x.get("items"), y.get("items"), f"{where}[]", sent, out, depth + 1)
        return
    props_x, props_y = x.get("properties", {}), y.get("properties", {})
    need_x, need_y = set(x.get("required", [])), set(y.get("required", []))
    for name, schema in props_x.items():
        if name not in props_y:
            out.append(f"{where}.{name}: gone")
            continue
        if not sent and name in need_x and name not in need_y:
            out.append(f"{where}.{name}: may be missing now")
        _compare(old, new, schema, props_y[name], f"{where}.{name}", sent, out, depth + 1)
    if sent:
        for name in sorted(need_y - need_x):
            out.append(f"{where}.{name}: new and required")


def _body(op: dict[str, Any]) -> Any:
    return op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")


def _answer(op: dict[str, Any]) -> Any:
    for code, answer in sorted(op.get("responses", {}).items()):
        if code.startswith("2"):
            return answer.get("content", {}).get("application/json", {}).get("schema")
    return None


def breaking(before: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """What in `now` would break an app built against `before` (both contracts, or whole
    OpenAPI documents). Additions are never breaking."""
    old, new = _Doc(before), _Doc(now)
    out: list[str] = []
    for path, ops in old.paths.items():
        for method, op in ops.items():
            where = f"{method.upper()} {path}"
            then = new.paths.get(path, {}).get(method)
            if then is None:
                out.append(f"{where}: gone")
                continue
            params = {(p["in"], p["name"]): p for p in op.get("parameters", [])}
            params_now = {(p["in"], p["name"]): p for p in then.get("parameters", [])}
            for key, p in params.items():
                if key not in params_now:
                    out.append(f"{where} {key[0]} {key[1]}: gone")
                    continue
                _compare(
                    old,
                    new,
                    p.get("schema"),
                    params_now[key].get("schema"),
                    f"{where} {key[0]} {key[1]}",
                    True,
                    out,
                )
            for key, p in params_now.items():
                if key not in params and p.get("required"):
                    out.append(f"{where} {key[0]} {key[1]}: new and required")
            if _body(op) is not None or _body(then) is not None:
                if _body(op) is None:
                    if then.get("requestBody", {}).get("required"):
                        out.append(f"{where} body: new and required")
                else:
                    _compare(old, new, _body(op), _body(then), f"{where} body", True, out)
            _compare(old, new, _answer(op), _answer(then), f"{where} answer", False, out)
    return out
