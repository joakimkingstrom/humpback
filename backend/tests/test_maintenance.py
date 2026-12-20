"""The daily clean-up: the job queue's history, old records of finished tasks, and edits
to music files once they're too old to undo."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import maintenance, worker
from humpback.db import get_sessionmaker
from humpback.db.models import (
    FileScan,
    Library,
    LibraryConnection,
    SyncRun,
    TagChange,
    TagChangeSet,
)
from tests.fakes import FakePlex
from tests.own import owner_with_own_library


async def test_finished_jobs_leave_the_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    from humpback import worker

    calls: list[dict[str, Any]] = []

    async def delete_old_jobs(**kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(worker.app.job_manager, "delete_old_jobs", delete_old_jobs)
    await maintenance.prune_jobs(worker.app)
    everything = {"include_failed": True, "include_cancelled": True, "include_aborted": True}
    assert calls == [{"nb_hours": 7 * 24}, {"nb_hours": 30 * 24, **everything}]


@pytest.mark.db
async def test_old_task_records_go_but_the_latest_stay(app: FastAPI, plex: FakePlex) -> None:
    await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    old = now - dt.timedelta(days=200)
    async with get_sessionmaker()() as db:
        server = await db.scalar(select(Library))
        assert server is not None

        def scan(kind: str, status: str, at: dt.datetime) -> FileScan:
            return FileScan(
                library_id=server.id, kind=kind, status=status, finished_at=at, updated_at=at
            )

        # One sync run, kept (the latest).
        db.add(
            SyncRun(
                connection_id=await db.scalar(select(LibraryConnection.id)),
                kind="full", trigger="setup", status="succeeded", finished_at=old, updated_at=old,
            )
        )  # fmt: skip
        db.add_all([scan("scan", "succeeded", old) for _ in range(7)])
        await db.flush()
        db.add_all(
            [
                scan("scan", "failed", now),  # recent
                scan("scan", "running", old),  # still running (or stuck): left alone
                scan("lyrics", "succeeded", old),  # the only one of its kind
            ]
        )
        await db.commit()
        removed = await maintenance.prune_records(db)
        await db.commit()
        left = (await db.execute(select(FileScan.kind, FileScan.status))).all()
        runs = await db.scalar(select(SyncRun.id))
    # Scans, newest first: running, failed (recent), then seven old ones: the five latest are
    # kept (running, failed and three old), so four old ones go.
    assert removed == {"file_scans": 4, "sync_runs": 0, "artwork_jobs": 0}
    assert sorted(left) == sorted(
        [("scan", "succeeded")] * 3
        + [("scan", "failed"), ("scan", "running"), ("lyrics", "succeeded")]
    )
    assert runs is not None


@pytest.mark.db
async def test_edits_leave_tag_history_after_90_days(app: FastAPI, plex: FakePlex) -> None:
    await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)

    def days_ago(n: int) -> dt.datetime:
        return now - dt.timedelta(days=n)

    async with get_sessionmaker()() as db:
        server = await db.scalar(select(Library))
        assert server is not None
        edits = {
            "old": ("applied", days_ago(91)),
            "old, some of it failed": ("partial", days_ago(200)),
            "old, failed": ("failed", days_ago(120)),
            "recent": ("applied", days_ago(89)),
            "old, never written": ("queued", days_ago(300)),  # (still waiting: left alone)
        }
        for description, (status, at) in edits.items():
            done = status in ("applied", "partial")
            change_set = TagChangeSet(
                library_id=server.id,
                description=description,
                status=status,
                applied_at=at if done else None,
                updated_at=at,
            )
            db.add(change_set)
            await db.flush()
            db.add(
                TagChange(
                    change_set_id=change_set.id,
                    path="a/b.flac",
                    field="lyrics",
                    old_value=None,
                    new_value="la la la",
                    status="applied",
                )
            )
        await db.commit()

        assert await maintenance.prune_undo_history(db) == 3
        await db.commit()
        left = set(await db.scalars(select(TagChangeSet.description)))
        assert left == {"recent", "old, never written"}
        # What each file held went with its edit.
        changes = list(await db.scalars(select(TagChange.change_set_id)))
        assert len(changes) == 2
        assert await maintenance.prune_undo_history(db) == 0


def test_every_task_keeps_its_name() -> None:
    """Jobs waiting in the queue are found by their task's name: each is
    `humpback.worker.<function>` wherever in humpback.worker it lives, as when they all lived
    in one file."""
    ours = {name: task for name, task in worker.app.tasks.items() if "procrastinate" not in name}
    assert len(ours) > 70
    for name, task in ours.items():
        assert name == f"humpback.worker.{task.func.__name__}"
