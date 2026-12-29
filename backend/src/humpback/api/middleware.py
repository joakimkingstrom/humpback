"""Pure ASGI middleware: CSRF protection, security headers and simple rate limiting."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from humpback import origins
from humpback.config import Settings
from humpback.server_stats import counting

log = logging.getLogger(__name__)

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "x-humpback"


async def _reject(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class CSRFMiddleware:
    """State-changing API requests must carry a custom header and a same-origin Origin.

    Browsers can't add custom headers to cross-site requests without a CORS preflight
    (which this app never allows), so the header alone blocks CSRF; the Origin check is
    defence in depth. Session cookies are also SameSite=Lax.
    """

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.allowed_origin = settings.app_origin
        self._warned: set[str] = set()

    def _wrong_scheme(self, origin: str) -> bool:
        """The page is at APP_URL's address, but over the other scheme (https behind a
        proxy, APP_URL set to http://): a setup mistake, not another site. Logged once."""
        page, app = urlsplit(origin), urlsplit(self.allowed_origin)
        if page.netloc.lower() != app.netloc.lower() or page.scheme == app.scheme:
            return False
        if origin not in self._warned:
            self._warned.add(origin)
            log.warning(
                "Blocked a request from %s: APP_URL is %s. If people open Humpback at %s, "
                "set APP_URL to that (in .env) and restart.",
                origin, self.allowed_origin, origin,
            )  # fmt: skip
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and scope["path"].startswith("/api/")
        ):
            headers = Headers(scope=scope)
            # An API token signs in by itself (humpback.api_tokens), never with the cookie.
            # Like the custom header, a browser can't add Authorization to a cross-site
            # request without asking first, so it needs neither the header nor the Origin.
            scheme, _, value = headers.get("authorization", "").partition(" ")
            if scheme.lower() == "bearer" and value.strip().startswith("hb_"):
                await self.app(scope, receive, send)
                return
            if headers.get(CSRF_HEADER) != "1":
                await _reject(send, 403, "Missing CSRF header")
                return
            origin = headers.get("origin")
            # APP_URL's address, EXTRA_ORIGINS, or the Tailscale one (humpback.origins).
            if (
                origin is not None
                and origin.lower() not in origins.allowed(self.settings)
                and not await origins.learnt(origin)
            ):
                if self._wrong_scheme(origin):
                    await _reject(
                        send,
                        403,
                        f"Humpback's APP_URL starts with {urlsplit(self.allowed_origin).scheme}"
                        f"://, but this page is at {origin}. Set APP_URL to {origin} and restart.",
                    )
                    return
                await _reject(send, 403, "Cross-origin request blocked")
                return
        await self.app(scope, receive, send)


CSP = "; ".join(
    [
        "default-src 'self'",
        # (Google's Cast library, for casting from Chrome.)
        "script-src 'self' https://www.gstatic.com",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob: https://plex.tv https://*.plex.tv https://images.unsplash.com",
        "font-src 'self'",
        # A track a paired server shares is played straight from that server.
        "media-src 'self' blob: https: http:",
        # Map tiles and fonts for the gig map; MapLibre runs its workers from blobs.
        "connect-src 'self' https://tiles.openfreemap.org",
        "worker-src 'self' blob:",
        "child-src blob:",
        # The mini window (/mini) is a frame in the picture-in-picture window of the app's own page.
        "frame-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]
)


# The mini window's page: the app's own pages may show it in a frame, and nobody else's.
MINI_PATH = "/mini"
MINI_CSP = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")


# Humpback's Chromecast receiver (/cast/receiver.html): Google's receiver library, and the
# songs and covers from whichever of the app's addresses the casting was started at.
RECEIVER_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://www.gstatic.com",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob: http: https:",
        "media-src 'self' blob: http: https:",
        "connect-src 'self' http: https: wss:",
        "font-src 'self' https://www.gstatic.com",
        "base-uri 'self'",
        "object-src 'none'",
    ]
)
RECEIVER_PATH = "/cast/receiver.html"


# The most a request may send, by the start of its path (the first that matches). Uploads
# check their own, smaller limits as they come; this stops a body before anything reads it
# whole, above all where nobody has to sign in first.
BODY_LIMITS: tuple[tuple[str, int], ...] = (
    ("/api/auth/", 16 * 1024 * 1024),  # (a profile picture, at most 15 MB)
    ("/api/", 512 * 1024 * 1024),  # (an artwork pack, at most 500 MB)
    ("", 1024 * 1024),  # (other servers, Subsonic apps and the pages)
)


class _TooBig(HTTPException):
    """Raised as the body is read, so the app answers 413 wherever it reads it."""

    def __init__(self) -> None:
        super().__init__(413, "Too big")


class BodyLimitMiddleware:
    """Refuses a request whose body is bigger than its path allows (BODY_LIMITS), by its
    Content-Length or, without one, once that much has come."""

    def __init__(self, app: ASGIApp, *, limits: tuple[tuple[str, int], ...] = BODY_LIMITS) -> None:
        self.app = app
        self.limits = limits

    def most(self, path: str) -> int:
        return next(most for start, most in self.limits if path.startswith(start))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        most = self.most(scope["path"])
        length = Headers(scope=scope).get("content-length")
        if length is not None and (not length.isdigit() or int(length) > most):
            await _reject(send, 413, "Too big")
            return
        came = 0
        started = False

        async def counted() -> Message:
            nonlocal came
            message = await receive()
            if message["type"] == "http.request":
                came += len(message.get("body", b""))
                if came > most:
                    raise _TooBig
            return message

        async def sending(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, sending)
        except _TooBig:
            if not started:
                await _reject(send, 413, "Too big")


class CloudflareCounter:
    """Counts the requests that came through Cloudflare, for Server stats (by the CF-Ray header
    Cloudflare adds: humpback.server_stats.counting)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            for name, value in scope.get("headers") or ():
                if name == b"cf-ray":
                    counting.through_cloudflare(value.decode("latin-1"))
                    break
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """`hsts`: served over https (APP_URL), so browsers are told to keep to https."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "same-origin")
                mini = scope["path"] == MINI_PATH
                headers.setdefault("X-Frame-Options", "SAMEORIGIN" if mini else "DENY")
                headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                if self.hsts:
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000")
                if headers.get("content-type", "").startswith("text/html"):
                    receiver = scope["path"] == RECEIVER_PATH
                    policy = RECEIVER_CSP if receiver else MINI_CSP if mini else CSP
                    headers.setdefault("Content-Security-Policy", policy)
                if scope["path"].startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_wrapper)


class RateLimiter:
    """In-memory sliding-window limiter, keyed by client IP and bucket name: for one web
    process (SharedRateLimiter for more). Per-route limits are applied with `hit()`.
    """

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def full(self, bucket: str, key: str, *, limit: int, window: float) -> bool:
        """Whether the limit has been reached, without recording a hit (for limits on what
        fails only: wrong passwords)."""
        now = time.monotonic()
        return sum(1 for at in self._hits.get((bucket, key), ()) if now - at <= window) >= limit

    def again_in(self, bucket: str, key: str, *, window: float) -> float:
        """The seconds until the oldest hit counted leaves the window (0: nothing counted)."""
        hits = self._hits.get((bucket, key))
        return max(0.0, window - (time.monotonic() - hits[0])) if hits else 0.0

    def hit(self, bucket: str, key: str, *, limit: int, window: float) -> bool:
        """Records a hit; returns False if the limit is exceeded."""
        now = time.monotonic()
        q = self._hits[(bucket, key)]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(self._hits) > 50_000:  # crude memory bound
            self._hits.clear()
        return True


class SharedRateLimiter(RateLimiter):
    """The same limits, counted together by every web process (WEB_WORKERS above one): the
    hits are kept in a small SQLite file in the container's /tmp, which each process opens.
    Each check is one short transaction on a local file, so it stays as quick as the counts
    in memory, and a limit means the same however many processes there are."""

    KEEP = 86_400.0  # seconds: older hits are cleared now and then (no window is longer)
    CLEAR_EVERY = 1000  # hits

    def __init__(self, path: Path) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, timeout=5, isolation_level=None, check_same_thread=False)
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=OFF")  # (in /tmp: gone with the container)
            self._db.execute("CREATE TABLE IF NOT EXISTS hits (bucket TEXT, key TEXT, at REAL)")
            self._db.execute("CREATE INDEX IF NOT EXISTS hits_by_key ON hits (bucket, key, at)")
        self._since_clear = 0

    def full(self, bucket: str, key: str, *, limit: int, window: float) -> bool:
        with self._lock:
            (count,) = self._db.execute(
                "SELECT count(*) FROM hits WHERE bucket = ? AND key = ? AND at >= ?",
                (bucket, key, time.time() - window),
            ).fetchone()
        return bool(count >= limit)

    def again_in(self, bucket: str, key: str, *, window: float) -> float:
        with self._lock:
            (oldest,) = self._db.execute(
                "SELECT min(at) FROM hits WHERE bucket = ? AND key = ?", (bucket, key)
            ).fetchone()
        return max(0.0, window - (time.time() - oldest)) if oldest is not None else 0.0

    def hit(self, bucket: str, key: str, *, limit: int, window: float) -> bool:
        now = time.time()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")  # (no other process between count and add)
            try:
                self._db.execute(
                    "DELETE FROM hits WHERE bucket = ? AND key = ? AND at < ?",
                    (bucket, key, now - window),
                )
                (count,) = self._db.execute(
                    "SELECT count(*) FROM hits WHERE bucket = ? AND key = ?", (bucket, key)
                ).fetchone()
                allowed = bool(count < limit)
                if allowed:
                    self._db.execute("INSERT INTO hits VALUES (?, ?, ?)", (bucket, key, now))
                self._since_clear += 1
                if self._since_clear >= self.CLEAR_EVERY:
                    self._since_clear = 0
                    self._db.execute("DELETE FROM hits WHERE at < ?", (now - self.KEEP,))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return allowed
