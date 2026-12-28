from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

__all__ = ["BackupFolder", "BackupIn", "BackupOut", "BackupSizes", "BackupsOut"]


class BackupIn(BaseModel):
    folder: str | None = Field(
        default=None,
        description="The music folder to put it in (in `.humpback-backup`); none: to download",
    )
    covers: bool = Field(
        default=True, description="With the large covers that the music files hold"
    )


class BackupOut(BaseModel):
    id: int
    name: str = Field(description="The file's name")
    folder: str | None = Field(description="The folder it's in; none: it's to download")
    covers: bool
    status: Literal["queued", "running", "done", "failed", "deleting"]
    step: Literal["database", "files", "check"] | None
    done: int = Field(description="How far the step is, in bytes, of `total`")
    total: int
    size: int | None
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    kept_until: dt.datetime | None = Field(description="When one to download is deleted")


class BackupFolder(BaseModel):
    path: str
    name: str


class BackupsOut(BaseModel):
    backups: list[BackupOut] = Field(description="The latest first")
    folders: list[BackupFolder] = Field(description="The music folders one can be put in")


class BackupSizes(BaseModel):
    """About how large a backup gets, in bytes."""

    database: int
    files: int = Field(description="With the covers")
    covers: int = Field(description="The large covers that can be left out")
