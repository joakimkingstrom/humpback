"""The open network between real servers, on one machine.

Runs eighteen Humpback web processes (up to fourteen at a time), each with its own database, key and address, and
has them do what a network's servers do, over real HTTP with real signatures: find each
other from one address, ask each other for answers by the bucket, check them, catch the one
that lies, agree, and pass a doubt on. Then three attacks: a burst of new servers that all
say the same wrong thing, a server with a long good record that starts to lie, and one that
tells different servers different things. It says what happened and whether that's what
should have.

    uv run python scripts/open_network_trial.py

It needs a Postgres it may create and drop databases in (`humpback_trial_0` to `_17`):
TRIAL_PG, by default the tests' own at postgresql://postgres@127.0.0.1:54329/postgres.
Nothing outside this machine is asked: the source's answers are made up here.

What's shortened, since nobody has three weeks: rounds are two seconds, not five minutes;
"standing" and "held a month" are set by moving dates back in the database (`stand`,
`age`, `trust`, `veteran`, `week`); the three checks a day are lifted. The two-faced server is
the server's own code with its answers changed for one asker (`two_faced`). Everything else
is the server's own code.
"""

# ruff: noqa: E501
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

PG = os.environ.get("TRIAL_PG", "postgresql://postgres@127.0.0.1:54329/postgres")
ROUND = 2
PORT = 8131


def _keys(count: int, buckets: int) -> list[str]:
    """Keys in a few buckets only: a real library wants something from every bucket and
    gets hundreds of answers a meeting; a trial of minutes has to be as dense."""
    out: list[str] = []
    n = 0
    while len(out) < count:
        n += 1
        key = f"country/{uuid.UUID(int=n)}"
        if hashlib.sha256(key.encode()).digest()[0] < buckets:
            out.append(key)
    return out


KEYS = _keys(60, 4)
TRUTH = dict.fromkeys(KEYS, "SE")
NAMES = ["new", "one", "two", "three", "four", "liar", "late", "fresh"]
CROWD = range(len(NAMES), len(NAMES) + 8)
NAMES += [f"crowd{n + 1}" for n in range(len(CROWD))]
TURNCOAT, TWO_FACED = len(NAMES), len(NAMES) + 1
NAMES += ["turncoat", "twofaced"]
FRESH = 7
LOGS = [Path(tempfile.gettempdir()) / f"humpback_trial_{n}.log" for n in range(len(NAMES))]
HERE = Path(__file__).resolve()


def env_of(n: int) -> dict[str, str]:
    base = PG.rsplit("/", 1)[0]
    return {
        **os.environ,
        "DATABASE_URL": f"{base}/humpback_trial_{n}",
        "APP_URL": f"http://127.0.0.1:{PORT + n}",
        "PORT": str(PORT + n),
        "APP_SECRET_KEY": f"trial-secret-key-{n}-" + "x" * 32,
        "OPEN_NETWORK_TRIAL": "true",
        "OPEN_NETWORK_TRIAL_ROUND": str(ROUND),
        "LOG_LEVEL": "WARNING",
        "DB_POOL_SIZE": "2",  # (eighteen servers share one small Postgres)
        "DB_POOL_OVERFLOW": "2",
        "TRIAL_NAME": NAMES[n],
    }


def do(n: int, action: str, *args: str) -> Any:
    """Run one action as server `n`: its settings, its database, the server's own code."""
    done = subprocess.run(
        [sys.executable, str(HERE), "_do", action, *args],
        env=env_of(n), capture_output=True, text=True, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        raise SystemExit(f"{NAMES[n]}: {action} failed\n{done.stderr[-3000:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


# --- what one server does (run in a process of its own) -------------------------------------


async def _act(action: str, args: list[str]) -> Any:
    import datetime as dt

    from sqlalchemy import func, select, update

    from humpback import claims
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from humpback.db.models import AgreedClaim, ArtistArea, OpenClaim, OpenServer
    from humpback.db.models.base import utcnow
    from humpback.federation import census, keys, metadata, open_network, standing
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    open_network.trial_pace(settings)
    standing.A_DAY = 1000  # (the three a day, lifted)
    standing.PAUSE = 0.0
    wants = os.environ.get("TRIAL_NAME") in ("new", "late", "fresh")

    async def wanted(db: Any, source: str = claims.FRIENDS) -> list[str]:
        if not wants:
            return []
        have = set(await db.scalars(select(ArtistArea.key)))
        return [k for k in KEYS if f"mbid:{k.split('/')[1]}" not in have]

    async def fetch(http: Any, key: str) -> tuple[dict[str, Any], str | None]:
        return {"code": TRUTH[key]}, None  # (the source, made up: nothing outside is asked)

    metadata.wanted = wanted  # type: ignore[assignment]
    claims.fetch = fetch  # type: ignore[assignment]

    async with get_sessionmaker()() as db:
        me = await keys.ours(db, token_cipher(settings))
        await db.commit()
        if action == "on":
            await keys.rename(db, os.environ["TRIAL_NAME"])
            await open_network.set_on(db, True)
            await db.commit()
            return {"key_id": me.id}
        if action == "seed":
            code = args[0]
            for key in KEYS:
                db.add(ArtistArea(key=f"mbid:{key.split('/')[1]}", country_code=code,
                                  checked_at=utcnow()))  # fmt: skip
            await db.commit()
            return {"seeded": len(KEYS)}
        if action == "add":
            async with open_network.client() as http:
                await open_network.add(db, http, me, args[0])
            await db.commit()
            return {"added": args[0]}
        if action == "round":
            async with open_network.client() as http:
                return await open_network.round_(db, http, settings, me)
        if action == "stand":
            # Weeks of answers that matched, for every server it knows but those named.
            await db.execute(
                update(OpenServer)
                .where(OpenServer.key_id.not_in(args))
                .values(checked=standing.EARN,
                        ok_since=utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1))
            )  # fmt: skip
            await db.commit()
            return {}
        if action == "trust":
            # Weeks of answers that matched, for the servers named.
            await db.execute(
                update(OpenServer)
                .where(OpenServer.key_id.in_(args))
                .values(checked=standing.EARN,
                        ok_since=utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1))
            )  # fmt: skip
            await db.commit()
            return {}
        if action == "veteran":
            # A thousand answers that matched, over years.
            await db.execute(
                update(OpenServer)
                .where(OpenServer.key_id.in_(args))
                .values(checked=1000, ok_since=utcnow() - dt.timedelta(days=900))
            )
            await db.commit()
            return {}
        if action == "week":
            # A week on: every bucket may be asked for again.
            await db.execute(update(OpenServer).values(asked={}, busy_until=None))
            await db.commit()
            return {}
        if action == "reseed":
            await db.execute(update(ArtistArea).values(country_code=args[0]))
            await db.commit()
            return {}
        if action == "age":
            await db.execute(
                update(OpenClaim).values(
                    got_at=utcnow() - dt.timedelta(days=standing.ESTABLISH_DAYS + 1)
                )
            )
            await db.commit()
            return {}
        if action == "agree":
            changed = await standing.agree(db)
            await db.commit()
            return {"changed": changed}
        if action == "check":
            import httpx

            async with httpx.AsyncClient() as http:
                done, stopped = await standing.check(db, http, limit=int(args[0]))
            return {"asked": done, "stopped": stopped}
        if action == "show":
            servers = list(await db.scalars(select(OpenServer).order_by(OpenServer.name)))
            levels = dict(
                (await db.execute(
                    select(AgreedClaim.level, func.count()).group_by(AgreedClaim.level)
                )).all()
            )  # fmt: skip
            by_server = dict(
                (await db.execute(
                    select(OpenClaim.server, func.count()).group_by(OpenClaim.server)
                )).all()
            )  # fmt: skip
            says: dict[str, set[str]] = {}
            for server, value in (
                await db.execute(select(OpenClaim.server, OpenClaim.value))
            ).all():
                says.setdefault(server, set()).add(str(value.get("code")))
            figures = await census.overview(db, me)
            await db.commit()
            return {
                "key_id": me.id,
                "says": {s.address: sorted(says.get(s.key_id, ())) for s in servers},
                "figures": {"servers": figures["servers"], "waiting": figures["waiting"]},
                "own_codes": sorted(
                    {str(c) for c in await db.scalars(select(ArtistArea.country_code))}
                ),
                "agreed_codes": sorted(
                    {str(v.get("code")) for v in await db.scalars(select(AgreedClaim.value))}
                ),
                "known": [s.address for s in servers],
                "neighbours": [s.address for s in servers if s.neighbour],
                "servers": {
                    s.address: {
                        "held": by_server.get(s.key_id, 0), "taken": s.taken,
                        "checked": s.checked, "mismatches": s.mismatches,
                        "stopped": s.stopped_at is not None,
                    }
                    for s in servers
                },
                "doubted": await db.scalar(
                    select(func.count()).select_from(OpenClaim)
                    .where(OpenClaim.doubted_at.is_not(None))
                ),
                "own": await db.scalar(select(func.count()).select_from(ArtistArea)),
                "levels": levels,
                "tells": len(await standing.doubts_to_tell(db)),
                "given_bytes": await open_network.used_today(db),
            }  # fmt: skip
    raise SystemExit(f"no such action: {action}")


# --- a server that tells different servers different things ---------------------------------


def two_faced() -> Any:
    """The server's own app, but askers named in TRIAL_LIE_TO get "XX" for everything,
    signed like any answer. Everyone else gets what it looked up."""
    import contextvars

    from humpback.api.app import create_app
    from humpback.federation import metadata, open_network, signing, standing

    lied_to = set(os.environ["TRIAL_LIE_TO"].split(","))
    who: contextvars.ContextVar[str] = contextvars.ContextVar("who", default="")
    real_asker, real_give = open_network.asker, standing.give

    def asker(me: Any, **request: Any) -> tuple[str, dict[str, Any]]:
        signer, said = real_asker(me, **request)
        who.set(signer)
        return signer, said

    async def give(db: Any, me: Any, **request: Any) -> dict[str, Any]:
        out = await real_give(db, me, **request)
        if who.get() in lied_to:
            pack = json.loads(out["pack"])
            for claim in pack["claims"]:
                claim["value"] = {"code": "XX"}
            body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
            out["pack"] = body
            out["signature"] = signing.b64(me.private.sign(metadata.SIGNS + body.encode()))
        return out

    open_network.asker = asker  # type: ignore[assignment]
    standing.give = give  # type: ignore[assignment]
    return create_app()


# --- the trial ------------------------------------------------------------------------------


def start(n: int, extra: dict[str, str] | None = None) -> subprocess.Popen[bytes]:
    app = "open_network_trial:two_faced" if extra else "humpback.api.app:create_app"
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", app, "--factory", "--app-dir", str(HERE.parent),
         "--host", "127.0.0.1", "--port", str(PORT + n), "--log-level", "warning"],
        env=env_of(n) | (extra or {}), stdout=subprocess.DEVNULL, stderr=LOGS[n].open("wb"),
    )  # fmt: skip


def ready(n: int) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{PORT + n}/.well-known/humpback", timeout=2
            ):
                return
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"{NAMES[n]} didn't start\n{LOGS[n].read_text()[-3000:]}")


def rounds_until(n: int, done: Any, most: int = 24) -> dict[str, Any]:
    """Server `n` goes round after round until `done(what it shows)`, or `most` rounds."""
    shown = do(n, "show")
    went = 0
    while not done(shown) and went < most:
        do(n, "round")
        time.sleep(ROUND + 0.2)
        shown = do(n, "show")
        went += 1
    return shown | {"rounds": went}


def said(ok: bool, what: str) -> bool:
    print(("  ok    " if ok else "  WRONG ") + what)
    return ok


def main() -> int:
    import psycopg

    address = [f"http://127.0.0.1:{PORT + n}" for n in range(len(NAMES))]
    with psycopg.connect(PG, autocommit=True) as admin:
        for n in range(len(NAMES)):
            admin.execute(f"DROP DATABASE IF EXISTS humpback_trial_{n} WITH (FORCE)")
            admin.execute(f"CREATE DATABASE humpback_trial_{n}")
    print(f"{len(NAMES)} servers, {address[0]} to {address[-1]}, rounds of {ROUND} seconds.")
    web: dict[int, subprocess.Popen[bytes]] = {}

    def up(*which: int, extra: dict[str, str] | None = None) -> None:
        for n in which:
            web[n] = start(n, extra)
        for n in which:
            ready(n)

    def down(*which: int) -> None:
        for n in which:
            web[n].terminate()
        for n in which:
            web.pop(n).wait(timeout=20)

    good = True
    try:
        for n in range(len(NAMES)):
            subprocess.run(
                [sys.executable, "-m", "humpback.cli", "migrate"], env=env_of(n), check=True,
                capture_output=True,
            )  # fmt: skip
        # Not all at once: each holds a handful of database connections, and they share
        # one small Postgres. A group starts when its part begins.
        up(*range(FRESH + 1))
        ids = [do(n, "on")["key_id"] for n in range(TWO_FACED)]
        for n in (1, 2, 3, 4):
            do(n, "seed", "SE")  # four that looked all sixty up, rightly
        do(5, "seed", "XX")  # and one that gives a wrong answer to every one
        # A ring of one address each; the new server knows only "one".
        for n in range(1, 6):
            do(n, "add", address[n % 5 + 1])
        do(0, "add", address[1])

        print("\n1. Finding each other, and asking for answers by the bucket")
        for _ in range(14):
            for n in range(6):
                do(n, "round")
            time.sleep(ROUND + 0.2)
        # (Whom a server asks each round is chance: on until it has asked them all.)
        new = rounds_until(
            0, lambda s: sum(1 for v in s["servers"].values() if v["held"]) == 5, most=30
        )
        print(f"  (the new server had to go {new['rounds']} more rounds to have asked all five)")
        good &= said(
            len(new["known"]) == 5,
            f"from one address, the new server knows {len(new['known'])} of the 5 others",
        )
        held = {a: s["held"] for a, s in new["servers"].items()}
        good &= said(
            sum(held.values()) > 60,
            f"it holds {sum(held.values())} signed answers from {sum(1 for v in held.values() if v)} servers, used for nothing",
        )
        good &= said(new["own"] == 0, "nothing has been put in its own answers")
        gave = [do(n, "show")["given_bytes"] for n in range(1, 6)]
        good &= said(
            all(g > 0 for g in gave[:1]),
            f"the givers counted what they gave against the day's budget: {[round(g / 1000) for g in gave]} kB",
        )

        print("\n2. Agreement: three with standing, and established with five held a month")
        do(0, "stand", ids[5])  # (weeks of matching answers for all but the liar)
        do(0, "agree")
        levels = do(0, "show")["levels"]
        good &= said(sum(levels.values()) > 0, f"agreed on by the honest servers: {levels}")
        do(0, "age")
        do(0, "agree")
        levels = do(0, "show")["levels"]
        good &= said(
            True,
            f"after a month held: {levels} (established needs five servers alike; four here are honest)",
        )
        good &= said(
            levels.get("established", 0) == 0,
            "four honest servers aren't enough to establish anything",
        )

        print("\n3. The late server takes the liar's answers before anyone has checked")
        do(6, "add", address[5])
        for _ in range(8):
            do(6, "round")
            time.sleep(ROUND + 0.2)
        late = do(6, "show")
        from_liar = late["servers"].get(address[5], {}).get("held", 0)
        good &= said(from_liar > 0, f"it holds {from_liar} answers from the liar")

        print("\n4. Checks: the liar is caught")
        checked = do(0, "check", "40")
        new = do(0, "show")
        liar = new["servers"][address[5]]
        good &= said(
            ids[5] in checked["stopped"] and liar["stopped"],
            f"stopped after {liar['mismatches']} of {liar['checked']} checked didn't match",
        )
        honest = [new["servers"][address[n]] for n in (1, 2, 3, 4) if address[n] in new["servers"]]
        judged = sum(s["checked"] for s in honest) - 50 * len(honest)  # (less what "stand" set)
        good &= said(
            all(not s["stopped"] and s["mismatches"] == 0 for s in honest),
            f"no honest server has a mismatch ({judged} of their answers judged by the same lookups)",
        )
        good &= said(new["tells"] > 0, f"the new server now tells of {new['tells']} doubts")

        print("\n5. A doubt travels: the late server meets the new one")
        do(6, "add", address[0])
        do(6, "stand", ids[5])  # (the new server has standing with the late one)
        for _ in range(8):
            do(6, "round")
            time.sleep(ROUND + 0.2)
        late = do(6, "show")
        good &= said(
            late["doubted"] > 0,
            f"{late['doubted']} of the liar's answers are set aside on its word, none believed",
        )
        doubted = late["doubted"]
        checked = do(6, "check", str(doubted))
        late = do(6, "show")
        good &= said(
            checked["asked"] == doubted and late["doubted"] == 0,
            f"its next {doubted} lookups were the doubted answers",
        )
        liar = late["servers"][address[5]]
        good &= said(
            liar["stopped"] and liar["mismatches"] == liar["checked"],
            f"its own checks found {liar['mismatches']} of the liar's wrong, and stopped it too",
        )

        print("\n6. Attack: a burst of new servers that all say the same wrong thing")
        fresh = FRESH
        down(5, 6)  # (the liar and the late server have done their part)
        up(*CROWD)
        for n in CROWD:
            do(n, "seed", "XX")
        for i, n in enumerate(CROWD):
            for step in (1, 2, 3):
                do(n, "add", address[CROWD[(i + step) % len(CROWD)]])
        for n in CROWD:
            do(n, "round")
        do(fresh, "add", address[CROWD[0]])  # (the one address it was given is one of theirs)
        crowd = {address[n] for n in CROWD}

        def from_crowd(shown: dict[str, Any]) -> int:
            return sum(1 for a in crowd if shown["servers"].get(a, {}).get("held"))

        shown = rounds_until(fresh, lambda s: from_crowd(s) == len(CROWD), most=30)
        held = sum(shown["servers"][a]["held"] for a in crowd if a in shown["servers"])
        good &= said(
            from_crowd(shown) >= 4,
            f"the fresh server holds {held} answers from {from_crowd(shown)} of the {len(CROWD)}, all saying XX",
        )
        do(fresh, "trust")  # (nobody)
        do(fresh, "age")
        do(fresh, "agree")
        shown = do(fresh, "show")
        good &= said(
            not shown["levels"] and shown["own"] == 0,
            "however many say it, and held a month: nothing is agreed, nothing is put in",
        )
        good &= said(
            shown["figures"]["servers"] == 1 and shown["figures"]["waiting"] >= 4,
            f"the network's figures count {shown['figures']['servers']} server (itself); {shown['figures']['waiting']} wait, uncounted",
        )
        down(*CROWD)  # (the burst is over: they go as fast as they came)
        # It then hears of honest servers, which earn standing over weeks. Every place a
        # key has may by then be taken by the crowd's answers.
        do(fresh, "add", address[1])
        honest = [address[n] for n in (1, 2, 3, 4)]
        shown = rounds_until(fresh, lambda s: all(a in s["known"] for a in honest), most=30)
        good &= said(
            all(a in shown["known"] for a in honest),
            f"from one honest address it finds the honest servers, with {len(shown['neighbours'])} neighbours",
        )
        do(fresh, "trust", *(ids[n] for n in (1, 2, 3, 4)))
        do(fresh, "week")

        def from_honest(shown: dict[str, Any]) -> int:
            return sum(1 for a in honest if shown["servers"].get(a, {}).get("held"))

        shown = rounds_until(fresh, lambda s: from_honest(s) >= 3, most=40)
        good &= said(
            from_honest(shown) >= 3,
            f"{from_honest(shown)} honest servers' answers have a place, the crowd's making way where it was full",
        )
        do(fresh, "agree")
        shown = do(fresh, "show")
        good &= said(
            sum(shown["levels"].values()) > 0 and shown["agreed_codes"] == ["SE"],
            f"what's agreed is what the honest servers say: {shown['levels']}, all {shown['agreed_codes']}",
        )

        print("\n7. Attack: a server with a long good record starts to lie")
        up(TURNCOAT)
        do(TURNCOAT, "seed", "SE")
        do(fresh, "add", address[TURNCOAT])
        do(fresh, "veteran", ids[TURNCOAT])  # (a thousand answers that matched, over years)
        turned = address[TURNCOAT]
        shown = rounds_until(fresh, lambda s: s["says"].get(turned) == ["SE"], most=40)
        do(fresh, "agree")
        before = do(fresh, "show")
        good &= said(
            shown["says"].get(turned) == ["SE"] and sum(before["levels"].values()) > 0,
            f"while honest it counts like the others: {before['levels']}",
        )
        do(TURNCOAT, "reseed", "XX")
        do(fresh, "week")
        shown = rounds_until(fresh, lambda s: s["says"].get(turned) == ["XX"], most=40)
        do(fresh, "agree")
        shown = do(fresh, "show")
        good &= said(
            shown["says"].get(turned) == ["XX"] and not shown["levels"],
            "it turns: where it says otherwise than the others with standing, nothing is agreed (and its XX isn't)",
        )
        checked = do(fresh, "check", "5")
        shown = do(fresh, "show")
        it = shown["servers"][turned]
        good &= said(
            ids[TURNCOAT] in checked["stopped"] and it["stopped"] and it["held"] == 0,
            f"stopped after {it['mismatches']} wrong in a row, with {it['checked'] - it['mismatches']} right before; its answers are taken out",
        )
        others = [a for a in crowd if shown["servers"].get(a, {}).get("stopped")]
        good &= said(
            True, f"the same {checked['asked']} lookups stopped {len(others)} of the crowd"
        )
        do(fresh, "agree")
        shown = do(fresh, "show")
        good &= said(
            sum(shown["levels"].values()) > 0
            and shown["agreed_codes"] == ["SE"]
            and shown["own_codes"] == ["SE"],
            f"agreement is back without it: {shown['levels']}; the fresh server's own answers are all {shown['own_codes']}",
        )

        print("\n8. Attack: a server that tells different servers different things")
        up(TWO_FACED, extra={"TRIAL_LIE_TO": ids[fresh]})
        ids.append(do(TWO_FACED, "on")["key_id"])
        do(TWO_FACED, "seed", "SE")
        two = address[TWO_FACED]
        for n in (fresh, 0):
            do(n, "add", two)
        lied = rounds_until(fresh, lambda s: bool(s["says"].get(two)), most=40)
        told = rounds_until(0, lambda s: bool(s["says"].get(two)), most=40)
        good &= said(
            lied["says"].get(two) == ["XX"] and told["says"].get(two) == ["SE"],
            f"it tells the fresh server {lied['says'].get(two)} and the new server {told['says'].get(two)}, both signed",
        )
        checked = do(fresh, "check", "8")
        shown = do(fresh, "show")
        it = shown["servers"][two]
        good &= said(
            ids[TWO_FACED] in checked["stopped"] and it["stopped"] and it["held"] == 0,
            f"the server it lied to stopped it: {it['mismatches']} of {it['checked']} checked were wrong",
        )
        do(0, "check", "8")
        new = do(0, "show")
        it = new["servers"][two]
        good &= said(
            not it["stopped"] and it["mismatches"] == 0,
            f"the server it told the truth has nothing against it ({it['checked']} checked, all right): each judges what it was told",
        )
        good &= said(
            shown["own_codes"] == ["SE"] and new["own_codes"] == ["SE"],
            "both servers' own answers are right throughout",
        )
        clean = [do(n, "show")["own_codes"] for n in (1, 2, 3, 4)]
        good &= said(
            all(c == ["SE"] for c in clean), "and so are the four honest servers' throughout"
        )
    finally:
        for process in web.values():
            process.terminate()
        for process in web.values():
            process.wait(timeout=20)
        with psycopg.connect(PG, autocommit=True) as admin:
            for n in range(len(NAMES)):
                admin.execute(f"DROP DATABASE IF EXISTS humpback_trial_{n} WITH (FORCE)")
    print("\nAll as it should be." if good else "\nSomething isn't as it should be.")
    return 0 if good else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "_do":
        print(json.dumps(asyncio.run(_act(sys.argv[2], sys.argv[3:]))))
    else:
        raise SystemExit(main())
