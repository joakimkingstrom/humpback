"""Instance administration: access mode, approved servers, users."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from humpback import (
    acoustid,
    cover_songs,
    musicbrainz,
    popularity_lastfm,
    profile_pictures,
    tidal,
    unsplash,
)
from humpback.api.deps import AdminDep, CipherDep, DbDep, HttpDep, SettingsDep
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    AboutSourcesSettings,
    AcoustIdKeyIn,
    AcoustIdKeyOut,
    AdminLibraryIn,
    AdminLibraryOut,
    AdminUserIn,
    AdminUserOut,
    CatalogueFont,
    CataloguePage,
    CoverSongsIn,
    CoverSongsOut,
    CoverSourcesSettings,
    DataThistleOut,
    DataThistleTokensIn,
    FanartKeyIn,
    FanartKeyOut,
    FontGroup,
    FontGroupName,
    FontIn,
    InviteIn,
    InviteOut,
    JamBaseKeyIn,
    JamBaseKeyOut,
    LastFmKeyIn,
    LastFmKeyOut,
    LastFmPopularityIn,
    MusicBrainzContactIn,
    MusicBrainzContactOut,
    PopularityPreviewItem,
    PopularityTokenIn,
    ServiceEnabledIn,
    ServiceOut,
    ServiceUseOut,
    SetlistFmKeyIn,
    SetlistFmKeyOut,
    SpotifyAppIn,
    SpotifyAppOut,
    TailscaleIn,
    TailscaleOut,
    TicketmasterKeyIn,
    TicketmasterKeyOut,
    TidalIn,
    TidalOut,
    UnsplashKeyIn,
)
from humpback.artwork.catalogue import catalogue, find
from humpback.artwork.sources import SourceError, fanart_logos
from humpback.artwork.text import FontError, check_font
from humpback.auth import identities, invites
from humpback.db.instance import (
    OPEN_COVER_SOURCES,
    SERVICES,
    CoverSongsSettings,
    DataThistleTokens,
    LastFmNumbers,
    LibrarySettings,
    get_acoustid_api_key,
    get_cover_songs,
    get_cover_sources_off,
    get_datathistle_tokens,
    get_datathistle_usage,
    get_fanart_api_key,
    get_fonts,
    get_jambase_api_key,
    get_jambase_usage,
    get_lastfm_api_key,
    get_lastfm_numbers,
    get_lastfm_shared_secret,
    get_library_settings,
    get_listenbrainz_token,
    get_musicbrainz_contact,
    get_services_off,
    get_setlistfm_api_key,
    get_spotify_app,
    get_tailscale_url,
    get_ticketmaster_api_key,
    get_ticketmaster_usage,
    get_tidal_client,
    get_unsplash_access_key,
    save_datathistle_quota,
    save_jambase_quota,
    services_configured,
    set_acoustid_api_key,
    set_cover_songs,
    set_cover_sources_off,
    set_datathistle_tokens,
    set_fanart_api_key,
    set_fonts,
    set_jambase_api_key,
    set_lastfm_api_key,
    set_lastfm_numbers,
    set_library_settings,
    set_listenbrainz_token,
    set_musicbrainz_contact,
    set_service_off,
    set_setlistfm_api_key,
    set_spotify_app,
    set_tailscale_url,
    set_ticketmaster_api_key,
    set_tidal_client,
    set_unsplash_access_key,
)
from humpback.db.models import Invite, Library, LibraryConnection, User, UserIdentity
from humpback.history import scrobblers
from humpback.history.lastfm import (
    INVALID_API_KEY,
    SUSPENDED_API_KEY,
    LastFmClient,
    LastFmError,
)
from humpback.history.listenbrainz import ListenBrainzClient, ScrobbleServiceError
from humpback.live import datathistle, jambase, ticketmaster
from humpback.origins import add as allow_origin
from humpback.sync.popularity import preview_artist_ranking
from humpback.worker import (
    enqueue_lastfm_popularity,
    enqueue_popularity_lookup,
    enqueue_popularity_recompute,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/libraries", response_model=list[AdminLibraryOut])
async def list_all_libraries(db: DbDep, _: AdminDep) -> list[AdminLibraryOut]:
    rows = await db.execute(
        select(Library, func.count(LibraryConnection.id))
        .outerjoin(LibraryConnection)
        .group_by(Library.id)
        .order_by(Library.name)
    )
    return [
        AdminLibraryOut(
            id=s.id,
            machine_identifier=s.machine_identifier,
            name=s.name,
            approved=s.approved,
            user_count=count,
        )
        for s, count in rows.all()
    ]


@router.put("/libraries/{library_id}", response_model=AdminLibraryOut)
async def update_library(
    library_id: int, body: AdminLibraryIn, db: DbDep, _: AdminDep
) -> AdminLibraryOut:
    server = await db.get(Library, library_id)
    if server is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Server not found")
    server.approved = body.approved
    await db.commit()
    count = await db.scalar(
        select(func.count(LibraryConnection.id)).where(LibraryConnection.library_id == server.id)
    )
    return AdminLibraryOut(
        id=server.id,
        machine_identifier=server.machine_identifier,
        name=server.name,
        approved=server.approved,
        user_count=count or 0,
    )


def _admin_user_out(u: User, server_count: int, openid: list[str]) -> AdminUserOut:
    return AdminUserOut(
        id=u.id,
        username=u.username,
        email=u.email,
        thumb_url=u.thumb_url,
        is_admin=u.is_admin,
        created_at=u.created_at,
        last_login_at=u.last_login_at,
        server_count=server_count,
        has_password=u.password_hash is not None,
        openid=openid,
    )


async def _openid_of(
    db: DbDep, settings: SettingsDep, cipher: CipherDep, user_ids: list[int]
) -> dict[int, list[str]]:
    """The OpenID providers each of these users has linked, by name."""
    names = await identities.naming(db, settings, cipher)
    found: dict[int, list[str]] = {}
    for user_id, issuer in await db.execute(
        select(UserIdentity.user_id, UserIdentity.issuer)
        .where(UserIdentity.user_id.in_(user_ids))
        .order_by(UserIdentity.id)
    ):
        if names.kind(issuer) == "oidc":
            name = names.name(issuer) or "OpenID"
            if name not in found.setdefault(user_id, []):
                found[user_id].append(name)
    return found


@router.get("/users", response_model=list[AdminUserOut])
async def list_users(
    db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> list[AdminUserOut]:
    rows = (
        await db.execute(
            select(User, func.count(LibraryConnection.id))
            .outerjoin(LibraryConnection)
            .group_by(User.id)
            .order_by(User.created_at)
        )
    ).all()
    openid = await _openid_of(db, settings, cipher, [u.id for u, _ in rows])
    return [_admin_user_out(u, count, openid.get(u.id, [])) for u, count in rows]


@router.put("/users/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: int,
    body: AdminUserIn,
    db: DbDep,
    settings: SettingsDep,
    cipher: CipherDep,
    admin: AdminDep,
) -> AdminUserOut:
    if user_id == admin.id and not body.is_admin:
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't remove your own admin role")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    user.is_admin = body.is_admin
    await db.commit()
    count = await db.scalar(
        select(func.count(LibraryConnection.id)).where(LibraryConnection.user_id == user.id)
    )
    openid = await _openid_of(db, settings, cipher, [user.id])
    return _admin_user_out(user, count or 0, openid.get(user.id, []))


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, db: DbDep, admin: AdminDep, settings: SettingsDep) -> None:
    """Removes the user and all their data and sessions. They can sign in again if allowed."""
    if user_id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't remove yourself")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    await db.delete(user)
    await db.commit()
    profile_pictures.remove(settings.data_dir, user_id)


# --- invite links ---------------------------------------------------------------------------


def _invite_out(invite: Invite, username: str | None, token: str | None = None) -> InviteOut:
    return InviteOut(
        id=invite.id,
        kind="reset" if invite.for_user_id else "account",
        note=invite.note,
        username=username,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        token=token,
    )


@router.get("/invites", response_model=list[InviteOut])
async def list_invites(db: DbDep, _: AdminDep) -> list[InviteOut]:
    """The links that can still be used (the links themselves can't be shown again)."""
    rows = await db.execute(
        select(Invite, User.username)
        .outerjoin(User, User.id == Invite.for_user_id)
        .where(Invite.used_at.is_(None), Invite.expires_at > dt.datetime.now(dt.UTC))
        .order_by(Invite.created_at.desc())
    )
    return [_invite_out(invite, username) for invite, username in rows.all()]


@router.post("/invites", response_model=InviteOut)
async def create_invite(body: InviteIn, db: DbDep, admin: AdminDep) -> InviteOut:
    """A link for a new account: good once, for a week. Shown now and never again."""
    invite, token = await invites.create(db, admin.id, note=body.note)
    await db.commit()
    await db.refresh(invite)
    return _invite_out(invite, None, token)


@router.post("/users/{user_id}/reset-link", response_model=InviteOut)
async def create_reset_link(user_id: int, db: DbDep, admin: AdminDep) -> InviteOut:
    """A link that sets this account's password: good once, for a day."""
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    invite, token = await invites.create(db, admin.id, for_user_id=user.id)
    await db.commit()
    await db.refresh(invite)
    return _invite_out(invite, user.username, token)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invite(invite_id: int, db: DbDep, _: AdminDep) -> None:
    invite = await db.get(Invite, invite_id)
    if invite is not None:
        await db.delete(invite)
        await db.commit()


# --- library settings ---------------------------------------------------------------------


@router.get("/library", response_model=LibrarySettings)
async def get_library(db: DbDep, _: AdminDep) -> LibrarySettings:
    return await get_library_settings(db)


@router.put("/library", response_model=LibrarySettings)
async def put_library(body: LibrarySettings, db: DbDep, _: AdminDep) -> LibrarySettings:
    before = await get_library_settings(db)
    await set_library_settings(db, body)
    await db.commit()
    if (before.album_top_n, before.artist_top_n) != (body.album_top_n, body.artist_top_n):
        # Re-scoring every server can take a few seconds; do it in the background.
        await enqueue_popularity_recompute()
    return body


@router.get("/library/preview", response_model=list[PopularityPreviewItem])
async def preview_popularity(
    db: DbDep,
    admin: AdminDep,
    library_id: int,
    artist_top_n: int = Query(ge=1, le=50),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[PopularityPreviewItem]:
    """Your top artists if artist popularity used `artist_top_n`, with their current rank."""
    conn = await get_connection(db, admin, library_id)
    rows = await preview_artist_ranking(
        db,
        user_id=admin.id,
        library_id=conn.library_id,
        sections=conn.music_section_keys,
        artist_top_n=artist_top_n,
        limit=limit,
    )
    return [PopularityPreviewItem(**row.__dict__) for row in rows]


@router.get("/lastfm", response_model=LastFmKeyOut)
async def get_lastfm(db: DbDep, _: AdminDep, settings: SettingsDep) -> LastFmKeyOut:
    key, source = await get_lastfm_api_key(db, settings, even_off=True)
    secret = await get_lastfm_shared_secret(db, settings, even_off=True)
    numbers = await get_lastfm_numbers(db)
    return LastFmKeyOut(
        configured=key is not None,
        source=source,
        scrobbling=bool(key and secret),
        popularity=numbers.on,
        popularity_refused=numbers.on and numbers.refused,
    )


@router.put("/lastfm/popularity", response_model=LastFmKeyOut)
async def put_lastfm_popularity(
    body: LastFmPopularityIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> LastFmKeyOut:
    """Ask Last.fm how many listen to the library's tracks (after checking that it lets the key
    read), or stop, which deletes the numbers it gave."""
    if body.enabled:
        key, _ = await get_lastfm_api_key(db, settings)
        if key is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add an API key first.")
        try:
            await popularity_lastfm.check(http, settings, key)
        except LastFmError as exc:
            code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
            raise HTTPException(code, str(exc)) from exc
    await set_lastfm_numbers(db, LastFmNumbers(on=body.enabled))
    await db.commit()
    await enqueue_lastfm_popularity()
    return await get_lastfm(db, admin, settings)


@router.put("/lastfm", response_model=LastFmKeyOut)
async def put_lastfm(
    body: LastFmKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> LastFmKeyOut:
    """Set (after checking them with Last.fm) or clear the instance's Last.fm API key and
    its shared secret. A secret on its own goes with the key that's set already.

    Since 1 December 2026 Last.fm lets only Last.fm Pro subscribers' keys read (imports), but
    any key scrobble: a key whose reads are refused is kept when its secret works (for
    scrobbling only), and the answer says imports won't work with it."""
    reads = True
    if body.api_key:
        try:
            await LastFmClient(http, body.api_key, settings.lastfm_api_url).check_key()
        except LastFmError as exc:
            refused = exc.code in (INVALID_API_KEY, SUSPENDED_API_KEY)
            if exc.transient or not (refused and body.shared_secret):
                code = status.HTTP_502_BAD_GATEWAY if exc.transient else status.HTTP_400_BAD_REQUEST
                raise HTTPException(code, str(exc)) from exc
            reads = False  # the secret's signed call below says whether the key is real
    key, source = await get_lastfm_api_key(db, settings, even_off=True)
    if body.shared_secret:
        api_key = body.api_key or key
        if not api_key:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add the API key first.")
        client = scrobblers.AudioscrobblerClient(
            http,
            settings.lastfm_api_url,
            api_key=api_key,
            api_secret=body.shared_secret,
            name="Last.fm",
        )
        try:
            await client.check()
        except ScrobbleServiceError as exc:
            refused = exc.status in (400, 401, 403)
            code = status.HTTP_400_BAD_REQUEST if refused else status.HTTP_502_BAD_GATEWAY
            raise HTTPException(code, str(exc)) from exc
    # A new key without a secret drops the old secret (it belonged to the old key); a
    # secret on its own keeps the key saved here.
    keep_key = body.api_key or (key if body.shared_secret and source == "settings" else None)
    await set_lastfm_api_key(db, settings, keep_key, body.shared_secret)
    await db.commit()
    if (await get_lastfm_numbers(db)).on:  # (a new key is put to use; without one they go)
        await enqueue_lastfm_popularity()
    saved = await get_lastfm(db, admin, settings)
    if not reads:
        saved.note = (
            "Saved for scrobbling. Last.fm won't let this key read scrobbles, so importing "
            "from Last.fm needs a key whose owner has Last.fm Pro."
        )
    return saved


# Radiohead: a well-known artist to check a fanart.tv key against.
FANART_CHECK_MBID = "a74b1b7f-71a5-4011-9441-d0b5e4122711"


@router.get("/cover-sources", response_model=CoverSourcesSettings)
async def get_cover_sources(db: DbDep, _: AdminDep) -> CoverSourcesSettings:
    """Which of Deezer, iTunes and the Cover Art Archive album covers may come from."""
    off = await get_cover_sources_off(db)
    return CoverSourcesSettings(**{s: s not in off for s in OPEN_COVER_SOURCES})


@router.put("/cover-sources", response_model=CoverSourcesSettings)
async def put_cover_sources(
    body: CoverSourcesSettings, db: DbDep, admin: AdminDep
) -> CoverSourcesSettings:
    """Turn Deezer, iTunes or the Cover Art Archive off (or on again) for album covers: on
    the album covers page and for best matches, for everyone."""
    await set_cover_sources_off(db, {s for s, on in body.model_dump().items() if not on})
    await db.commit()
    return await get_cover_sources(db, admin)


@router.get("/about-sources", response_model=AboutSourcesSettings)
async def get_about_sources(db: DbDep, _: AdminDep, settings: SettingsDep) -> AboutSourcesSettings:
    """Where biographies and reviews come from, first to last, and which are off."""
    from humpback import about
    from humpback.db.instance import get_lastfm_api_key

    order, off = await about.order(db)
    return AboutSourcesSettings(
        order=order,
        off=sorted(off),
        lastfm_key=bool((await get_lastfm_api_key(db, settings))[0]),
    )


@router.put("/about-sources", response_model=AboutSourcesSettings)
async def put_about_sources(
    body: AboutSourcesSettings, db: DbDep, admin: AdminDep, settings: SettingsDep
) -> AboutSourcesSettings:
    """Choose which place's text is shown where several have one, and switch places off (a
    source that's off isn't asked)."""
    from humpback import about

    await about.set_order(db, body.order, set(body.off))
    await db.commit()
    return await get_about_sources(db, admin, settings)


@router.get("/services", response_model=list[ServiceOut])
async def get_services(db: DbDep, _: AdminDep, settings: SettingsDep) -> list[ServiceOut]:
    """The outside services that can be switched off: whether each has something set, and
    whether it's on."""
    off = await get_services_off(db)
    configured = await services_configured(db, settings)
    return [ServiceOut(id=s, configured=configured[s], enabled=s not in off) for s in SERVICES]


@router.get("/services/use", response_model=list[ServiceUseOut])
async def get_service_use(db: DbDep, _: AdminDep) -> list[ServiceUseOut]:
    """How much this server asked of each outside service in the last 30 days: requests,
    what came back, and the last request. Only services it asked."""
    from humpback import service_use

    used = await service_use.overview(db)
    return [
        ServiceUseOut(service=s, requests=u.requests, bytes=u.bytes, last_at=u.last_at)
        for s, u in sorted(used.items())
    ]


@router.put("/services/{service}", response_model=list[ServiceOut])
async def put_service(
    service: str, body: ServiceEnabledIn, db: DbDep, admin: AdminDep, settings: SettingsDep
) -> list[ServiceOut]:
    """Switch a service off, or on again. Off, its key stays where it is and nothing uses
    it: what needs the service behaves as if no key were set."""
    if service not in SERVICES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such service")
    await set_service_off(db, service, not body.enabled)
    await db.commit()
    if service == "lastfm" and (await get_lastfm_numbers(db)).on:
        await enqueue_lastfm_popularity()
    return await get_services(db, admin, settings)


@router.get("/fanart", response_model=FanartKeyOut)
async def get_fanart(db: DbDep, _: AdminDep, settings: SettingsDep) -> FanartKeyOut:
    key, source = await get_fanart_api_key(db, settings, even_off=True)
    return FanartKeyOut(configured=key is not None, source=source)


@router.put("/fanart", response_model=FanartKeyOut)
async def put_fanart(
    body: FanartKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> FanartKeyOut:
    """Set (after checking it with fanart.tv) or clear the instance's fanart.tv API key."""
    if body.api_key:
        try:
            await fanart_logos(http, settings.fanart_api_url, body.api_key, FANART_CHECK_MBID)
        except SourceError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_fanart_api_key(db, settings, body.api_key)
    await db.commit()
    return await get_fanart(db, admin, settings)


@router.get("/tidal", response_model=TidalOut)
async def get_tidal(db: DbDep, _: AdminDep, settings: SettingsDep) -> TidalOut:
    client = await get_tidal_client(db, settings, even_off=True)
    return TidalOut(configured=client is not None, client_id=client[0] if client else None)


@router.put("/tidal", response_model=TidalOut)
async def put_tidal(
    body: TidalIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> TidalOut:
    """Set (after Tidal accepts them) or remove the Tidal app's client ID and secret, used
    for album covers and importing Tidal playlists."""
    if bool(body.client_id) != bool(body.client_secret):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter both the client ID and the secret."
        )
    client = (body.client_id, body.client_secret) if body.client_id and body.client_secret else None
    if client:
        try:
            await tidal.check(http, settings, client)
        except tidal.TidalError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_tidal_client(db, settings, client)
    await db.commit()
    return await get_tidal(db, admin, settings)


@router.get("/musicbrainz", response_model=MusicBrainzContactOut)
async def get_musicbrainz(db: DbDep, _: AdminDep, settings: SettingsDep) -> MusicBrainzContactOut:
    contact, source = await get_musicbrainz_contact(db, settings)
    return MusicBrainzContactOut(contact=contact, source=source)


@router.put("/musicbrainz", response_model=MusicBrainzContactOut)
async def put_musicbrainz(
    body: MusicBrainzContactIn, db: DbDep, admin: AdminDep, settings: SettingsDep
) -> MusicBrainzContactOut:
    """Set or clear the contact sent to MusicBrainz in the User-Agent (an email address or a
    web page). The worker picks it up within a minute."""
    await set_musicbrainz_contact(db, body.contact)
    await db.commit()
    musicbrainz.forget_contact()
    return await get_musicbrainz(db, admin, settings)


@router.get("/acoustid", response_model=AcoustIdKeyOut)
async def get_acoustid(db: DbDep, _: AdminDep, settings: SettingsDep) -> AcoustIdKeyOut:
    key, source = await get_acoustid_api_key(db, settings, even_off=True)
    return AcoustIdKeyOut(configured=key is not None, source=source)


@router.put("/acoustid", response_model=AcoustIdKeyOut)
async def put_acoustid(
    body: AcoustIdKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> AcoustIdKeyOut:
    """Set (after checking it with AcoustID) or clear the instance's AcoustID application key."""
    if body.api_key:
        try:
            await acoustid.check_key(http, settings.acoustid_api_url, body.api_key)
        except acoustid.AcoustIdError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_acoustid_api_key(db, settings, body.api_key)
    await db.commit()
    return await get_acoustid(db, admin, settings)


@router.get("/listenbrainz", response_model=AcoustIdKeyOut)
async def get_listenbrainz(db: DbDep, _: AdminDep, settings: SettingsDep) -> AcoustIdKeyOut:
    """Whether there's a ListenBrainz token to ask how popular tracks are with, and from
    where."""
    token, source = await get_listenbrainz_token(db, settings, even_off=True)
    return AcoustIdKeyOut(configured=token is not None, source=source)


@router.put("/listenbrainz", response_model=AcoustIdKeyOut)
async def put_listenbrainz(
    body: PopularityTokenIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> AcoustIdKeyOut:
    """Set (after checking it with ListenBrainz) or clear the token. A new one is put to use
    right away."""
    if body.api_key:
        client = ListenBrainzClient(http, settings.listenbrainz_api_url, body.api_key)
        try:
            known = await client.validate()
        except ScrobbleServiceError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        if known is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "ListenBrainz doesn't accept this token."
            )
    await set_listenbrainz_token(db, settings, body.api_key)
    await db.commit()
    if body.api_key:
        await enqueue_popularity_lookup()
    return await get_listenbrainz(db, admin, settings)


@router.get("/unsplash", response_model=AcoustIdKeyOut)
async def get_unsplash(db: DbDep, _: AdminDep, settings: SettingsDep) -> AcoustIdKeyOut:
    """Whether there's an Unsplash access key (photos for playlist images), and from where."""
    key, source = await get_unsplash_access_key(db, settings, even_off=True)
    return AcoustIdKeyOut(configured=key is not None, source=source)


@router.put("/unsplash", response_model=AcoustIdKeyOut)
async def put_unsplash(
    body: UnsplashKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> AcoustIdKeyOut:
    """Set (after checking it with Unsplash) or clear the Unsplash access key."""
    if body.api_key:
        try:
            await unsplash.check_key(http, settings.unsplash_api_url, body.api_key)
        except unsplash.UnsplashError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_unsplash_access_key(db, settings, body.api_key)
    await db.commit()
    return await get_unsplash(db, admin, settings)


@router.get("/jambase", response_model=JamBaseKeyOut)
async def get_jambase(
    db: DbDep, _: AdminDep, settings: SettingsDep, http: HttpDep, check: bool = False
) -> JamBaseKeyOut:
    """The JamBase key and this month's requests; `check` asks JamBase for its own count
    (a free request)."""
    key, source = await get_jambase_api_key(db, settings, even_off=True)
    if check and key:
        try:
            await save_jambase_quota(db, await jambase.quota(http, settings.jambase_api_url, key))
            await db.commit()
        except jambase.JamBaseError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    usage = await get_jambase_usage(db)
    return JamBaseKeyOut(
        configured=key is not None,
        source=source,
        month=usage.month,
        calls=usage.calls,
        cap=settings.jambase_monthly_cap,
        quota=usage.quota,
        quota_checked_at=usage.quota_checked_at,
    )


@router.put("/jambase", response_model=JamBaseKeyOut)
async def put_jambase(
    body: JamBaseKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> JamBaseKeyOut:
    """Set (after checking it with JamBase's free quota request) or clear the JamBase key."""
    if body.api_key:
        try:
            quota = await jambase.quota(http, settings.jambase_api_url, body.api_key)
        except jambase.JamBaseError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        await save_jambase_quota(db, quota)
    await set_jambase_api_key(db, settings, body.api_key)
    await db.commit()
    return await get_jambase(db, admin, settings, http)


@router.get("/ticketmaster", response_model=TicketmasterKeyOut)
async def get_ticketmaster(db: DbDep, _: AdminDep, settings: SettingsDep) -> TicketmasterKeyOut:
    """The Ticketmaster key and today's requests."""
    key, source = await get_ticketmaster_api_key(db, settings, even_off=True)
    usage = await get_ticketmaster_usage(db)
    return TicketmasterKeyOut(
        configured=key is not None,
        source=source,
        day=usage.day,
        calls=usage.calls,
        cap=settings.ticketmaster_daily_cap,
    )


@router.put("/ticketmaster", response_model=TicketmasterKeyOut)
async def put_ticketmaster(
    body: TicketmasterKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> TicketmasterKeyOut:
    """Set (after checking it with one small search) or clear the Ticketmaster key."""
    if body.api_key:
        try:
            await ticketmaster.check_key(http, settings.ticketmaster_api_url, body.api_key)
        except ticketmaster.TicketmasterError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_ticketmaster_api_key(db, settings, body.api_key)
    await db.commit()
    return await get_ticketmaster(db, admin, settings)


async def _datathistle_out(db: DbDep, settings: SettingsDep) -> DataThistleOut:
    tokens = await get_datathistle_tokens(db, settings, even_off=True)
    usage = await get_datathistle_usage(db)
    return DataThistleOut(
        configured=tokens is not None,
        access_expires=tokens.access_expires if tokens else None,
        refresh_expires=tokens.refresh_expires if tokens else None,
        renewed_at=tokens.renewed_at if tokens else None,
        error=tokens.error if tokens else None,
        day=usage.day,
        calls=usage.calls,
        cap=settings.datathistle_daily_cap,
        limit=usage.limit,
        remaining=usage.remaining,
        resets_at=usage.resets_at,
    )


@router.get("/datathistle", response_model=DataThistleOut)
async def get_datathistle(db: DbDep, _: AdminDep, settings: SettingsDep) -> DataThistleOut:
    """The Data Thistle tokens' expiry dates, renewals and the month's requests."""
    return await _datathistle_out(db, settings)


@router.put("/datathistle", response_model=DataThistleOut)
async def put_datathistle(
    body: DataThistleTokensIn, db: DbDep, _: AdminDep, settings: SettingsDep, http: HttpDep
) -> DataThistleOut:
    """Save the access and refresh tokens from the Data Thistle account page (the access
    token is checked with a ping). Humpback renews them from then on."""
    access_expires = datathistle.token_expiry(body.access_token)
    refresh_expires = datathistle.token_expiry(body.refresh_token)
    if access_expires is None or refresh_expires is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Those don't look like Data Thistle tokens."
        )
    if body.access_token == body.refresh_token:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Paste the access token and the refresh token."
        )
    try:
        quota = await datathistle.ping(http, settings.datathistle_api_url, body.access_token)
    except datathistle.DataThistleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await set_datathistle_tokens(
        db,
        settings,
        DataThistleTokens(
            access=body.access_token,
            refresh=body.refresh_token,
            access_expires=access_expires,
            refresh_expires=refresh_expires,
        ),
    )
    await save_datathistle_quota(db, quota.limit, quota.remaining, quota.resets_at)
    await db.commit()
    return await _datathistle_out(db, settings)


@router.delete("/datathistle", response_model=DataThistleOut)
async def delete_datathistle(db: DbDep, _: AdminDep, settings: SettingsDep) -> DataThistleOut:
    await set_datathistle_tokens(db, settings, None)
    await db.commit()
    return await _datathistle_out(db, settings)


async def _cover_songs_out(db: DbDep, settings: SettingsDep) -> CoverSongsOut:
    chosen = await get_cover_songs(db, settings)
    limits = cover_songs.WITH_KEY if chosen.api_key else cover_songs.WITHOUT_KEY
    return CoverSongsOut(
        enabled=chosen.enabled,
        secondhandsongs=chosen.secondhandsongs,
        musicbrainz=chosen.musicbrainz,
        song_versions=chosen.song_versions,
        api_key=chosen.api_key is not None,
        per_hour=limits.per_hour,
        per_day=limits.per_day,
        **await cover_songs.progress(db),
    )


@router.get("/cover-songs", response_model=CoverSongsOut)
async def get_cover_songs_settings(db: DbDep, _: AdminDep, settings: SettingsDep) -> CoverSongsOut:
    return await _cover_songs_out(db, settings)


@router.put("/cover-songs", response_model=CoverSongsOut)
async def put_cover_songs_settings(
    body: CoverSongsIn, db: DbDep, _: AdminDep, settings: SettingsDep, http: HttpDep
) -> CoverSongsOut:
    """Turn cover song lookups on or off, choose the sources, and set (after one small search)
    or forget SecondHandSongs' optional API key."""
    chosen = await get_cover_songs(db, settings)
    key = None if body.remove_key else chosen.api_key
    if body.api_key:
        client = cover_songs.Client(http, body.api_key, cover_songs.WITH_KEY)
        try:
            await client.get("/search/performance", title="Hurt", performer="Johnny Cash")
        except cover_songs.Busy as exc:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "SecondHandSongs didn't accept the key (or couldn't be reached).",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "SecondHandSongs didn't accept the key."
            ) from exc
        key = body.api_key
    await set_cover_songs(
        db,
        settings,
        CoverSongsSettings(
            enabled=body.enabled,
            secondhandsongs=body.secondhandsongs,
            musicbrainz=body.musicbrainz,
            song_versions=body.song_versions,
            api_key=key,
        ),
    )
    await db.commit()
    return await _cover_songs_out(db, settings)


@router.get("/setlistfm", response_model=SetlistFmKeyOut)
async def get_setlistfm(db: DbDep, _: AdminDep, settings: SettingsDep) -> SetlistFmKeyOut:
    key, source = await get_setlistfm_api_key(db, settings, even_off=True)
    return SetlistFmKeyOut(configured=key is not None, source=source)


@router.put("/setlistfm", response_model=SetlistFmKeyOut)
async def put_setlistfm(
    body: SetlistFmKeyIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> SetlistFmKeyOut:
    """Set (after checking it with one small search) or clear the setlist.fm API key."""
    if body.api_key:
        try:
            resp = await http.get(
                f"{settings.setlistfm_api_url}/search/artists",
                params={"artistName": "Radiohead", "p": 1},
                headers={"x-api-key": body.api_key, "Accept": "application/json"},
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, "setlist.fm couldn't be reached."
            ) from exc
        if resp.status_code in (401, 403):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "setlist.fm didn't accept the key.")
        if resp.status_code >= 400 and resp.status_code != 404:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, f"setlist.fm answered {resp.status_code}."
            )
    await set_setlistfm_api_key(db, settings, body.api_key)
    await db.commit()
    return await get_setlistfm(db, admin, settings)


@router.get("/spotify", response_model=SpotifyAppOut)
async def get_spotify(db: DbDep, _: AdminDep, settings: SettingsDep) -> SpotifyAppOut:
    app = await get_spotify_app(db, settings, even_off=True)
    return SpotifyAppOut(
        configured=app is not None,
        source=app[2] if app else None,
        client_id=app[0] if app else None,
    )


@router.put("/spotify", response_model=SpotifyAppOut)
async def put_spotify(
    body: SpotifyAppIn, db: DbDep, admin: AdminDep, settings: SettingsDep, http: HttpDep
) -> SpotifyAppOut:
    """Set (after signing in with it) or clear the Spotify app used to read playlist links."""
    from humpback.playlists import spotify

    if body.client_id and body.client_secret:
        try:
            await spotify.access_token(
                http, body.client_id, body.client_secret, settings.spotify_accounts_url
            )
        except spotify.SpotifyError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    elif body.client_id or body.client_secret:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter both the client ID and secret."
        )
    await set_spotify_app(db, settings, body.client_id, body.client_secret)
    await db.commit()
    return await get_spotify(db, admin, settings)


# --- text logo fonts -----------------------------------------------------------------------


async def _font_groups(db: DbDep) -> list[FontGroup]:
    return [FontGroup(name=name, fonts=names) for name, names in (await get_fonts(db)).items()]


@router.get("/fonts/catalogue", response_model=CataloguePage)
async def font_catalogue(
    db: DbDep,
    _: AdminDep,
    http: HttpDep,
    settings: SettingsDep,
    q: Annotated[str, Query(max_length=64)] = "",
    group: FontGroupName | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 24,
) -> CataloguePage:
    """Browse Google Fonts (most used first), to add fonts for text logos."""
    families = await catalogue(http, settings.data_dir / "fonts")
    offered = {n.casefold() for names in (await get_fonts(db)).values() for n in names}
    wanted = " ".join(q.split()).casefold()
    matches = [
        f
        for f in families
        if (not wanted or wanted in f.name.casefold()) and (group is None or f.group == group)
    ]
    # An exact name first, then the most used.
    matches.sort(key=lambda f: (f.name.casefold() != wanted, f.popularity))
    return CataloguePage(
        items=[
            CatalogueFont(name=f.name, group=f.group, offered=f.name.casefold() in offered)
            for f in matches[offset : offset + limit]
        ],
        total=len(matches),
        available=bool(families),
    )


@router.post("/fonts", response_model=list[FontGroup])
async def add_font(
    body: FontIn, db: DbDep, _: AdminDep, http: HttpDep, settings: SettingsDep
) -> list[FontGroup]:
    """Offer another Google Fonts family for text logos. The name may use any capitals:
    the catalogue gives the family's exact name and its group."""
    name = " ".join(body.name.split())
    family = await find(http, settings.data_dir / "fonts", name)
    if family is not None:
        name, group = family.name, family.group
    elif await catalogue(http, settings.data_dir / "fonts"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Google Fonts has no font called {name!r}."
        )
    else:
        # No catalogue (Google unreachable): ask the CSS API (exact name needed then).
        try:
            await check_font(http, name)
        except FontError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        group = body.group or "Display"
    groups = await get_fonts(db)
    if any(name.casefold() == n.casefold() for names in groups.values() for n in names):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{name} is already in the list.")
    groups[group] = sorted([*groups[group], name])
    await set_fonts(db, groups)
    await db.commit()
    return await _font_groups(db)


@router.delete("/fonts/{name}", response_model=list[FontGroup])
async def remove_font(name: str, db: DbDep, _: AdminDep) -> list[FontGroup]:
    groups = await get_fonts(db)
    remaining = {g: [n for n in names if n != name] for g, names in groups.items()}
    if remaining == groups:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That font isn't in the list.")
    if not any(remaining.values()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Keep at least one font.")
    await set_fonts(db, remaining)
    await db.commit()
    return await _font_groups(db)


@router.delete("/fonts", response_model=list[FontGroup])
async def reset_fonts(db: DbDep, _: AdminDep) -> list[FontGroup]:
    """Go back to the default list."""
    await set_fonts(db, None)
    await db.commit()
    return await _font_groups(db)


@router.get("/tailscale", response_model=TailscaleOut)
async def get_tailscale(db: DbDep, _: AdminDep, settings: SettingsDep) -> TailscaleOut:
    """Tailscale's container (the compose profile): how it is, and whether Humpback is
    served on the tailnet and (Funnel) the internet. Its address is let through from now on."""
    from humpback import tailscale

    serve, funnel = tailscale.read_serve(settings)
    out = TailscaleOut(
        available=tailscale.available(settings), state=None, url=None, login_url=None,
        https=False, funnel_allowed=False, serve=serve, funnel=funnel,
        disconnected=tailscale.disconnected(settings),
    )  # fmt: skip
    if not out.available:
        return out
    try:
        found = await tailscale.keep_down(settings, await tailscale.status(settings))
    except tailscale.TailscaleError as exc:
        return out.model_copy(update={"error": str(exc)})
    if found.url:
        allow_origin(found.url)
        if await get_tailscale_url(db) != found.url:
            await set_tailscale_url(db, found.url)
            await db.commit()
    return out.model_copy(
        update={
            "state": found.state, "url": found.url, "login_url": found.login_url,
            "https": found.https, "funnel_allowed": found.funnel_allowed,
        }
    )  # fmt: skip


@router.put("/tailscale", response_model=TailscaleOut)
async def put_tailscale(
    body: TailscaleIn, db: DbDep, admin: AdminDep, settings: SettingsDep
) -> TailscaleOut:
    """Turn Serve (the tailnet) and Funnel (the internet) on or off."""
    from humpback import tailscale

    if not tailscale.available(settings):
        raise HTTPException(status.HTTP_409_CONFLICT, "Tailscale's container isn't running.")
    if body.serve and body.funnel:
        try:
            found = await tailscale.status(settings)
        except tailscale.TailscaleError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        if not found.funnel_allowed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "The tailnet doesn't allow Funnel for this machine yet: add the funnel attribute "
                "in the Tailscale admin console (Access controls), then try again.",
            )
    try:
        await tailscale.write_serve(settings, serve=body.serve, funnel=body.funnel)
    except tailscale.TailscaleError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc
    return await get_tailscale(db, admin, settings)


@router.post("/tailscale/{action}", response_model=TailscaleOut)
async def tailscale_action(
    action: Literal["disconnect", "connect", "sign-out"],
    db: DbDep,
    admin: AdminDep,
    settings: SettingsDep,
) -> TailscaleOut:
    """Disconnect (off the tailnet, still signed in: connecting again needs no new sign-in
    while its key is valid), connect again, or sign out (off the tailnet for good: its key is
    expired, and it can be deleted on the tailnet's Machines page)."""
    from humpback import tailscale

    if not tailscale.available(settings):
        raise HTTPException(status.HTTP_409_CONFLICT, "Tailscale's container isn't running.")
    do = {
        "disconnect": tailscale.disconnect,
        "connect": tailscale.connect,
        "sign-out": tailscale.sign_out,
    }[action]
    try:
        await do(settings)
    except tailscale.TailscaleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    # Its container may be restarting (it exits on leaving the running state): back first.
    await tailscale.back_up(settings)
    return await get_tailscale(db, admin, settings)
