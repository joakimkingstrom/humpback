"""Settings → About → Jobs: every kind of job in one list, and what a waiting one waits for."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback.db import get_sessionmaker
from humpback.db.models import FileScan, LibraryConnection, TagChange, TagChangeSet
from tests.fakes import FakePlex
from tests.own import owner_with_own_library, signed_in


@pytest.mark.db
async def test_jobs_and_what_they_wait_for(app: FastAPI, plex: FakePlex) -> None:
    from humpback.worker import enqueue_duplicates, enqueue_file_scan

    owner, _ = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(
            select(LibraryConnection.library_id).where(LibraryConnection.is_owner)
        )
        dupes = FileScan(library_id=library_id, kind="dupes", status="running", params={})
        scan = FileScan(library_id=library_id, kind="scan", status="queued", params={})
        db.add_all([dupes, scan])
        await db.commit()
        await enqueue_duplicates(dupes)
        await enqueue_file_scan(scan)
        # The worker took the duplicates job: it holds the music folder's lock.
        worker_id = await db.scalar(
            text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
        )
        await db.execute(
            text(
                "UPDATE procrastinate_jobs SET status = 'doing', worker_id = :worker "
                "WHERE task_name = 'humpback.worker.find_duplicates'"
            ),
            {"worker": worker_id},
        )
        await db.execute(
            text(
                "INSERT INTO procrastinate_events (job_id, type) SELECT id, 'started' "
                "FROM procrastinate_jobs WHERE task_name = 'humpback.worker.find_duplicates'"
            )
        )
        await db.commit()
        dupes_id, scan_id = dupes.id, scan.id

    jobs = (await owner.get("/api/jobs")).json()
    assert [(j["kind"], j["id"], j["status"]) for j in jobs["active"]] == [
        ("files", dupes_id, "running"),
        ("files", scan_id, "queued"),
    ]
    running, waiting = jobs["active"]
    assert running["what"] == "Finding duplicate files" and running["stoppable"] is True
    assert waiting["what"] == "Reading the music files' tags"
    assert waiting["waiting_for"]["what"] == "Finding duplicate files"
    assert waiting["waiting_for"]["since"] is not None

    # The worker stops (killed mid-job): its job keeps the lock until the queue closes it.
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE procrastinate_workers SET last_heartbeat = now() - interval '3 minutes'")
        )
        await db.commit()
    waiting = (await owner.get("/api/jobs")).json()["active"][1]
    assert waiting["waiting_for"] == {
        "what": "Finding duplicate files, left unfinished by a worker that stopped"
        " (it's cleared within 5 minutes)",
        "since": None,
    }
    # Someone else sees none of it (it's the owner's server).
    friend = await signed_in(app, "friend", admin=owner)
    others = (await friend.get("/api/jobs")).json()
    assert not any(j["kind"] == "files" for j in others["active"] + others["finished"])


@pytest.mark.db
async def test_the_small_scans_say_what_they_do(app: FastAPI, plex: FakePlex) -> None:
    """The scans of the folders that changed (humpback.tags.look) have a name of their own."""
    from humpback.tags.look import KIND

    owner, _ = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(
            select(LibraryConnection.library_id).where(LibraryConnection.is_owner)
        )
        small = FileScan(library_id=library_id, kind=KIND, status="succeeded", params={})
        db.add(small)
        await db.commit()
        small_id = small.id

    jobs = (await owner.get("/api/jobs")).json()
    (found,) = [j for j in jobs["finished"] if (j["kind"], j["id"]) == ("files", small_id)]
    assert found["what"] == "Reading new and changed folders"


@pytest.mark.db
async def test_jobs_a_stopped_worker_left_running_are_closed(app: FastAPI, plex: FakePlex) -> None:
    """A restart cuts a job off: its own record says "running" (or, once asked to stop,
    "stopping") for ever unless something closes it. Jobs a worker still runs are left alone,
    however long since they last moved on."""
    import datetime as dt

    from humpback.job_list import close_abandoned
    from humpback.worker import enqueue_file_scan

    await owner_with_own_library(app)
    long_ago = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=20)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(
            select(LibraryConnection.library_id).where(LibraryConnection.is_owner)
        )
        cut_off = TagChangeSet(
            library_id=library_id, description="Identified by sound: 2 files", status="running",
            stop_requested="stop", updated_at=long_ago,
        )  # fmt: skip
        fresh = TagChangeSet(library_id=library_id, description="Just started", status="running")
        db.add_all([cut_off, fresh])
        await db.flush()
        db.add_all(
            [
                TagChange(change_set_id=cut_off.id, path="a.flac", field="title", status="applied"),
                TagChange(change_set_id=cut_off.id, path="b.flac", field="title"),
            ]
        )
        gone = FileScan(library_id=library_id, kind="identify", status="running", params={},
                        updated_at=long_ago)  # fmt: skip
        busy = FileScan(library_id=library_id, kind="scan", status="running", params={},
                        updated_at=long_ago)  # fmt: skip
        db.add_all([gone, busy])
        await db.commit()
        # The scan is still with a worker (reading pictures, say, between saves).
        await enqueue_file_scan(busy)
        await db.execute(
            text(
                "UPDATE procrastinate_jobs SET status = 'doing' "
                "WHERE task_name = 'humpback.worker.scan_music_files'"
            )
        )
        await db.commit()

        closed = await close_abandoned(db)
        assert sorted(closed) == sorted([f"files {gone.id}", f"edits {cut_off.id}"])
        for job in (cut_off, fresh, gone, busy):
            await db.refresh(job)
        # What was written stays; the rest is marked as not written.
        assert (cut_off.status, cut_off.error) == (
            "partial",
            "Interrupted (the worker stopped): 1 change was not written.",
        )
        assert (gone.status, gone.finished_at is not None) == ("failed", True)
        assert fresh.status == busy.status == "running"
        statuses = await db.scalars(
            select(TagChange.status).where(TagChange.change_set_id == cut_off.id)
        )
        assert sorted(statuses) == ["applied", "failed"]
