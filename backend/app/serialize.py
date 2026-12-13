from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Recording, Speaker, Transcript, Word
from .schemas import RecordingOut, SpeakerOut, TranscriptOut, TranscriptSummary, WordOut


def transcript_summary(tr: Transcript) -> TranscriptSummary:
    return TranscriptSummary(
        id=tr.id, version=tr.version, model_id=tr.model_id, language_code=tr.language_code,
        word_count=tr.word_count, audio_duration_ms=tr.audio_duration_ms,
        cost_usd_estimate=float(tr.cost_usd_estimate) if tr.cost_usd_estimate is not None else None,
        created_at=tr.created_at,
    )


def recording_out(db: Session, rec: Recording, with_preview: bool = False, with_versions: bool = False) -> RecordingOut:
    tr = db.get(Transcript, rec.active_transcript_id) if rec.active_transcript_id else None
    preview = None
    if with_preview and tr is not None:
        preview = (tr.edited_text if tr.edited_text is not None else tr.full_text or "")[:200]
    versions = []
    if with_versions:
        versions = [
            transcript_summary(t)
            for t in db.scalars(select(Transcript).where(Transcript.recording_id == rec.id).order_by(Transcript.version))
        ]
    return RecordingOut(
        id=rec.public_id, title=rec.title, source=rec.source, original_filename=rec.original_filename,
        mime_type=rec.mime_type, file_size_bytes=rec.file_size_bytes, duration_ms=rec.duration_ms,
        status=rec.status, error_message=rec.error_message, created_at=rec.created_at, updated_at=rec.updated_at,
        preview=preview, transcript=transcript_summary(tr) if tr else None, versions=versions,
    )


def word_out(w: Word) -> WordOut:
    return WordOut(
        id=w.id, position=w.position, type=w.type, text=w.text, original_text=w.original_text,
        start_ms=w.start_ms, end_ms=w.end_ms, speaker_id=w.speaker_id, logprob=w.logprob,
        is_edited=bool(w.is_edited), is_inserted=bool(w.is_inserted), is_deleted=bool(w.is_deleted),
    )


def transcript_out(db: Session, tr: Transcript) -> TranscriptOut:
    speakers = db.scalars(select(Speaker).where(Speaker.transcript_id == tr.id).order_by(Speaker.id)).all()
    # spacing items are rendered as plain spaces on the client, so they are not sent
    words = db.scalars(
        select(Word).where(Word.transcript_id == tr.id, Word.type != "spacing").order_by(Word.position)
    ).all()
    return TranscriptOut(
        transcript=transcript_summary(tr),
        speakers=[SpeakerOut(id=s.id, provider_label=s.provider_label, display_name=s.display_name, color=s.color) for s in speakers],
        words=[word_out(w) for w in words],
    )
