"""How fast this machine is, for a server with no analyser of its own (humpback-sonic times
itself: sonic_settings.BENCHMARK_FILE).

A fixed piece of work of the kind the analyser does (the spectra of half a minute of sound,
then a layer of sums over them, like a model's), timed on one core in the worker. Measured
beside the analyser's own timing on one machine, it stands for what the analyser's quick
level would take a track here: CALIBRATION is that ratio. Kept for the other containers to
read, and measured again now and then (a server moves to other hardware).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import time
from typing import Any

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import get_instance_value, put_instance_value

KEY = "cpu_probe"
AGAIN = dt.timedelta(days=7)
# The analyser's quick level, seconds a track on one core, over the probe's seconds: both
# measured on the same machine (14 Dec 2026, an 8-core VM: the analyser's 0.986 s a track,
# the probe's 0.434 s). Rough: what it's for is telling a slow machine from a fast one.
CALIBRATION = 2.27
RATE = 16_000
SECONDS = 30  # (the quick level puts the loudest half-minute through its models)
WINDOW = 512
HOP = 256


def probe(rounds: int = 3) -> float:
    """Seconds the work takes on one core (the quickest of `rounds`: what else the machine
    is doing only slows it)."""
    rng = np.random.default_rng(1)
    sound = rng.standard_normal(RATE * SECONDS).astype(np.float32)
    weights = rng.standard_normal((WINDOW // 2 + 1, 96)).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(sound, WINDOW)[::HOP]
    hann = np.hanning(WINDOW).astype(np.float32)
    best = float("inf")
    for _ in range(rounds):
        start = time.perf_counter()
        for _ in range(32):
            spectra = np.log1p(np.abs(np.fft.rfft(frames * hann, axis=1)))
            # (einsum without `optimize` is numpy's own loop: one core, whatever BLAS does.)
            layer = np.einsum("fk,kc->fc", spectra.astype(np.float32), weights)
            np.maximum(layer, 0, out=layer)
        best = min(best, time.perf_counter() - start)
    return best


def _cores() -> int:
    """The cores this process may use (a container's share, where it has one)."""
    return os.process_cpu_count() or 1


async def measure(db: AsyncSession) -> dict[str, Any]:
    """Time the work here and keep it. The caller commits."""
    seconds = await asyncio.to_thread(probe)
    cores = _cores()
    jobs = max(1, cores // 2)  # (as the analyser starts: half the cores)
    found = {
        "at": dt.datetime.now(dt.UTC).isoformat(),
        "probe": round(seconds, 4),
        "cores": cores,
        "jobs": jobs,
        # The analyser's quick level here, seconds a track with `jobs` at once.
        "seconds_a_track": round(seconds * CALIBRATION / jobs, 3),
    }
    await put_instance_value(db, KEY, found)
    return found


async def found(db: AsyncSession) -> dict[str, Any] | None:
    kept = await get_instance_value(db, KEY)
    return kept if isinstance(kept, dict) and "seconds_a_track" in kept else None


async def due(db: AsyncSession, now: dt.datetime | None = None) -> bool:
    kept = await found(db)
    if kept is None:
        return True
    try:
        at = dt.datetime.fromisoformat(str(kept["at"]))
    except ValueError:
        return True
    return (now or dt.datetime.now(dt.UTC)) - at > AGAIN
