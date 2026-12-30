"""Application settings, loaded from environment variables (and `.env` in development)."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database: either a full URL or the individual parts (as used by the compose file).
    database_url: str | None = None
    postgres_host: str = "db"
    postgres_port: int = 5432
    # Database connections each process keeps open (DB_POOL_SIZE), and how many more it may
    # open when busy (DB_POOL_OVERFLOW). The web app and the worker have a pool each, so
    # Postgres needs room for twice the sum (its own limit is 100 unless changed).
    db_pool_size: int = Field(default=10, ge=1)
    db_pool_overflow: int = Field(default=20, ge=0)
    # The web app stops a query that has run for this many seconds (0: never), so one that
    # runs away doesn't keep a connection and a processor busy. Background jobs aren't limited.
    db_statement_timeout: int = Field(default=60, ge=0)
    # A web, media or echo process whose event loop stalls this many seconds writes every
    # thread's stack to the log and ends, to be started again (humpback.watchdog); the
    # worker, whose jobs may hold its loop longer, five times as many. 0: never.
    watchdog_seconds: int = Field(default=60, ge=0)
    # How many processes the web app runs as (WEB_WORKERS): each uses one processor core at
    # most, so more of them serve more people at once (about 25 a process, clicking at the
    # same moment). They share DB_POOL_SIZE and DB_POOL_OVERFLOW between them. Admins are
    # told when another would help (humpback.server_stats.busy).
    web_workers: int = Field(default=1, ge=1, le=32)
    postgres_user: str = "humpback"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "humpback"

    # Used to derive encryption keys, the Plex client identifier and signed cookies.
    app_secret_key: SecretStr = Field(min_length=32)
    # Public URL of the app, e.g. https://humpback.example.com. Used for the Plex sign-in
    # redirect, CSRF origin checks and to decide whether cookies are marked Secure.
    app_url: str = "http://localhost:8080"

    # The name the first account must have to become the admin (with the setup code). When
    # unset, whoever makes the first account does.
    initial_admin: str | None = None

    session_ttl_days: int = 30
    log_level: str = "INFO"
    port: int = 8080
    # Directory containing the built frontend (index.html + assets). None = API only.
    static_dir: Path | None = None

    plex_product: str = "Humpback"
    plex_tv_url: str = "https://plex.tv"
    plex_clients_url: str = "https://clients.plex.tv"
    plex_app_url: str = "https://app.plex.tv"

    # Last.fm API key for importing listening history. Can also be set on Settings by an
    # admin (that value wins). From 1 Dec 2026 imports (reading) need a key whose owner has
    # Last.fm Pro; scrobbling doesn't.
    lastfm_api_key: SecretStr | None = None
    # Its shared secret: needed (with the key) for scrobbling to Last.fm.
    lastfm_shared_secret: SecretStr | None = None
    lastfm_api_url: str = "https://ws.audioscrobbler.com/2.0/"
    listenbrainz_api_url: str = "https://api.listenbrainz.org"
    # Asking ListenBrainz how popular tracks are: any account's user token (or set on Settings →
    # Services by an admin; that wins). People's own scrobbling has their own tokens.
    listenbrainz_token: SecretStr | None = None
    librefm_api_url: str = "https://libre.fm/2.0/"

    # Artwork. fanart.tv key can also be set on Settings by an admin (that value wins).
    fanart_api_key: SecretStr | None = None
    fanart_api_url: str = "https://webservice.fanart.tv/v3"
    musicbrainz_api_url: str = "https://musicbrainz.org/ws/2"
    # A contact for MusicBrainz (an email address or a web page), added to Humpback's
    # User-Agent. MusicBrainz asks apps for one and may slow down those without; it's only
    # sent to MusicBrainz. None: no contact.
    musicbrainz_contact: str | None = None
    # Album covers (Library → Edit → Album covers): open APIs, no keys (Tidal's is set on
    # Settings by an admin).
    coverartarchive_url: str = "https://coverartarchive.org"
    lrclib_url: str = "https://lrclib.net"
    itunes_api_url: str = "https://itunes.apple.com"
    deezer_api_url: str = "https://api.deezer.com"
    tidal_api_url: str = "https://openapi.tidal.com/v2"
    tidal_auth_url: str = "https://auth.tidal.com/v1/oauth2/token"
    # The plugin index (humpback.plugins.index): its index.json, each plugin's file beside
    # it. Empty: no index, plugins added only from an address or a file.
    plugin_index_url: str = (
        "https://raw.githubusercontent.com/joakimkingstrom/humpback-plugins/main/index.json"
    )
    # Image search (SearXNG with JSON output), e.g. http://searxng:8080. None = off.
    searxng_url: str | None = None
    # Writable directory for downloaded fonts, uploads and exports.
    data_dir: Path = Path("data")
    # The media service (`humpback media`, compose's `media`): where the web app asks it for
    # the music files of a library of Humpback's own, the port it listens on, and the folder
    # it hands files from (its mount of the music folder).
    media_url: str = "http://media:8081"
    media_port: int = 8081
    media_root: Path = Path("/music")
    # More folders it hands files from, for a library with several music folders: paths with
    # ":" between them (as they're mounted in the media service, and added in Settings).
    media_roots: str = "/music2:/music3"
    # humpback-sonic's results file (analyser/; compose's `sonic` profile writes it to a volume the
    # worker mounts read-only). Nothing is read when it isn't there.
    sonic_db: Path = Path("/sonic/sonic.db")
    # ffmpeg for previews, levels and transcoding: the images set it to their own (a build
    # with only what Humpback uses); else the development one or what PATH has.
    ffmpeg_path: str | None = None
    # Where pg_dump and pg_restore are, for backups (as new as the database's version or
    # newer). None: wherever PATH has them, as in the images.
    pg_tools_dir: Path | None = None
    # Identifying music files by sound: Chromaprint's fpcalc (in the Docker image) and an
    # AcoustID application key (or set on Settings → Services by an admin; that wins).
    fpcalc_path: str = "fpcalc"
    acoustid_api_key: SecretStr | None = None
    acoustid_api_url: str = "https://api.acoustid.org/v2"
    # Photos for playlist images (an Unsplash app's access key; also on Settings → Services).
    unsplash_access_key: SecretStr | None = None
    unsplash_api_url: str = "https://api.unsplash.com"
    # Live: upcoming shows from JamBase (an admin's Developer key, or set on Settings →
    # Connections; that wins). Humpback stops at its own monthly cap, well under the
    # plan's 1,000 requests, because requests past the quota are billed.
    jambase_api_key: SecretStr | None = None
    jambase_api_url: str = "https://api.data.jambase.com/v3"
    jambase_monthly_cap: int = 900
    # Live's second source: Ticketmaster's Discovery API (a free Consumer Key, 5,000 requests
    # a day; or set on Settings → Services). Humpback stops at its own daily cap.
    ticketmaster_api_key: SecretStr | None = None
    ticketmaster_api_url: str = "https://app.ticketmaster.com/discovery/v2"
    ticketmaster_daily_cap: int = 4000
    # Live's UK listings: Data Thistle (an admin's free account; its tokens are pasted on
    # Settings → Services and renewed by the worker). 1,000 requests a month.
    datathistle_api_url: str = "https://api.datathistle.com/v1"
    datathistle_auth_url: str = "https://auth.datathistle.com/v1"
    datathistle_daily_cap: int = 30
    # Gigs gone to, imported from setlist.fm (an admin's free, non-commercial API key; or set
    # on Settings → Services, that wins).
    setlistfm_api_key: SecretStr | None = None
    setlistfm_api_url: str = "https://api.setlist.fm/rest/1.0"
    # Playlist imports from Spotify links: an admin's Spotify app (client credentials; or
    # set on Settings → Services, that wins).
    spotify_client_id: str | None = None
    spotify_client_secret: SecretStr | None = None
    spotify_accounts_url: str = "https://accounts.spotify.com/api/token"
    spotify_api_url: str = "https://api.spotify.com/v1"
    # Where gigs were: OpenStreetMap's Nominatim (one request a second; results shared).
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    # City search for the Live tab (Open-Meteo's free geocoding, no key).
    geocoding_api_url: str = "https://geocoding-api.open-meteo.com/v1"

    # Other addresses Humpback is opened at (comma-separated URLs), e.g. a Tailscale
    # https://humpback.example.ts.net: requests from them are let through, and sign-in
    # comes back to them. The Tailscale address is added by itself once it's known.
    extra_origins: str = ""
    # Tailscale (the `tailscale` compose profile): its LocalAPI socket, and the folder its
    # serve config is in (both shared with the web app), and what Serve passes requests to.
    tailscale_socket: Path = Path("/var/run/tailscale/tailscaled.sock")
    # cloudflared's metrics (the `cloudflared` compose profile runs it with --metrics on this
    # address, on Humpback's network only): Server stats shows whether its tunnel is up.
    # Empty: not asked.
    cloudflared_metrics_url: str = "http://cloudflared:2000"
    # For trying the open network out on one machine or a private network (the crowd in
    # Docker): servers at http addresses and private ones may take part. Never on a real
    # server: it lets any server of the network point this one at the home network.
    open_network_trial: bool = False
    # MODE=dev: settings still being tried out are shown and used (see private/dev-mode.md).
    mode: str = ""
    # Accounts shared with anyone, such as a public demo's (deploy/demo/): comma-separated
    # usernames whose password, passkeys, picture, sessions, API tokens, app passwords and
    # scrobbling services can't be changed, so nobody can lock the others out.
    demo_users: str = ""
    # In a trial only: a round's length in seconds (five minutes otherwise), so that hours
    # of the network's life fit in a minute.
    open_network_trial_round: int | None = Field(default=None, ge=1, le=300)

    # The buoy the echo container connects to (`humpback echo`, the `echo` compose
    # service): how other servers reach this one on humpback.network without its address.
    buoy_url: str | None = "wss://buoy.humpback.network/connect"

    # Cloudflare Access in front (humpback.auth.access): its team domain
    # (https://<team>.cloudflareaccess.com) and the application's audience tag. People whose
    # Access sign-in is linked to their account come in without signing in again. The
    # setting in Users & access wins.
    access_team_domain: str | None = None
    access_aud: str | None = None
    # Signing in with an OpenID Connect provider (Authentik, Keycloak, Pocket ID and the
    # like): its issuer, a client made for Humpback there, and the name on the button. The
    # provider sends people back to <APP_URL>/api/auth/oidc/callback. The setting in Users
    # & access wins.
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_name: str | None = None
    # Send people straight to the provider from the sign-in page (/login?local stays).
    oidc_auto: bool = False

    tailscale_config_dir: Path = Path("/tailscale-config")
    tailscale_proxy: str = "http://frontend:8080"

    @field_validator("app_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        parts = urlsplit(v)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("APP_URL must be an absolute http(s) URL")
        return v.rstrip("/")

    # --- derived values -------------------------------------------------------------

    @property
    def sqlalchemy_url(self) -> str:
        """SQLAlchemy URL using the psycopg (v3) driver."""
        url = self.database_url or self._url_from_parts()
        for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        raise ValueError("DATABASE_URL must be a postgresql:// URL")

    @property
    def libpq_url(self) -> str:
        """Plain libpq connection string (used by procrastinate / psycopg directly)."""
        return self.sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)

    def _url_from_parts(self) -> str:
        user = quote(self.postgres_user, safe="")
        password = quote(self.postgres_password.get_secret_value(), safe="")
        auth = f"{user}:{password}" if password else user
        return f"postgresql://{auth}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @property
    def secure_cookies(self) -> bool:
        return self.app_url.startswith("https://")

    @property
    def app_origin(self) -> str:
        parts = urlsplit(self.app_url)
        return f"{parts.scheme}://{parts.netloc}"

    @property
    def extra_origin_list(self) -> list[str]:
        """EXTRA_ORIGINS as origins (scheme and host), the ones that are http(s) URLs."""
        found = []
        for url in self.extra_origins.split(","):
            parts = urlsplit(url.strip())
            if parts.scheme in {"http", "https"} and parts.netloc:
                found.append(f"{parts.scheme}://{parts.netloc}".lower())
        return found

    def derive_key(self, purpose: str) -> bytes:
        """Derive a stable 32-byte key for a given purpose from APP_SECRET_KEY."""
        secret = self.app_secret_key.get_secret_value().encode()
        return hmac.new(secret, f"humpback:{purpose}".encode(), hashlib.sha256).digest()

    @property
    def plex_client_identifier(self) -> str:
        """Stable per-instance identifier sent to Plex as X-Plex-Client-Identifier."""
        return str(uuid.UUID(bytes=self.derive_key("plex-client-identifier")[:16], version=4))


@lru_cache
def get_settings() -> Settings:
    return Settings()


def is_demo(settings: Settings, username: str) -> bool:
    """A demo account's (DEMO_USERS): its sign-in can't be changed."""
    names = {n.strip().lower() for n in settings.demo_users.split(",")}
    return username.lower() in names - {""}
