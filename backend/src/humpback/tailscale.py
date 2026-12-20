"""Tailscale, in its own container (the `tailscale` compose profile): Humpback on the
tailnet at https://<name>.<tailnet>.ts.net, and, if the admin wants, on the internet (Funnel).

The Tailscale container shares two things with the web app:

- its LocalAPI socket: the web app reads how it is (`/localapi/v0/status`: whether it's
  signed in, its address, the link to sign it in, and whether the tailnet lets it use HTTPS
  certificates and Funnel), and disconnects, connects and signs it out. Changing things needs
  tailscaled's own user (or root): its container runs as the web app's user (uid 1000) for that.
  A disconnect is also kept as a file in the shared folder, and put back if it's undone (by the
  container starting up again).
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

from humpback.config import Settings

SERVE_FILE = "serve.json"
DOWN_FILE = "disconnected"
LOCALAPI = "http://local-tailscaled.sock/localapi/v0"
HOST = "${TS_CERT_DOMAIN}:443"
FUNNEL_CAP = "funnel"
HTTPS_HELP = "https://tailscale.com/kb/1153/enabling-https"


class TailscaleError(Exception):
    pass


@dataclass(frozen=True)
class Status:
    state: str  # NeedsLogin, NeedsMachineAuth, Starting, Running, Stopped...
    name: str | None  # the node's address: humpback.example.ts.net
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


async def _local(
    settings: Settings,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Response:
    """A call to the Tailscale container's LocalAPI (through its socket)."""
    transport = transport or httpx.AsyncHTTPTransport(uds=str(settings.tailscale_socket))
    try:
        async with httpx.AsyncClient(transport=transport, timeout=10) as client:
            resp = await client.request(method, f"{LOCALAPI}/{path}", json=body)
    except httpx.HTTPError as exc:
        raise TailscaleError("Tailscale's container doesn't answer; is it running?") from exc
    if resp.status_code == 403:
        raise TailscaleError(
            "Tailscale's container doesn't let Humpback change it: it has to run as "
            "Humpback's user (user: \"1000:1000\" in compose.yaml's tailscale service)."
        )
    if resp.is_error:
        raise TailscaleError(f"Tailscale answered {resp.status_code}: {resp.text.strip()[:200]}")
    return resp


async def raw_status(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    """Tailscale's status as it gives it (its devices, their traffic): for Server stats."""
    resp = await _local(settings, "GET", "status", transport=transport)
    try:
        data = resp.json()
    except ValueError as exc:
        raise TailscaleError("Tailscale's answer wasn't readable.") from exc
    if not isinstance(data, dict):
        raise TailscaleError("Tailscale's answer wasn't readable.")
    return data


async def status(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> Status:
    """Ask the Tailscale container how it is (through its LocalAPI socket)."""
    resp = await _local(settings, "GET", "status", transport=transport)
    try:
        return parse_status(resp.json())
    except ValueError as exc:
        raise TailscaleError("Tailscale's answer wasn't readable.") from exc


def _down(settings: Settings) -> Path:
    return settings.tailscale_config_dir / DOWN_FILE


def disconnected(settings: Settings) -> bool:
    """Whether an admin disconnected it (and it should stay so)."""
    return _down(settings).exists()


async def _running(
    settings: Settings, on: bool, transport: httpx.AsyncBaseTransport | None
) -> None:
    await _local(settings, "PATCH", "prefs", {"WantRunningSet": True, "WantRunning": on}, transport)


async def disconnect(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Off the tailnet, still signed in: connecting again needs no new sign-in while its key
    is valid. Kept (the file) so a restart doesn't undo it."""
    await _running(settings, False, transport)
    await asyncio.to_thread(_down(settings).touch)


async def connect(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Back on the tailnet (if its key has expired, it asks to be signed in again)."""
    await asyncio.to_thread(_down(settings).unlink, missing_ok=True)
    await _running(settings, True, transport)


async def sign_out(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Off the tailnet for good: signed out and its key expired. It then shows as signed out
    on the tailnet's Machines page, where an admin can delete it."""
    await _local(settings, "POST", "logout", transport=transport)
    await asyncio.to_thread(_down(settings).unlink, missing_ok=True)


async def back_up(settings: Settings, wait: float = 20, every: float = 0.5) -> None:
    """Wait (a little) for the container to answer again. Its start-up program exits when
    tailscaled leaves the running state (a disconnect or a sign-out), so Docker restarts it,
    and its socket is gone for a few seconds."""
    loop = asyncio.get_running_loop()
    until = loop.time() + wait
    while loop.time() < until:
        if available(settings):
            try:
                await status(settings)
                return
            except TailscaleError:
                pass
        await asyncio.sleep(every)


async def keep_down(
    settings: Settings, found: Status, transport: httpx.AsyncBaseTransport | None = None
) -> Status:
    """Disconnected by an admin, but running again (its container started up again): off
    again. Gives how it is now."""
    if disconnected(settings) and found.state in ("Running", "Starting"):
        try:
            await _running(settings, False, transport)
        except TailscaleError:
            return found
        return Status(
            state="Stopped", name=found.name, login_url=None, https=found.https,
            funnel_allowed=found.funnel_allowed,
        )  # fmt: skip
    return found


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


async def watch_down(settings: Settings, every: float = 60) -> None:
    """While an admin has it disconnected: every so often, off again if its container came
    back up connected (a restart signs it in again). Runs for the web app's life."""
    while True:
        await asyncio.sleep(every)
        if not (disconnected(settings) and available(settings)):
            continue
        try:
            await keep_down(settings, await status(settings))
        except TailscaleError:
            pass


def health(found: Status, *, serve: bool, funnel: bool) -> tuple[str, str]:
    """How it's doing, for Home → Status and admins' notifications: a state (ok, warning,
    error) and what to say."""
    if found.state == "Stopped":
        return "off", "Disconnected (Settings → Admin → Tailscale connects it again)"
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
        return "ok", "Connected; not serving Humpback"
    return "ok", found.url or "Connected"
