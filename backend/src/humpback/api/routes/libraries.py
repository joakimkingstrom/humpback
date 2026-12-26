"""Connect Plex servers and choose music libraries."""

from __future__ import annotations

import datetime as dt
import logging
from typing import Literal, cast
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select

from humpback import own_library
from humpback.api.deps import CipherDep, DbDep, HttpDep, PlexTvDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.schemas import (
    AvailableServerOut,
    ConnectServerIn,
    ConnectServerOut,
    LibraryOut,
    LibrarySharedIn,
    ProbeOut,
    SectionOut,
    SelectSectionsIn,
)
from humpback.db.models import Library, LibraryConnection, SyncRun, User, UserItemState
from humpback.errors import LibraryError
from humpback.federation import shared as shared_libraries
from humpback.library_client import LibraryClient
from humpback.plex.server import (
    READ_ONLY,
    AnyClient,
    PlexClient,
    choose_connection,
    client_for,
    plex_only,
)
from humpback.plex.tv import PlexAuthError
from humpback.security.crypto import DecryptionError, TokenCipher
from humpback.worker import enqueue_sync

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/libraries", tags=["servers"])


def library_out(conn: LibraryConnection) -> LibraryOut:
    return LibraryOut(
        id=conn.library_id,
        machine_identifier=conn.server.machine_identifier,
        name=conn.server.name,
        is_owner=conn.is_owner,
        approved=conn.server.approved,
        connection_kind=conn.connection_kind,
        kind=conn.server.kind,
        music_section_keys=conn.music_section_keys,
        last_connected_at=conn.last_connected_at,
        shared=cast('Literal["none", "all", "mine"]', shared_libraries.view(conn)),
        shared_friend=conn.shared_peer_id if shared_libraries.view(conn) == "all" else None,
        my_library_made=conn.my_library_made,
        my_library_on=conn.my_library_on,
    )


def user_plex_token(user: User, cipher: TokenCipher) -> str:
    if not user.plex_token_enc:  # an account of Humpback's own: no plex.tv behind it
        raise HTTPException(status.HTTP_409_CONFLICT, "Sign in with Plex to see your Plex servers")
    try:
        return cipher.decrypt(user.plex_token_enc, purpose="user.plex_token")
    except DecryptionError as exc:
        # APP_SECRET_KEY changed: stored tokens can't be read, the user must sign in again.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again") from exc


async def get_connection(db: DbDep, user: User, library_id: int) -> LibraryConnection:
    """The person's connection to a library, by the library's id (the number in the API's
    addresses): 404 when they have none."""
    conn = await db.scalar(
        select(LibraryConnection).where(
            LibraryConnection.library_id == library_id, LibraryConnection.user_id == user.id
        )
    )
    if conn is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Server not found")
    return conn


def connection_client(
    conn: LibraryConnection, cipher: TokenCipher, settings: SettingsDep, http: httpx.AsyncClient
) -> AnyClient:
    try:
        return client_for(settings, http, conn, cipher)
    except DecryptionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Reconnect this server") from exc


NOT_PLAYED = "A Plex library isn't played from here: bring it over to a music folder first"


def playing_client(
    conn: LibraryConnection, cipher: TokenCipher, settings: SettingsDep, http: httpx.AsyncClient
) -> LibraryClient:
    """The client of a library that plays (its files, its queues, its plays): one of
    Humpback's own. A Plex library is only there to be brought over."""
    client = connection_client(conn, cipher, settings, http)
    if not isinstance(client, LibraryClient):
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_PLAYED)
    return client


def writing_client(
    conn: LibraryConnection, cipher: TokenCipher, settings: SettingsDep, http: httpx.AsyncClient
) -> LibraryClient:
    """The client of a library things are changed in (ratings, playlists, pictures): one of
    Humpback's own. Nothing is written to Plex."""
    client = connection_client(conn, cipher, settings, http)
    if not isinstance(client, LibraryClient):
        raise HTTPException(status.HTTP_409_CONFLICT, READ_ONLY)
    return client


@router.get("", response_model=list[LibraryOut])
async def list_libraries(db: DbDep, user: UserDep) -> list[LibraryOut]:
    """The servers the person is connected to. A library of Humpback's own is everyone's:
    someone who came after its last scan is connected to it here."""
    own = await own_library.find(db)
    if own is not None and await own_library.connected(db, own.id, user.id) is False:
        await own_library.connect(db, own, user)
        await db.commit()
    rows = await db.scalars(
        select(LibraryConnection)
        .where(LibraryConnection.user_id == user.id)
        .order_by(LibraryConnection.id)
    )
    return [library_out(conn) for conn in rows]


@router.get("/available", response_model=list[AvailableServerOut])
async def available_servers(
    db: DbDep, user: UserDep, plex: PlexTvDep, cipher: CipherDep
) -> list[AvailableServerOut]:
    if not user.plex_token_enc:  # an account of Humpback's own: no Plex servers to offer
        return []
    try:
        resources = await plex.get_servers(user_plex_token(user, cipher))
    except PlexAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again") from exc
    except (httpx.HTTPError, LibraryError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc

    servers = {s.machine_identifier: s for s in await db.scalars(select(Library))}
    connected = set(
        await db.scalars(
            select(Library.machine_identifier)
            .join(LibraryConnection)
            .where(LibraryConnection.user_id == user.id)
        )
    )
    out = []
    for r in resources:
        known = servers.get(r.client_identifier)
        out.append(
            AvailableServerOut(
                machine_identifier=r.client_identifier,
                name=r.name,
                owned=r.owned,
                online=r.presence,
                version=r.product_version,
                connected=r.client_identifier in connected,
                allowed=_may_connect(user, known),
            )
        )
    return out


def _may_connect(user: User, server: Library | None) -> bool:
    return user.is_admin or (server is not None and server.approved)


@router.post(
    "",
    response_model=ConnectServerOut,
    dependencies=[rate_limit("server-connect", 20, 60)],
)
async def connect_server(
    body: ConnectServerIn,
    db: DbDep,
    user: UserDep,
    plex: PlexTvDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> ConnectServerOut:
    """Connect (or re-connect, e.g. after an IP change) one of the user's Plex servers."""
    try:
        resources = await plex.get_servers(user_plex_token(user, cipher))
    except PlexAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again") from exc
    except (httpx.HTTPError, LibraryError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc
    resource = next((r for r in resources if r.client_identifier == body.machine_identifier), None)
    if resource is None or not resource.access_token:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That server isn't on your Plex account")

    server = await db.scalar(
        select(Library).where(Library.machine_identifier == resource.client_identifier)
    )
    if not _may_connect(user, server):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This server hasn't been approved")

    chosen, probes = await choose_connection(settings, http, resource)
    probe_out = [
        ProbeOut(uri_host=urlsplit(p.uri).hostname or "", kind=p.kind, ok=p.ok, error=p.error)
        for p in probes
    ]
    if chosen is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Humpback couldn't reach this server on any of its addresses.",
        )

    if server is None:
        server = Library(machine_identifier=resource.client_identifier, name=resource.name)
        db.add(server)
    server.name = resource.name
    if resource.public_address and resource.owned:
        server.public_address = resource.public_address[:64]
    # An admin connecting a server they own approves it for their users automatically.
    if user.is_admin and resource.owned:
        server.approved = True
    await db.flush()

    conn = await db.scalar(
        select(LibraryConnection).where(
            LibraryConnection.user_id == user.id, LibraryConnection.library_id == server.id
        )
    )
    if conn is None:
        conn = LibraryConnection(user_id=user.id, library_id=server.id, music_section_keys=[])
        db.add(conn)
    conn.server = server
    conn.access_token_enc = cipher.encrypt(
        resource.access_token, purpose="user_server.access_token"
    )
    conn.is_owner = resource.owned
    conn.connection_uri = chosen.uri
    conn.connection_kind = chosen.kind
    conn.last_connected_at = dt.datetime.now(dt.UTC)

    if not conn.music_section_keys:
        client = PlexClient(settings, http, chosen.uri, resource.access_token)
        try:
            sections = await plex_only(client).music_sections()
        except httpx.HTTPError, LibraryError:
            sections = []
        if len(sections) == 1:
            conn.music_section_keys = [sections[0].key]

    await db.commit()
    log.info("user %s connected server %s via %s", user.id, server.id, chosen.kind)
    if conn.music_section_keys and not await _has_synced(db, conn):
        await enqueue_sync(db, conn, "full", "setup")
    return ConnectServerOut(server=library_out(conn), probes=probe_out)


async def _has_synced(db: DbDep, conn: LibraryConnection) -> bool:
    return (
        await db.scalar(select(SyncRun.id).where(SyncRun.connection_id == conn.id).limit(1))
    ) is not None


@router.get("/{library_id}/sections", response_model=list[SectionOut])
async def list_sections(
    library_id: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> list[SectionOut]:
    conn = await get_connection(db, user, library_id)
    if conn.server.kind == own_library.KIND:  # (one library, always chosen)
        return [SectionOut(key=own_library.SECTION, title=conn.server.name, selected=True)]
    client = connection_client(conn, cipher, settings, http)
    try:
        sections = await plex_only(client).music_sections()
    except PlexAuthError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Reconnect this server") from exc
    except (httpx.HTTPError, LibraryError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    selected = set(conn.music_section_keys)
    return [SectionOut(key=s.key, title=s.title, selected=s.key in selected) for s in sections]


@router.put("/{library_id}/sections", response_model=LibraryOut)
async def select_sections(
    library_id: int,
    body: SelectSectionsIn,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> LibraryOut:
    conn = await get_connection(db, user, library_id)
    if conn.server.kind == own_library.KIND:
        return library_out(conn)
    client = connection_client(conn, cipher, settings, http)
    try:
        valid = {s.key for s in await plex_only(client).music_sections()}
    except (httpx.HTTPError, LibraryError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    unknown = set(body.keys) - valid
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown music library")
    previous = set(conn.music_section_keys)
    conn.music_section_keys = sorted(set(body.keys), key=body.keys.index)
    await db.commit()
    if conn.music_section_keys and set(conn.music_section_keys) != previous:
        # New libraries need a full sync before they show up.
        await enqueue_sync(db, conn, "full", "setup")
    return library_out(conn)


@router.put("/{library_id}/shared", response_model=LibraryOut)
async def show_shared(
    library_id: int, body: LibrarySharedIn, db: DbDep, user: UserDep
) -> LibraryOut:
    """Everything (your own music and the libraries shared with you, as one library), only
    your own, or one friend's on its own: the library's "Everything / Only mine / …". Nothing
    is given up: the shared libraries stay yours to switch back to. My library is switched
    from (`PUT …/my-library/on` switches to it)."""
    conn = await get_connection(db, user, library_id)
    # (Someone nothing is shared with goes from My library to the server's this way too.)
    was_mine, conn.my_library_on = conn.my_library_on, False
    try:
        if not await shared_libraries.show(db, conn, body.shown, body.friend) and not was_mine:
            raise HTTPException(status.HTTP_409_CONFLICT, "No library is shared with you.")
    except shared_libraries.NotYours as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    await db.commit()
    return library_out(conn)


@router.delete("/{library_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_server(library_id: int, db: DbDep, user: UserDep) -> None:
    conn = await get_connection(db, user, library_id)
    if conn.server.kind == own_library.KIND:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Humpback's own library is everyone's: it stays"
        )
    # Personal state is keyed by server, not connection: remove it explicitly.
    await db.execute(
        delete(UserItemState).where(
            UserItemState.user_id == user.id, UserItemState.library_id == conn.library_id
        )
    )
    await db.delete(conn)
    await db.commit()
