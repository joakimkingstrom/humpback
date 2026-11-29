"""Tailscale, in its own container (the `tailscale` compose profile): Plekstender on the
tailnet at https://<name>.<tailnet>.ts.net, and, if the admin wants, on the internet (Funnel).

The Tailscale container shares two things with the web app:

- its LocalAPI socket, which the web app only reads (`/localapi/v0/status`): whether it's
  signed in, its address, the link to sign it in, and whether the tailnet lets it use HTTPS
  certificates and Funnel. Reading needs no special rights; changing things through the socket
  would need tailscaled's operator, which a separate container isn't.
- the folder of its serve config (TS_SERVE_CONFIG), which the web app writes and Tailscale's
  container watches: Serve (HTTPS on the tailnet, passed on to the web app) and Funnel on or off.
  `${TS_CERT_DOMAIN}` in it is the node's own address, filled in by the container.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from plekstender.config import Settings

SERVE_FILE = "serve.json"
HOST = "${TS_CERT_DOMAIN}:443"
FUNNEL_CAP = "funnel"
HTTPS_HELP = "https://tailscale.com/kb/1153/enabling-https"


class TailscaleError(Exception):
    pass


@dataclass(frozen=True)
class Status:
    state: str  # NeedsLogin, NeedsMachineAuth, Starting, Running, Stopped...
    name: str | None  # the node's address: plekstender.example.ts.net
    login_url: str | None
    # The tailnet gives it certificate domains, so it can have HTTPS certificates: that needs
    # both MagicDNS and HTTPS certificates on (the "https" capability alone isn't enough).
    https: bool
    funnel_allowed: bool  # the tailnet's policy gives it the funnel attribute

    @property
    def url(self) -> str | None:
        return f"https://{self.name}" if self.name else None


def available(settings: Settings) -> bool:
    """Whether the Tailscale container is there (its socket is shared with the web app)."""
    return settings.tailscale_socket.exists()


def _caps(me: dict[str, Any]) -> set[str]:
    """The node's capabilities, by their last part ("https://tailscale.com/cap/funnel")."""
    names = list((me.get("CapMap") or {}).keys()) + list(me.get("Capabilities") or [])
    return {str(n).rstrip("/").rsplit("/", 1)[-1] for n in names}


def parse_status(data: dict[str, Any]) -> Status:
    me = data.get("Self") or {}
    name = str(me.get("DNSName") or "").rstrip(".") or None
    caps = _caps(me)
    return Status(
        state=str(data.get("BackendState") or "Unknown"),
        name=name,
        login_url=str(data.get("AuthURL") or "") or None,
        https=bool(data.get("CertDomains")),
        funnel_allowed=FUNNEL_CAP in caps,
    )


async def status(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> Status:
    """Ask the Tailscale container how it is (through its LocalAPI socket)."""
    transport = transport or httpx.AsyncHTTPTransport(uds=str(settings.tailscale_socket))
    try:
        async with httpx.AsyncClient(transport=transport, timeout=5) as client:
            resp = await client.get("http://local-tailscaled.sock/localapi/v0/status")
    except httpx.HTTPError as exc:
        raise TailscaleError("Tailscale's container doesn't answer; is it running?") from exc
    if resp.is_error:
        raise TailscaleError(f"Tailscale answered {resp.status_code}.")
    try:
        return parse_status(resp.json())
    except ValueError as exc:
        raise TailscaleError("Tailscale's answer wasn't readable.") from exc


def serve_config(settings: Settings, *, serve: bool, funnel: bool) -> dict[str, Any]:
    """Tailscale's serve config: HTTPS on 443 passed on to the web app, and Funnel for it."""
    if not serve:
        return {}
    config: dict[str, Any] = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {HOST: {"Handlers": {"/": {"Proxy": settings.tailscale_proxy}}}},
    }
    if funnel:
        config["AllowFunnel"] = {HOST: True}
    return config


def _path(settings: Settings) -> Path:
    return settings.tailscale_config_dir / SERVE_FILE


def read_serve(settings: Settings) -> tuple[bool, bool]:
    """Whether Serve and Funnel are on, as the serve config says (Serve on until changed)."""
    try:
        config = json.loads(_path(settings).read_text())
    except FileNotFoundError:
        return True, False
    except OSError, ValueError:
        return False, False
    return bool(config.get("Web")), bool(config.get("AllowFunnel"))


async def write_serve(settings: Settings, *, serve: bool, funnel: bool) -> None:
    """Change the serve config; Tailscale's container picks it up by itself."""
    config = serve_config(settings, serve=serve, funnel=serve and funnel)

    def write() -> None:
        path = _path(settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_text(json.dumps(config, indent=2) + "\n")
        part.replace(path)

    try:
        await asyncio.to_thread(write)
    except OSError as exc:
        raise TailscaleError(
            f"The serve config couldn't be written in {settings.tailscale_config_dir}: {exc}"
        ) from exc


async def ensure_serve(settings: Settings) -> None:
    """At start-up, with Tailscale's container there: Serve on, unless the admin turned it off."""
    if available(settings) and not _path(settings).exists():
        try:
            await write_serve(settings, serve=True, funnel=False)
        except TailscaleError:
            pass


def health(found: Status, *, serve: bool, funnel: bool) -> tuple[str, str]:
    """How it's doing, for Home → Status and admins' notifications: a state (ok, warning,
    error) and what to say."""
    if found.state == "NeedsLogin":
        return "warning", "Needs signing in (Settings → Admin → Tailscale)"
    if found.state == "NeedsMachineAuth":
        return "warning", "Waiting for approval in the tailnet's admin console"
    if found.state != "Running":
        return "warning", f"Not connected ({found.state})"
    if serve and not found.https:
        return "error", (
            "Can't get an HTTPS certificate: turn on MagicDNS and HTTPS certificates in the "
            "tailnet's admin console (DNS page)"
        )
    if funnel and not found.funnel_allowed:
        return "warning", "Funnel is on, but the tailnet doesn't allow it for this machine"
    if not serve:
        return "ok", "Connected; not serving Plekstender"
    return "ok", found.url or "Connected"
