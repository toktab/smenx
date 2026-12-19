from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# BIGINT UNSIGNED on MySQL, plain INTEGER elsewhere (so SQLite tests autoincrement)
BigId = BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql").with_variant(Integer(), "sqlite")
UInt = Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql")
LongText = Text().with_variant(mysql.MEDIUMTEXT(), "mysql")
Dt3 = DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")


class Recording(Base):
    __tablename__ = "recordings"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(Enum("upload", "recording", name="recording_source"), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigId, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    duration_ms: Mapped[int | None] = mapped_column(UInt)
    status: Mapped[str] = mapped_column(
        Enum("uploaded", "transcribing", "ready", "failed", name="recording_status"),
        nullable=False,
        default="uploaded",
        index=True,
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    active_transcript_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("transcripts.id", ondelete="SET NULL", use_alter=True, name="fk_recordings_active_transcript")
    )
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(Dt3)

    transcripts: Mapped[list[Transcript]] = relationship(
        back_populates="recording", foreign_keys="Transcript.recording_id", cascade="all, delete-orphan"
    )
    active_transcript: Mapped[Transcript | None] = relationship(foreign_keys=[active_transcript_id], post_update=True)


class Transcript(Base):
    __tablename__ = "transcripts"
    __table_args__ = (UniqueConstraint("recording_id", "version", name="uq_transcript_version"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    recording_id: Mapped[int] = mapped_column(BigId, ForeignKey("recordings.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(UInt, nullable=False, default=1)
    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="elevenlabs")
    model_id: Mapped[str] = mapped_column(String(50), nullable=False)
    language_code: Mapped[str] = mapped_column(String(10), nullable=False, default="ka")
    language_probability: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    provider_request_id: Mapped[str | None] = mapped_column(String(100))
    full_text: Mapped[str] = mapped_column(LongText, nullable=False, default="")
    edited_text: Mapped[str | None] = mapped_column(LongText)
    raw_response: Mapped[dict | None] = mapped_column(JSON)
    word_count: Mapped[int] = mapped_column(UInt, nullable=False, default=0)
    audio_duration_ms: Mapped[int | None] = mapped_column(UInt)
    cost_usd_estimate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())

    recording: Mapped[Recording] = relationship(back_populates="transcripts", foreign_keys=[recording_id])
    speakers: Mapped[list[Speaker]] = relationship(back_populates="transcript", cascade="all, delete-orphan")
    words: Mapped[list[Word]] = relationship(
        back_populates="transcript", cascade="all, delete-orphan", order_by="Word.position"
    )


class Speaker(Base):
    __tablename__ = "speakers"
    __table_args__ = (UniqueConstraint("transcript_id", "provider_label", name="uq_speaker"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    provider_label: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str | None] = mapped_column(String(7))

    transcript: Mapped[Transcript] = relationship(back_populates="speakers")


class Word(Base):
    __tablename__ = "words"
    __table_args__ = (UniqueConstraint("transcript_id", "position", name="uq_word_position"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(UInt, nullable=False)
    type: Mapped[str] = mapped_column(
        Enum("word", "spacing", "audio_event", name="word_type"), nullable=False, default="word"
    )
    text: Mapped[str] = mapped_column(String(255), nullable=False)
    original_text: Mapped[str | None] = mapped_column(String(255))
    start_ms: Mapped[int | None] = mapped_column(UInt)
    end_ms: Mapped[int | None] = mapped_column(UInt)
    speaker_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("speakers.id", ondelete="SET NULL"))
    logprob: Mapped[float | None] = mapped_column(Float)
    is_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_inserted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())

    transcript: Mapped[Transcript] = relationship(back_populates="words")


class WordEdit(Base):
    __tablename__ = "word_edits"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    word_id: Mapped[int | None] = mapped_column(BigId)
    operation: Mapped[str] = mapped_column(
        Enum("replace", "split", "merge", "insert", "delete", "restore", "retime", name="edit_op"), nullable=False
    )
    old_value: Mapped[dict | list | None] = mapped_column(JSON)
    new_value: Mapped[dict | list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"

    setting_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    setting_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())


class WordFlag(Base):
    """A word the AI checker thinks may be wrong (yellow = unsure, red = almost certainly wrong)."""

    __tablename__ = "word_flags"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    word_id: Mapped[int] = mapped_column(BigId, ForeignKey("words.id", ondelete="CASCADE"), nullable=False)
    level: Mapped[str] = mapped_column(Enum("yellow", "red", name="flag_level"), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    suggestion: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(
        Enum("open", "correct", "replaced", "dismissed", name="flag_status"), nullable=False, default="open"
    )
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(Dt3)


class Translation(Base):
    """AI translation of a transcript into one language, stored as paragraphs."""

    __tablename__ = "translations"
    __table_args__ = (UniqueConstraint("transcript_id", "lang", name="uq_translation_lang"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    lang: Mapped[str] = mapped_column(String(10), nullable=False)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[list | None] = mapped_column(JSON)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())


class AiAnswer(Base):
    """What the AI answerer would reply to each client turn of a transcript (cached)."""

    __tablename__ = "ai_answers"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    transcript_id: Mapped[int] = mapped_column(BigId, ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False, unique=True)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[dict | None] = mapped_column(JSON)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())


class CallNote(Base):
    """One phone call answered by the AI: who called, the conversation, and the AI-written note."""

    __tablename__ = "call_notes"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    caller_number: Mapped[str | None] = mapped_column(String(40))
    dialed_number: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime | None] = mapped_column(Dt3)
    ended_at: Mapped[datetime | None] = mapped_column(Dt3)
    duration_s: Mapped[int | None] = mapped_column(Integer)
    transcript: Mapped[list | None] = mapped_column(JSON)
    # moments where the caller said a phone number (start/end in the recording, what was heard, human check)
    numbers: Mapped[list | None] = mapped_column(JSON)
    note: Mapped[dict | None] = mapped_column(JSON)
    note_model: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # live | pending | done | failed
    audio_path: Mapped[str | None] = mapped_column(String(500))  # file name in the storage folder
    audio_bytes: Mapped[int | None] = mapped_column(BigId)
    error_message: Mapped[str | None] = mapped_column(Text)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(Dt3, nullable=False, server_default=func.now(), onupdate=func.now())
