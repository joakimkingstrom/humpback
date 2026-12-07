"""Spike for the fat clients' pivot: can a player get everything it plays straight from Plex?

Read-only, apart from the short conversions it starts (and stops). Answers:
  1. Which addresses plex.tv lists for the server, and which answer, with CORS for a page
     elsewhere (Play's sound goes through Web Audio, which needs it).
  2. Whether Plex gives a short-lived (delegation) token, and whether that token reads
     metadata and plays files.
  3. Whether a file comes in byte ranges (seeking) with CORS.
  4. Plex's own conversions: what each comes out as (MP3 at 320 and 128, an ALAC file, a
     hi-res file, and FLAC asked for outright), whether they can be read in ranges (seeking)
     or need restarting at an offset, and how soon the first bytes come.

Usage (from backend/), with a plex.tv account token in the environment (never printed):
  PLEX_TOKEN=xxxx uv run python scripts/spikes/plex_direct_probe.py --json direct-report.json

Only counts, kinds, statuses and headers are printed: no addresses' hosts beyond their
kind, no titles, no tokens.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from typing import Any

import httpx

ORIGIN = "https://plekstender.example.com"
CLIENT = f"plekstender-probe-{uuid.uuid4().hex[:8]}"
HEADERS = {
    "Accept": "application/json",
    "X-Plex-Product": "Plekstender",
    "X-Plex-Client-Identifier": CLIENT,
    "X-Plex-Platform": "Chrome",
    "X-Plex-Device": "Browser",
}
TIMEOUT = httpx.Timeout(15, connect=4)


def kind_of(c: dict[str, Any]) -> str:
    uri = str(c.get("uri", ""))
    where = "relay" if c.get("relay") else "local" if c.get("local") else "remote"
    host = "plex.direct" if ".plex.direct" in uri else "custom"
    return f"{where}/{c.get('protocol')}/{host}"


def cors(resp: httpx.Response) -> dict[str, Any]:
    h = resp.headers
    return {
        "status": resp.status_code,
        "allow_origin": h.get("access-control-allow-origin"),
        "allow_credentials": h.get("access-control-allow-credentials"),
        "expose": h.get("access-control-expose-headers"),
    }


def head_of(resp: httpx.Response) -> dict[str, Any]:
    h = resp.headers
    return {
        **cors(resp),
        "type": h.get("content-type"),
        "length": h.get("content-length"),
        "ranges": h.get("accept-ranges"),
        "content_range": h.get("content-range"),
    }


def read_some(
    http: httpx.Client, url: str, params: dict[str, Any], headers: dict[str, str], n: int
) -> dict[str, Any]:
    started = time.monotonic()
    try:
        with http.stream("GET", url, params=params, headers=headers, timeout=TIMEOUT) as resp:
            got = 0
            first = None
            for chunk in resp.iter_bytes():
                if first is None:
                    first = round(time.monotonic() - started, 2)
                got += len(chunk)
                if got >= n:
                    break
            out = head_of(resp)
            out |= {"first_bytes_s": first, "read": got}
            return out
    except httpx.HTTPError as exc:
        return {"error": type(exc).__name__}


def pick_tracks(http: httpx.Client, base: str, token: str, section: str) -> dict[str, str]:
    """A track of each kind: FLAC at CD quality, hi-res FLAC, ALAC, MP3 (rating keys)."""
    resp = http.get(
        f"{base}/library/sections/{section}/all",
        params={"type": 10, "X-Plex-Container-Start": 0, "X-Plex-Container-Size": 400},
        headers=HEADERS | {"X-Plex-Token": token},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    picks: dict[str, str] = {}
    for t in resp.json().get("MediaContainer", {}).get("Metadata", []):
        media = (t.get("Media") or [{}])[0]
        codec, container = media.get("audioCodec"), media.get("container")
        rate = media.get("audioSamplingRate") or 0
        if codec == "flac":
            kind = "flac_hires" if int(rate) > 48000 else "flac_cd"
        elif codec == "alac":
            kind = "alac"
        elif codec == "mp3":
            kind = "mp3"
        else:
            kind = f"{container}/{codec}"
        picks.setdefault(kind, str(t["ratingKey"]))
    return picks


def part_of(http: httpx.Client, base: str, token: str, key: str) -> str | None:
    resp = http.get(
        f"{base}/library/metadata/{key}", headers=HEADERS | {"X-Plex-Token": token}, timeout=TIMEOUT
    )
    if resp.is_error:
        return None
    meta = (resp.json().get("MediaContainer", {}).get("Metadata") or [{}])[0]
    part = ((meta.get("Media") or [{}])[0].get("Part") or [{}])[0]
    return part.get("key")


def conversion(
    http: httpx.Client, base: str, token: str, key: str, bitrate: int, extra: str | None = None
) -> dict[str, Any]:
    """Plex's universal transcoder for music, as a browser would ask for it."""
    session = uuid.uuid4().hex
    params: dict[str, Any] = {
        "path": f"/library/metadata/{key}",
        "mediaIndex": 0,
        "partIndex": 0,
        "protocol": "http",
        "directPlay": 0,
        "directStream": 0,
        "hasMDE": 1,
        "musicBitrate": bitrate,
        "session": session,
        "X-Plex-Session-Identifier": session,
        "X-Plex-Token": token,
        "X-Plex-Client-Identifier": CLIENT,
        "X-Plex-Product": "Plekstender",
        "X-Plex-Platform": "Chrome",
    }
    if extra:
        params["X-Plex-Client-Profile-Extra"] = extra
    out: dict[str, Any] = {}
    dec = http.get(
        f"{base}/music/:/transcode/universal/decision",
        params=params,
        headers={"Accept": "application/json", "Origin": ORIGIN},
        timeout=TIMEOUT,
    )
    out["decision"] = cors(dec)
    if dec.is_success:
        mc = dec.json().get("MediaContainer", {})
        streams = [
            {"codec": s.get("codec"), "bitrate": s.get("bitrate"), "decision": s.get("decision")}
            for m in mc.get("Metadata", [{}])[0].get("Media", [])
            for p in m.get("Part", [])
            for s in p.get("Stream", [])
            if s.get("streamType") == 2
        ]
        out["decision"] |= {
            "general": f"{mc.get('generalDecisionCode')} {mc.get('generalDecisionText')}",
            "audio": streams,
        }
    url = f"{base}/music/:/transcode/universal/start.mp3"
    out["start"] = read_some(http, url, params, {"Origin": ORIGIN}, 256 * 1024)
    out["range_later"] = read_some(
        http, url, params, {"Origin": ORIGIN, "Range": "bytes=2000000-"}, 16 * 1024
    )
    out["offset_60"] = read_some(http, url, params | {"offset": 60}, {"Origin": ORIGIN}, 16 * 1024)
    http.get(
        f"{base}/music/:/transcode/universal/stop",
        params={"session": session, "X-Plex-Token": token},
        timeout=TIMEOUT,
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", help="the server's name (default: the first one you own)")
    ap.add_argument("--json", help="write the report here")
    args = ap.parse_args()
    account = os.environ.get("PLEX_TOKEN")
    if not account:
        print("PLEX_TOKEN isn't set", file=sys.stderr)
        return 2
    report: dict[str, Any] = {}
    with httpx.Client(follow_redirects=False) as http:
        res = http.get(
            "https://clients.plex.tv/api/v2/resources",
            params={"includeHttps": 1, "includeRelay": 1, "includeIPv6": 1},
            headers=HEADERS | {"X-Plex-Token": account},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        servers = [r for r in res.json() if "server" in (r.get("provides") or "")]
        server = next(
            (s for s in servers if s.get("name") == args.server)
            if args.server
            else (s for s in servers if s.get("owned")),
            None,
        )
        if server is None:
            print("No such server", file=sys.stderr)
            return 1
        token = server["accessToken"]
        report["server"] = {"version": server.get("productVersion"), "owned": server.get("owned")}

        # 1. The addresses, and which answer with CORS.
        answered: list[str] = []
        report["connections"] = []
        for c in server.get("connections", []):
            entry: dict[str, Any] = {"kind": kind_of(c)}
            if not c.get("relay"):
                started = time.monotonic()
                try:
                    r = http.get(
                        f"{c['uri']}/identity",
                        headers={"Accept": "application/json", "Origin": ORIGIN},
                        timeout=httpx.Timeout(4),
                    )
                    entry |= cors(r) | {"seconds": round(time.monotonic() - started, 2)}
                    if r.is_success:
                        answered.append(c["uri"])
                except httpx.HTTPError as exc:
                    entry["error"] = type(exc).__name__
            report["connections"].append(entry)
        if not answered:
            print(json.dumps(report, indent=1))
            print("No address answered from here", file=sys.stderr)
            return 1
        base = answered[0]
        report["using"] = kind_of(next(c for c in server["connections"] if c["uri"] == base))

        # 2. The short-lived token.
        d = http.get(
            f"{base}/security/token",
            params={"type": "delegation", "scope": "all"},
            headers=HEADERS | {"X-Plex-Token": token},
            timeout=TIMEOUT,
        )
        transient = d.json().get("MediaContainer", {}).get("token") if d.is_success else None
        report["delegation"] = {"status": d.status_code, "got": bool(transient)}
        use = transient or token

        sections = http.get(
            f"{base}/library/sections", headers=HEADERS | {"X-Plex-Token": use}, timeout=TIMEOUT
        )
        report["delegation"]["reads_sections"] = sections.status_code
        music = [
            s["key"]
            for s in sections.json().get("MediaContainer", {}).get("Directory", [])
            if s.get("type") == "artist"
        ]
        picks = pick_tracks(http, base, use, music[0])
        report["kinds_found"] = sorted(picks)

        # 3. A file in ranges, with CORS, by the short-lived token.
        report["files"] = {}
        for kind, key in picks.items():
            part = part_of(http, base, use, key)
            if not part:
                report["files"][kind] = {"error": "no part"}
                continue
            url = f"{base}{part}"
            q = {"X-Plex-Token": use}
            report["files"][kind] = {
                "start": read_some(
                    http, url, q, {"Origin": ORIGIN, "Range": "bytes=0-65535"}, 65536
                ),
                "middle": read_some(
                    http, url, q, {"Origin": ORIGIN, "Range": "bytes=1000000-1065535"}, 65536
                ),
                "preflight": cors(
                    http.request(
                        "OPTIONS",
                        url,
                        params=q,
                        headers={
                            "Origin": ORIGIN,
                            "Access-Control-Request-Method": "GET",
                            "Access-Control-Request-Headers": "range",
                        },
                        timeout=TIMEOUT,
                    )
                ),
            }

        # 4. Plex's conversions.
        report["conversions"] = {}
        for kind in ("flac_cd", "flac_hires", "alac", "mp3"):
            if kind not in picks:
                continue
            key = picks[kind]
            report["conversions"][f"{kind}@320"] = conversion(http, base, use, key, 320)
            if kind == "flac_cd":
                report["conversions"][f"{kind}@128"] = conversion(http, base, use, key, 128)
                report["conversions"][f"{kind}->flac"] = conversion(
                    http,
                    base,
                    use,
                    key,
                    1411,
                    "add-transcode-target(type=musicProfile&context=streaming&protocol=http"
                    "&container=flac&audioCodec=flac)",
                )
                report["conversions"][f"{kind}->aac"] = conversion(
                    http,
                    base,
                    use,
                    key,
                    256,
                    "add-transcode-target(type=musicProfile&context=streaming&protocol=http"
                    "&container=mp4&audioCodec=aac)",
                )
    text = json.dumps(report, indent=1)
    if args.json:
        with open(args.json, "w") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
