from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import Recording, Speaker, Transcript, Word
from ..schemas import SpeakerOut, SpeakerPatch, WordOpsIn, WordOpsOut
from ..serialize import word_out
from ..services import export as exp
from ..services.word_ops import WordOpError, apply_operations

router = APIRouter(prefix="/transcripts", tags=["transcripts"])


def get_tr(db: Session, tid: int) -> Transcript:
    tr = db.get(Transcript, tid)
    if tr is None:
        raise ApiError(404, "not_found", "Transcript not found")
    return tr


@router.patch("/{tid}/words", response_model=WordOpsOut)
def patch_words(tid: int, body: WordOpsIn, db: Session = Depends(get_db)):
    tr = get_tr(db, tid)
    try:
        res = apply_operations(db, tr, body.operations)
        db.commit()
    except WordOpError as e:
        db.rollback()
        raise ApiError(422, "bad_operation", str(e))
    except Exception:
        db.rollback()
        raise
    words = [db.get(Word, wid) for wid in res.affected]
    return WordOpsOut(words=[word_out(w) for w in words if w is not None], id_map=res.id_map)


@router.patch("/{tid}/speakers/{sid}", response_model=SpeakerOut)
def patch_speaker(tid: int, sid: int, body: SpeakerPatch, db: Session = Depends(get_db)):
    sp = db.get(Speaker, sid)
    if sp is None or sp.transcript_id != tid:
        raise ApiError(404, "not_found", "Speaker not found")
    if body.display_name is not None:
        sp.display_name = body.display_name.strip()
    if body.color is not None:
        sp.color = body.color
    db.commit()
    return SpeakerOut(id=sp.id, provider_label=sp.provider_label, display_name=sp.display_name, color=sp.color)


@router.get("/{tid}/export")
def export(tid: int, format: str = "txt", db: Session = Depends(get_db)):
    tr = get_tr(db, tid)
    rec = db.get(Recording, tr.recording_id)
    speakers = {s.id: s.display_name for s in db.scalars(select(Speaker).where(Speaker.transcript_id == tid))}
    rows = db.scalars(select(Word).where(Word.transcript_id == tid).order_by(Word.position)).all()
    words = [
        {
            "text": w.text, "type": w.type, "start_ms": w.start_ms, "end_ms": w.end_ms,
            "speaker": speakers.get(w.speaker_id), "is_deleted": bool(w.is_deleted),
            "is_edited": bool(w.is_edited), "original_text": w.original_text,
        }
        for w in rows
    ]
    fmt = format.lower()
    bom = "﻿"
    if fmt == "txt":
        body, mime = bom + exp.build_txt(words), "text/plain; charset=utf-8"
    elif fmt == "srt":
        body, mime = bom + exp.build_srt(words), "application/x-subrip; charset=utf-8"
    elif fmt == "vtt":
        body, mime = exp.build_vtt(words), "text/vtt; charset=utf-8"
    elif fmt == "json":
        meta = {
            "title": rec.title, "recording_id": rec.public_id, "transcript_version": tr.version,
            "model_id": tr.model_id, "language_code": tr.language_code, "audio_duration_ms": tr.audio_duration_ms,
        }
        body, mime = exp.build_json(meta, words), "application/json; charset=utf-8"
    else:
        raise ApiError(400, "bad_format", "format must be txt, srt, vtt or json")
    name = f"{rec.title}.{fmt}"
    ascii_name = re.sub(r"[^A-Za-z0-9._ -]", "_", name) or f"transcript.{fmt}"
    return Response(
        content=body.encode("utf-8"), media_type=mime,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"},
    )
