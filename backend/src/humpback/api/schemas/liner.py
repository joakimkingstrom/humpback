"""The info panel's Info tab: what an album's files say (credits, the release, the file), its
sound across its tracks, and MusicBrainz's credits."""

from __future__ import annotations

from pydantic import BaseModel, Field

__all__ = [
    "CreditOut",
    "LinerFileOut",
    "LinerNotesOut",
    "LinerReleaseOut",
    "LinerSoundOut",
    "LinerTrackOut",
    "MbCreditsOut",
    "MbTrackCreditsOut",
]


class CreditOut(BaseModel):
    role: str = Field(description='What they did: "Written by", "Produced by", "Guitar, banjo"...')
    names: list[str]


class LinerFileOut(BaseModel):
    format: str | None = Field(description='"flac", "mp3"...')
    codec: str | None
    sample_rate: int | None = Field(description="Hz.")
    bits: int | None
    bitrate: int | None = Field(description="kbit/s.")
    channels: int | None
    size: int = Field(description="Bytes.")
    duration_ms: int | None
    path: str | None = Field(description="Inside its music folder (the server's owner only).")


class LinerTrackOut(BaseModel):
    item_key: int
    credits: list[CreditOut] = Field(description="From the file's tags.")
    writers: list[str] = Field(description="Its composers, as the file's tags say.")
    isrc: str | None
    file: LinerFileOut | None = Field(description="None: no file of it was read.")


class LinerReleaseOut(BaseModel):
    """As the files' tags say (the first file that says each)."""

    label: str | None
    catalog_number: str | None
    barcode: str | None
    date: str | None
    original_date: str | None
    country: str | None
    media: str | None
    release_id: str | None = Field(description="Its MusicBrainz release, from the tags.")


class LinerSoundOut(BaseModel):
    """Across the album's analysed tracks (what the analysis is sure of)."""

    tracks: int = Field(description="Tracks analysed.")
    keys: list[str] = Field(description='The commonest keys, at most two ("A minor").')
    tempo_low: int | None
    tempo_high: int | None
    styles: list[str] = Field(description="What it sounds like most, at most three.")


class LinerNotesOut(BaseModel):
    release: LinerReleaseOut
    tracks: list[LinerTrackOut]
    sound: LinerSoundOut | None


class MbTrackCreditsOut(BaseModel):
    item_key: int
    credits: list[CreditOut] = Field(
        description="Its own, and the release's for the roles it has none of."
    )
    played_by: list[CreditOut]
    recorded_at: list[str]
    isrcs: list[str]


class MbCreditsOut(BaseModel):
    release_id: str | None = Field(description="None: the files don't say which release.")
    credits: list[CreditOut] = Field(description="The release's own.")
    recorded_at: list[str]
    tracks: list[MbTrackCreditsOut]
