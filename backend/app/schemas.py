from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class TranscriptSummary(BaseModel):
    id: int
    version: int
    model_id: str
    language_code: str
    word_count: int
    audio_duration_ms: int | None
    cost_usd_estimate: float | None
    created_at: datetime | None


class RecordingOut(BaseModel):
    id: str
    title: str
    source: Literal["upload", "recording"]
    original_filename: str | None
    mime_type: str
    file_size_bytes: int
    duration_ms: int | None
    status: Literal["uploaded", "transcribing", "ready", "failed"]
    error_message: str | None
    created_at: datetime | None
    updated_at: datetime | None
    preview: str | None = None
    transcript: TranscriptSummary | None = None
    versions: list[TranscriptSummary] = []
    duplicate_of: str | None = None


class RecordingList(BaseModel):
    items: list[RecordingOut]
    total: int


class RecordingPatch(BaseModel):
    title: str = Field(min_length=1, max_length=255)


class StatusOut(BaseModel):
    status: str
    error_message: str | None


class TranscribeIn(BaseModel):
    model_id: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,50}$")


class WordOut(BaseModel):
    id: int
    position: int
    type: str
    text: str
    original_text: str | None
    start_ms: int | None
    end_ms: int | None
    speaker_id: int | None
    logprob: float | None
    is_edited: bool
    is_inserted: bool
    is_deleted: bool


class SpeakerOut(BaseModel):
    id: int
    provider_label: str
    display_name: str
    color: str | None


class TranscriptOut(BaseModel):
    transcript: TranscriptSummary
    speakers: list[SpeakerOut]
    words: list[WordOut]


class WordOpsIn(BaseModel):
    operations: list[dict[str, Any]] = Field(min_length=1, max_length=2000)


class WordOpsOut(BaseModel):
    words: list[WordOut]
    id_map: dict[str, int]


class SpeakerPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
