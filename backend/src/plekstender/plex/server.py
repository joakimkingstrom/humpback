"""Client for a Plex Media Server, and selection of a reachable connection."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx
from PIL import ImageFile
from pydantic import BaseModel, Field

from plekstender.config import Settings
from plekstender.plex.tv import Connection, PlexAuthError, PlexError, Resource, plex_headers
from plekstender.security.crypto import TokenCipher, token_cipher

if TYPE_CHECKING:
    from plekstender.db.models import UserServer

log = logging.getLogger(__name__)

PROBE_TIMEOUT = httpx.Timeout(5.0, connect=3.0)
# /library/parts/{id}/{changed-at}/file.ext (as Plex lists a track's media part).
PART_KEY = re.compile(r"^/library/parts/\d+/[^?#]*$")
API_TIMEOUT = httpx.Timeout(20.0, connect=5.0)


class LibrarySection(BaseModel):
    key: str
    title: str
    type: str
    agent: str | None = None


@dataclass(frozen=True)
class ChosenConnection:
    uri: str
    kind: str  # local | remote | relay


def connection_kind(conn: Connection) -> str:
    if conn.relay:
        return "relay"
    return "local" if conn.local else "remote"


def connection_priority(conn: Connection) -> tuple[int, int, int]:
    """Lower sorts first: local before remote before relay; IPv4 and HTTPS preferred."""
    kind_rank = {"local": 0, "remote": 1, "relay": 2}[connection_kind(conn)]
    return (kind_rank, int(conn.ipv6), int(conn.protocol != "https"))


class PlexServerClient:
    """Talks to one server over one connection, with one access token.

    Redirects are never followed, so a server can't bounce requests to other hosts.
    """

    def __init__(
        self, settings: Settings, http: httpx.AsyncClient, base_uri: str, token: str
    ) -> None:
        self._settings = settings
        self._http = http
        self._base = base_uri.rstrip("/")
        self._token = token

    async def _request(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        request_timeout: httpx.Timeout = API_TIMEOUT,
        accept_json: bool = True,
        method: str = "GET",
        content: bytes | None = None,
        player: str | None = None,
    ) -> httpx.Response:
        headers = self._headers(player)
        if not accept_json:
            headers["Accept"] = "image/*"
        resp = await self._http.request(
            method,
            f"{self._base}{path}",
            params=params,
            headers=headers,
            content=content,
            timeout=request_timeout,
            follow_redirects=False,
        )
        if resp.status_code == 401:
            raise PlexAuthError("server rejected the token", 401)
        if resp.is_error or resp.is_redirect:
            raise PlexError(f"server returned HTTP {resp.status_code}", resp.status_code)
        return resp

    def _headers(self, player: str | None = None) -> dict[str, str]:
        """Plex's headers; for the player, its own client identity (one per browser), so Plex
        sees each as a player of its own: its plays, its Now Playing, its direct play."""
        headers = plex_headers(self._settings, self._token)
        if player:
            headers["X-Plex-Client-Identifier"] = (
                f"{self._settings.plex_client_identifier}-{player}"
            )
            headers["X-Plex-Device-Name"] = f"{self._settings.plex_product} player"
            headers["X-Plex-Device"] = "Browser"
        return headers

    async def _get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        request_timeout: httpx.Timeout = API_TIMEOUT,
        player: str | None = None,
    ) -> Any:
        resp = await self._request(
            path, params=params, request_timeout=request_timeout, player=player
        )
        try:
            return resp.json()
        except ValueError as exc:
            raise PlexError("server returned invalid JSON") from exc

    async def identity(self, *, request_timeout: httpx.Timeout = API_TIMEOUT) -> str:
        data = await self._get("/identity", request_timeout=request_timeout)
        machine_id = data.get("MediaContainer", {}).get("machineIdentifier")
        if not isinstance(machine_id, str):
            raise PlexError("server identity response had no machineIdentifier")
        return machine_id

    async def library_sections(self) -> list[LibrarySection]:
        data = await self._get("/library/sections")
        dirs = data.get("MediaContainer", {}).get("Directory", [])
        return [LibrarySection.model_validate(d) for d in dirs]

    async def music_sections(self) -> list[LibrarySection]:
        return [s for s in await self.library_sections() if s.type == "artist"]

    async def list_items(
        self,
        section_key: str,
        plex_type: int,
        *,
        start: int,
        size: int,
        filters: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """One page of a library listing. Returns (items, total matching items).

        `filters` uses Plex's syntax, e.g. {"updatedAt>>": 1700000000} for "updated after".
        Sorted by addedAt so new items can't shift earlier pages during a sync.
        """
        params: dict[str, Any] = {
            "type": plex_type,
            "includeGuids": 1,
            "sort": "addedAt:asc",
            "X-Plex-Container-Start": start,
            "X-Plex-Container-Size": size,
            **(filters or {}),
        }
        data = await self._get(f"/library/sections/{section_key}/all", params=params)
        mc = data.get("MediaContainer", {})
        items = mc.get("Metadata", [])
        total = int(mc.get("totalSize", mc.get("size", len(items))))
        return items, total

    async def history(
        self, section_key: str, *, start: int, size: int, viewed_since: int | None
    ) -> tuple[list[dict[str, Any]], int]:
        """One page of a music library's play history, oldest first.

        Plex ignores `type=` here, so plays are selected by library section. With
        `viewed_since`, only plays from that time on (inclusive) are returned. The token
        owner's account decides whose plays are visible: the server owner sees everyone's.
        """
        params: dict[str, Any] = {
            "librarySectionID": section_key,
            "sort": "viewedAt:asc",
            "X-Plex-Container-Start": start,
            "X-Plex-Container-Size": size,
        }
        if viewed_since is not None:
            params["viewedAt>"] = viewed_since
        data = await self._get("/status/sessions/history/all", params=params)
        mc = data.get("MediaContainer", {})
        items = mc.get("Metadata", [])
        total = int(mc.get("totalSize", mc.get("size", len(items))))
        return items, total

    async def metadata(self, rating_keys: list[int]) -> list[dict[str, Any]]:
        """Full metadata (incl. Genre/Mood/Style/Similar) for several items in one request."""
        if not rating_keys:
            return []
        keys = ",".join(str(k) for k in rating_keys)
        data = await self._get(f"/library/metadata/{keys}", params={"includeGuids": 1})
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def collections(self, section_key: str) -> list[dict[str, Any]]:
        """A library section's collections (Plex's own: of albums, artists or tracks)."""
        data = await self._get(f"/library/sections/{section_key}/collections")
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def collection(
        self, rating_key: int
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """A collection (None: not found) and what's in it."""
        about = await self.metadata([rating_key])
        data = await self._get(f"/library/collections/{rating_key}/children")
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return (about[0] if about else None), items

    async def sessions(self) -> list[dict[str, Any]]:
        """What's playing now (all accounts on the owner's token, else the user's own)."""
        data = await self._get("/status/sessions")
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def posters(self, rating_key: int) -> list[dict[str, Any]]:
        """The posters Plex offers for an item (agent images and uploads)."""
        data = await self._get(f"/library/metadata/{rating_key}/posters")
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def upload_poster(self, rating_key: int, image: bytes) -> None:
        """Upload an image as the item's poster; Plex selects it."""
        await self._request(
            f"/library/metadata/{rating_key}/posters",
            method="POST",
            content=image,
            request_timeout=httpx.Timeout(60.0, connect=10.0),
        )

    async def select_poster(self, rating_key: int, poster: str) -> None:
        """Select one of the item's posters again (its ratingKey from `posters`)."""
        await self._request(
            f"/library/metadata/{rating_key}/poster", params={"url": poster}, method="PUT"
        )

    async def rate(self, rating_key: int, rating: float | None) -> None:
        """Set the token owner's rating (0-10, half stars = 1), or clear it with None."""
        await self._request(
            "/:/rate",
            params={
                "key": rating_key,
                "identifier": "com.plexapp.plugins.library",
                "rating": -1 if rating is None else rating,
            },
            method="PUT",
        )

    async def photo(self, path: str, size: int) -> tuple[bytes, str]:
        """A resized image from Plex's photo transcoder. Returns (bytes, content type)."""
        resp = await self._request(
            "/photo/:/transcode",
            params={
                "url": path,
                "width": size,
                "height": size,
                "minSize": 1,
                "upscale": 1,
            },
            accept_json=False,
        )
        content_type = resp.headers.get("content-type", "image/jpeg").split(";")[0]
        if not content_type.startswith("image/"):
            raise PlexError("photo transcoder returned a non-image response")
        return resp.content, content_type

    async def image(self, path: str, max_bytes: int = 40 * 1024 * 1024) -> bytes:
        """An image as Plex has it (full size, e.g. an album's cover), not transcoded."""
        resp = await self._request(
            path, accept_json=False, request_timeout=httpx.Timeout(60.0, connect=5.0)
        )
        if len(resp.content) > max_bytes:
            raise PlexError("the image is too large")
        return resp.content

    async def image_size(self, path: str, max_bytes: int = 4 * 1024 * 1024) -> tuple[int, int]:
        """An image's width and height, read from the start of the file (a cover's header
        is in its first few kilobytes), without downloading all of it."""
        headers = plex_headers(self._settings, self._token)
        headers["Accept"] = "image/*"
        parser = ImageFile.Parser()
        read = 0
        async with self._http.stream(
            "GET",
            f"{self._base}{path}",
            headers=headers,
            timeout=API_TIMEOUT,
            follow_redirects=False,
        ) as resp:
            if resp.status_code == 401:
                raise PlexAuthError("server rejected the token", 401)
            if resp.is_error or resp.is_redirect:
                raise PlexError(f"server returned HTTP {resp.status_code}", resp.status_code)
            async for chunk in resp.aiter_bytes():
                try:
                    parser.feed(chunk)
                except Exception as exc:  # Pillow raises many kinds for broken images
                    raise PlexError("not an image Plekstender can read") from exc
                if parser.image is not None:
                    return parser.image.size
                read += len(chunk)
                if read > max_bytes:
                    break
        raise PlexError("not an image Plekstender can read")

    async def refresh_folder(self, section_key: str, path: str | None) -> None:
        """Ask Plex to rescan one folder of a library (after its files' tags changed), or
        the whole library section without a path."""
        await self._request(
            f"/library/sections/{section_key}/refresh",
            params={"path": path} if path else None,
        )

    # --- media files -----------------------------------------------------------------

    def stream_part(
        self, part_key: str, *, byte_range: str | None = None, player: str | None = None
    ) -> Any:
        """The file behind a track's media part, as a streaming response (an async context
        manager). For a preview it's no Plex playback: no session, no play. For the player
        (`player`), it's that player's stream, and `byte_range` (a Range header) seeks."""
        if not PART_KEY.match(part_key) or ".." in part_key:
            raise PlexError("not a media part path")
        headers = self._headers(player)
        headers["Accept"] = "*/*"  # (asked for as JSON, Plex answers 503)
        headers["Accept-Encoding"] = "identity"
        if byte_range:
            headers["Range"] = byte_range
        return self._http.stream(
            "GET",
            f"{self._base}{part_key}",
            headers=headers,
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=False,
        )

    # --- playlists (always under the token owner's account) ---------------------------

    def library_uri(self, machine_id: str, rating_keys: list[int]) -> str:
        keys = ",".join(str(k) for k in rating_keys)
        return f"server://{machine_id}/com.plexapp.plugins.library/library/metadata/{keys}"

    async def create_playlist(self, title: str, machine_id: str, rating_keys: list[int]) -> int:
        """A new (regular, not smart) audio playlist holding `rating_keys`. Returns its key."""
        resp = await self._request(
            "/playlists",
            method="POST",
            params={
                "type": "audio",
                "title": title,
                "smart": 0,
                "uri": self.library_uri(machine_id, rating_keys),
            },
        )
        try:
            items = resp.json().get("MediaContainer", {}).get("Metadata", [])
            return int(items[0]["ratingKey"])
        except (ValueError, LookupError, TypeError) as exc:
            raise PlexError("Plex didn't return the new playlist") from exc

    async def add_to_playlist(self, key: int, machine_id: str, rating_keys: list[int]) -> None:
        await self._request(
            f"/playlists/{key}/items",
            method="PUT",
            params={"uri": self.library_uri(machine_id, rating_keys)},
        )

    async def audio_playlists(self) -> list[dict[str, Any]]:
        """The token owner's audio playlists (regular and smart)."""
        data = await self._get("/playlists", params={"playlistType": "audio"})
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def playlist_rating_keys(self, key: int) -> list[int]:
        data = await self._get(f"/playlists/{key}/items")
        items = data.get("MediaContainer", {}).get("Metadata", [])
        return [int(i["ratingKey"]) for i in items if "ratingKey" in i]

    async def playlist_item_ids(self, key: int) -> list[int]:
        """The playlistItemIDs of a playlist's entries (404 when it's been deleted)."""
        data = await self._get(f"/playlists/{key}/items")
        items = data.get("MediaContainer", {}).get("Metadata", [])
        return [int(i["playlistItemID"]) for i in items if "playlistItemID" in i]

    async def clear_playlist(self, key: int) -> None:
        """Empty a playlist, keeping it (and its key, cover and place in people's apps)."""
        try:
            await self._request(f"/playlists/{key}/items", method="DELETE")
        except PlexAuthError:
            raise
        except PlexError as exc:
            if exc.status == 404:
                raise
            # Older servers: one entry at a time.
            for item_id in await self.playlist_item_ids(key):
                await self._request(f"/playlists/{key}/items/{item_id}", method="DELETE")

    async def rename_playlist(self, key: int, title: str, summary: str | None) -> None:
        await self._request(
            f"/playlists/{key}", method="PUT", params={"title": title, "summary": summary or ""}
        )

    async def delete_playlist(self, key: int) -> None:
        await self._request(f"/playlists/{key}", method="DELETE")

    # --- play queues (the player's; Plex keeps them, as it does for Plexamp) ----------

    async def create_play_queue(
        self, uri: str, *, shuffle: bool = False, start_key: int | None = None, player: str
    ) -> dict[str, Any]:
        """A new play queue from `uri` (songs, an album, a playlist, a station), with each
        song's loudness ramps (for the fades), as Plexamp asks for one."""
        params: dict[str, Any] = {
            "type": "audio",
            "uri": uri,
            "shuffle": int(shuffle),
            "repeat": 0,
            "includeChapters": 0,
            "includeLoudnessRamps": 1,
        }
        if start_key is not None:
            params["key"] = f"/library/metadata/{start_key}"
        resp = await self._request("/playQueues", params=params, method="POST", player=player)
        return _container(resp)

    async def play_queue(
        self, queue_id: int, *, center: int | None = None, window: int = 30, player: str
    ) -> dict[str, Any]:
        """Part of a play queue: `window` songs either side of item `center` (or of the
        selected one)."""
        params: dict[str, Any] = {"window": window, "includeLoudnessRamps": 1}
        if center is not None:
            params["center"] = center
        resp = await self._request(f"/playQueues/{queue_id}", params=params, player=player)
        return _container(resp)

    async def play_queue_add(
        self, queue_id: int, uri: str, *, after: int | None = None, player: str
    ) -> dict[str, Any]:
        """Put `uri`'s songs into a play queue: after item `after`, or at the end."""
        params: dict[str, Any] = {"uri": uri}
        if after is not None:
            params["after"] = after
        resp = await self._request(
            f"/playQueues/{queue_id}", params=params, method="PUT", player=player
        )
        return _container(resp)

    async def play_queue_move(
        self, queue_id: int, item_id: int, *, after: int | None, player: str
    ) -> dict[str, Any]:
        """Move an item after another (or, with `after` None, to the start)."""
        params = {"after": after} if after is not None else {}
        resp = await self._request(
            f"/playQueues/{queue_id}/items/{item_id}/move",
            params=params,
            method="PUT",
            player=player,
        )
        return _container(resp)

    async def hubs(self, section_key: str) -> list[dict[str, Any]]:
        """The library's home hubs (recently played, recently added, …), as Plexamp asks."""
        data = await self._get(f"/hubs/sections/{section_key}", params={"count": 12})
        hubs: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Hub", [])
        return hubs

    async def mixes(self, section_key: str) -> list[dict[str, Any]]:
        """The library's own mixes ("Mixes for you"), from its mix hubs, asked for as Plexamp
        asks (includeMyMixes): whatever Plex sends in them, items or folders."""
        data = await self._get(
            f"/hubs/sections/{section_key}", params={"count": 12, "includeMyMixes": 1}
        )
        out: list[dict[str, Any]] = []
        for hub in data.get("MediaContainer", {}).get("Hub", []):
            if "mix" not in str(hub.get("hubIdentifier", "")).lower():
                continue
            out += hub.get("Metadata", []) + hub.get("Directory", [])
        return out

    async def items_of(self, key: str) -> list[dict[str, Any]]:
        """What a path of Plex's lists (a mix's tracks, say)."""
        data = await self._get(key)
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def stations(self, section_key: str) -> list[dict[str, Any]]:
        """The library's radio stations (Library Radio, Deep Cuts, Time Travel, …), from the
        station hub, as Plex Web and Plexamp ask for them."""
        data = await self._get(
            f"/hubs/sections/{section_key}",
            params={"count": 12, "includeStations": 1, "includeStationDirectories": 1},
        )
        out: list[dict[str, Any]] = []
        for hub in data.get("MediaContainer", {}).get("Hub", []):
            if not str(hub.get("hubIdentifier", "")).startswith("music.stations"):
                continue
            out += hub.get("Metadata", [])
        return out

    async def item_station(self, rating_key: int) -> str | None:
        """An artist's, an album's or a song's radio, as Plexamp starts it (its key, without
        the query). An artist's is the station Plex keeps for it (asked for with the item); an
        album's or a song's is the library's station 3 started from it, with a new id (as
        Plexamp does, in every library seen)."""
        data = await self._get(f"/library/metadata/{rating_key}", params={"includeStations": 1})
        meta = (data.get("MediaContainer", {}).get("Metadata") or [{}])[0]
        if meta.get("type") in {"album", "track"} and meta.get("librarySectionID") is not None:
            section = int(meta["librarySectionID"])
            return f"/library/sections/{section}/stations/3/{rating_key}/{uuid.uuid4()}"
        prefix = f"/library/metadata/{rating_key}/station/"

        def find(node: Any) -> str | None:
            if isinstance(node, dict):
                key = node.get("key")
                if isinstance(key, str) and key.startswith(prefix):
                    return key.split("?", 1)[0]
                for value in node.values():
                    if (hit := find(value)) is not None:
                        return hit
            elif isinstance(node, list):
                for value in node:
                    if (hit := find(value)) is not None:
                        return hit
            return None

        return find(data.get("MediaContainer", {}))

    async def levels(self, rating_key: int, points: int = 128) -> list[float] | None:
        """A song's loudness along it (dB, `points` of them), from Plex's analysis of its audio
        stream (what Plexamp draws its progress curve with), or None when it has none."""
        data = await self._get(f"/library/metadata/{rating_key}")
        audio = [
            st
            for m in (data.get("MediaContainer", {}).get("Metadata") or [{}])[0].get("Media", [])
            for p in m.get("Part", [])
            for st in p.get("Stream", [])
            if st.get("streamType") == 2 and st.get("id") is not None
        ]
        if not audio:
            return None
        try:
            found = await self._get(
                f"/library/streams/{int(audio[0]['id'])}/levels", params={"subsample": points}
            )
        except PlexError as exc:
            if exc.status == 404:  # (not analysed)
                return None
            raise
        values = [
            float(level["v"])
            for level in found.get("MediaContainer", {}).get("Level", [])
            if isinstance(level.get("v"), (int, float, str))
        ]
        return values or None

    async def lyrics(self, rating_key: int) -> str | None:
        """A song's lyrics file (LRC or text), from its lyrics stream, or None."""
        data = await self._get(f"/library/metadata/{rating_key}")
        streams = [
            st
            for m in (data.get("MediaContainer", {}).get("Metadata") or [{}])[0].get("Media", [])
            for p in m.get("Part", [])
            for st in p.get("Stream", [])
            if st.get("streamType") == 4 and str(st.get("key", "")).startswith("/library/streams/")
        ]
        if not streams:
            return None
        # A timed file (LRC) before plain text.
        streams.sort(key=lambda st: 0 if str(st.get("codec", "")).lower() == "lrc" else 1)
        headers = self._headers()
        headers["Accept"] = "*/*"
        resp = await self._http.get(
            f"{self._base}{streams[0]['key']}",
            headers=headers,
            timeout=API_TIMEOUT,
            follow_redirects=False,
        )
        if resp.is_error:
            raise PlexError(f"server returned HTTP {resp.status_code}", resp.status_code)
        return resp.content.decode("utf-8", errors="replace")

    async def play_queue_shuffle(self, queue_id: int, on: bool, *, player: str) -> dict[str, Any]:
        """Shuffle what's after the playing song (or put the queue back in its order)."""
        resp = await self._request(
            f"/playQueues/{queue_id}/{'shuffle' if on else 'unshuffle'}",
            method="PUT",
            player=player,
        )
        return _container(resp)

    async def play_queue_remove(self, queue_id: int, item_id: int, *, player: str) -> None:
        await self._request(
            f"/playQueues/{queue_id}/items/{item_id}", method="DELETE", player=player
        )

    async def timeline(self, params: dict[str, Any], *, player: str) -> None:
        """Tell Plex what the player is doing (playing, paused, stopped, and where): as
        Plexamp does, so Plex shows it in Now Playing and counts the play."""
        await self._request("/:/timeline", params=params, player=player)

    async def sonic_path(self, section_key: str, start: int, end: int) -> list[dict[str, Any]]:
        """The songs that lead sonically from one song to another (in order, the two ends
        included where Plex includes them), as Plexamp's DJs ask for them (needs Plex Pass
        sonic analysis; otherwise empty or 404)."""
        data = await self._get(
            f"/library/sections/{section_key}/computePath",
            params={
                "startID": start,
                "endID": end,
                "excludeElements": "Media,Genre,Mood,Style",
            },
        )
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items

    async def nearest(
        self, rating_key: int, limit: int = 30, max_distance: float = 0.25
    ) -> list[dict[str, Any]]:
        """Sonically similar items, the nearest first, none further than `max_distance` (needs
        Plex Pass sonic analysis; otherwise empty or 404)."""
        data = await self._get(
            f"/library/metadata/{rating_key}/nearest",
            params={"limit": limit, "maxDistance": max_distance},
        )
        items: list[dict[str, Any]] = data.get("MediaContainer", {}).get("Metadata", [])
        return items


def _container(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError as exc:
        raise PlexError("server returned invalid JSON") from exc
    container: dict[str, Any] = data.get("MediaContainer", {}) if isinstance(data, dict) else {}
    return container


class ProbeResult(BaseModel):
    uri: str
    kind: str
    ok: bool
    error: str | None = Field(default=None)


async def choose_connection(
    settings: Settings, http: httpx.AsyncClient, resource: Resource
) -> tuple[ChosenConnection | None, list[ProbeResult]]:
    """Probe all of a server's connections concurrently and pick the best working one.

    A connection only counts if `/identity` answers with the expected machine identifier,
    which also stops plex.tv-advertised addresses from pointing us at unrelated hosts.
    """
    if not resource.access_token:
        return None, []
    token = resource.access_token
    conns = sorted(resource.connections, key=connection_priority)

    async def probe(conn: Connection) -> ProbeResult:
        client = PlexServerClient(settings, http, conn.uri, token)
        kind = connection_kind(conn)
        try:
            machine_id = await client.identity(request_timeout=PROBE_TIMEOUT)
        except (httpx.HTTPError, PlexError) as exc:
            return ProbeResult(uri=conn.uri, kind=kind, ok=False, error=type(exc).__name__)
        if machine_id != resource.client_identifier:
            return ProbeResult(uri=conn.uri, kind=kind, ok=False, error="identity mismatch")
        return ProbeResult(uri=conn.uri, kind=kind, ok=True)

    results = await asyncio.gather(*(probe(c) for c in conns))
    for result in results:  # already in priority order
        if result.ok:
            return ChosenConnection(uri=result.uri, kind=result.kind), list(results)
    log.info("no reachable connection for server %s", resource.client_identifier)
    return None, list(results)


def client_for(
    settings: Settings,
    http: httpx.AsyncClient,
    us: UserServer,
    cipher: TokenCipher | None = None,
) -> PlexServerClient:
    """A client for a person's connection to a Plex server, with their own token. Raises
    DecryptionError if the token can't be read (APP_SECRET_KEY changed): the server has to
    be connected again. For a library of Plekstender's own there's no Plex to talk to: what
    stands in for it (plekstender.own_client)."""
    if us.connection_kind == "own":
        from plekstender.own_client import OwnClient

        return OwnClient(settings, http, us.server_id, us.user_id)
    token = (cipher or token_cipher(settings)).decrypt(
        us.access_token_enc, purpose="user_server.access_token"
    )
    return PlexServerClient(settings, http, us.connection_uri, token)
