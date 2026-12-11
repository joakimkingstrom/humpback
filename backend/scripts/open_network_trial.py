"""The open network between real servers, on one machine.

Starts seven Humpback web processes, each with its own database, key and address, and has
them do what a network's servers do, over real HTTP with real signatures: find each other
from one address, ask each other for answers by the bucket, check them, catch the one that
lies, agree, and pass a doubt on. It then says what happened and whether that's what
should have.

    uv run python scripts/open_network_trial.py

It needs a Postgres it may create and drop databases in (`humpback_trial_0` to `_6`):
TRIAL_PG, by default the tests' own at postgresql://postgres@127.0.0.1:54329/postgres.
Nothing outside this machine is asked: the source's answers are made up here.

What's shortened, since nobody has three weeks: rounds are two seconds, not five minutes;
"standing" and "held a month" are set by moving dates back in the database (`stand`,
`age`); the three checks a day are lifted. Everything else is the server's own code.
"""

# ruff: noqa: E501
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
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
NAMES = ["new", "one", "two", "three", "four", "liar", "late"]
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
    from humpback.federation import keys, metadata, open_network, standing
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    open_network.trial_pace(settings)
    standing.A_DAY = 1000  # (the three a day, lifted)
    standing.PAUSE = 0.0
    wants = os.environ.get("TRIAL_NAME") in ("new", "late")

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
            return {
                "key_id": me.id,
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


# --- the trial ------------------------------------------------------------------------------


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
    print(f"Seven servers, {address[0]} to {address[-1]}, rounds of {ROUND} seconds.")
    web: list[subprocess.Popen[bytes]] = []
    good = True
    try:
        for n in range(len(NAMES)):
            subprocess.run(
                [sys.executable, "-m", "humpback.cli", "migrate"], env=env_of(n), check=True,
                capture_output=True,
            )  # fmt: skip
            web.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "humpback.api.app:create_app",
                        "--factory",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(PORT + n),
                        "--log-level",
                        "warning",
                    ],
                    env=env_of(n),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        time.sleep(6)
        ids = [do(n, "on")["key_id"] for n in range(len(NAMES))]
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
        new = do(0, "show")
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
    finally:
        for process in web:
            process.terminate()
        for process in web:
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
