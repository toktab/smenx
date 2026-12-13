from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..errors import ApiError
from ..models import Recording, Transcript, Word
from ..schemas import RecordingList, RecordingOut, RecordingPatch, StatusOut, TranscribeIn, TranscriptOut
from ..serialize import recording_out, transcript_out
from ..services import storage
from ..services.audio import compute_peaks, probe_duration_ms, remux_webm
from ..services.stt_elevenlabs import run_transcription

router = APIRouter(prefix="/recordings", tags=["recordings"])


def get_rec(db: Session, public_id: str, include_deleted: bool = False) -> Recording:
    rec = db.scalar(select(Recording).where(Recording.public_id == public_id))
    if rec is None or (rec.deleted_at is not None and not include_deleted):
        raise ApiError(404, "not_found", "Recording not found")
    return rec


@router.post("", status_code=201, response_model=RecordingOut)
async def create_recording(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    source: str = Form(default="upload"),
    force: bool = Form(default=False),
    model_id: str | None = Form(default=None, pattern=r"^[a-z0-9_]{1,50}$"),
    db: Session = Depends(get_db),
):
    if source not in ("upload", "recording"):
        raise ApiError(422, "bad_source", "source must be 'upload' or 'recording'")
    try:
        saved = await storage.save_upload(file)
    except storage.StorageError as e:
        raise ApiError(e.status, e.code, e.message)

    # Duplicate detection: same bytes already transcribed -> offer the existing one
    if not force:
        dup = db.scalar(
            select(Recording)
            .where(Recording.sha256 == saved["sha256"], Recording.deleted_at.is_(None), Recording.status == "ready")
            .order_by(Recording.created_at.desc())
            .limit(1)
        )
        if dup is not None:
            storage.delete_file(saved["storage_name"])
            out = recording_out(db, dup)
            out.duplicate_of = dup.public_id
            return Response(content=out.model_dump_json(), status_code=200, media_type="application/json")

    if saved["ext"] == "webm":
        await asyncio.to_thread(remux_webm, saved["path"])
        saved["size"] = saved["path"].stat().st_size

    orig = os.path.basename(file.filename or "") if source == "upload" else None
    if not title or not title.strip():
        if orig:
            title = orig.rsplit(".", 1)[0]
        else:
            title = "Recording " + datetime.now().strftime("%Y-%m-%d %H:%M")
    rec = Recording(
        public_id=str(uuid.uuid4()), title=title.strip()[:255], source=source,
        original_filename=(orig or None) and orig[:255],
        storage_path=f"storage/audio/{saved['storage_name']}", mime_type=saved["mime_type"],
        file_size_bytes=saved["size"], sha256=saved["sha256"],
        duration_ms=await asyncio.to_thread(probe_duration_ms, saved["path"]),
        status="transcribing",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    background.add_task(run_transcription, rec.id, model_id)
    return recording_out(db, rec)


@router.get("", response_model=RecordingList)
def list_recordings(
    search: str = "", status: str = "", page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = select(Recording).where(Recording.deleted_at.is_(None))
    if status:
        q = q.where(Recording.status == status)
    if search.strip():
        term = f"%{search.strip()}%"
        tr_match = select(Transcript.recording_id).where(
            or_(Transcript.edited_text.like(term), Transcript.full_text.like(term))
        )
        q = q.where(or_(Recording.title.like(term), Recording.id.in_(tr_match)))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(Recording.created_at.desc(), Recording.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return RecordingList(items=[recording_out(db, r, with_preview=True) for r in rows], total=total)


@router.get("/{rid}", response_model=RecordingOut)
def get_recording(rid: str, db: Session = Depends(get_db)):
    return recording_out(db, get_rec(db, rid), with_versions=True)


@router.patch("/{rid}", response_model=RecordingOut)
def patch_recording(rid: str, body: RecordingPatch, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    rec.title = body.title.strip()
    db.commit()
    return recording_out(db, rec)


@router.delete("/{rid}", status_code=204)
def delete_recording(rid: str, hard: bool = False, db: Session = Depends(get_db)):
    rec = get_rec(db, rid, include_deleted=True)
    if hard:
        name = rec.storage_path
        rec.active_transcript_id = None
        db.flush()
        db.delete(rec)
        db.commit()
        storage.delete_file(name)
    else:
        rec.deleted_at = datetime.now()
        db.commit()
    return Response(status_code=204)


@router.get("/{rid}/status", response_model=StatusOut)
def get_status(rid: str, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    return StatusOut(status=rec.status, error_message=rec.error_message)


@router.get("/{rid}/events")
async def status_events(rid: str, request: Request):
    """Server-Sent Events stream of status changes (ends when ready/failed)."""

    def read():
        with SessionLocal() as db:
            rec = get_rec(db, rid)
            return rec.status, rec.error_message

    await asyncio.to_thread(read)  # 404 early

    async def gen():
        last = None
        while not await request.is_disconnected():
            st, err = await asyncio.to_thread(read)
            if st != last:
                last = st
                yield f"data: {json.dumps({'status': st, 'error_message': err})}\n\n"
            if st in ("ready", "failed"):
                break
            await asyncio.sleep(1.5)

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/{rid}/audio")
def get_audio(rid: str, request: Request, download: bool = False, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    path = storage.resolve(rec.storage_path)
    if not path.exists():
        raise ApiError(404, "file_missing", "Audio file is missing on disk")
    ext = path.suffix
    nice = (rec.original_filename or f"{rec.title}{ext}") if download else None
    # Starlette's FileResponse supports HTTP Range (206) for seeking
    return FileResponse(
        path, media_type=rec.mime_type, filename=nice,
        content_disposition_type="attachment" if download else "inline",
    )


@router.get("/{rid}/peaks")
async def get_peaks(rid: str, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    data = await asyncio.to_thread(compute_peaks, storage.resolve(rec.storage_path))
    if data is None:
        raise ApiError(404, "no_peaks", "Waveform not available (ffmpeg missing)")
    return data


@router.post("/{rid}/transcribe", response_model=RecordingOut)
def retranscribe(rid: str, background: BackgroundTasks, body: TranscribeIn | None = None, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    if rec.status == "transcribing":
        raise ApiError(409, "busy", "Already transcribing")
    rec.status = "transcribing"
    rec.error_message = None
    db.commit()
    background.add_task(run_transcription, rec.id, body.model_id if body else None)
    return recording_out(db, rec)


@router.get("/{rid}/transcript", response_model=TranscriptOut)
def get_transcript(rid: str, version: int | None = None, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    if version is not None:
        tr = db.scalar(select(Transcript).where(Transcript.recording_id == rec.id, Transcript.version == version))
    else:
        tr = db.get(Transcript, rec.active_transcript_id) if rec.active_transcript_id else None
    if tr is None:
        raise ApiError(404, "no_transcript", "No transcript yet")
    return transcript_out(db, tr)


@router.post("/{rid}/activate/{version}", response_model=RecordingOut)
def activate_version(rid: str, version: int, db: Session = Depends(get_db)):
    rec = get_rec(db, rid)
    tr = db.scalar(select(Transcript).where(Transcript.recording_id == rec.id, Transcript.version == version))
    if tr is None:
        raise ApiError(404, "not_found", "Version not found")
    rec.active_transcript_id = tr.id
    db.commit()
    return recording_out(db, rec, with_versions=True)


def recover_stuck_jobs() -> None:
    """On startup: anything stuck in 'transcribing' for > 30 min is marked failed."""
    with SessionLocal() as db:
        cutoff = datetime.now() - timedelta(minutes=30)
        for rec in db.scalars(select(Recording).where(Recording.status == "transcribing", Recording.updated_at < cutoff)):
            rec.status = "failed"
            rec.error_message = "Interrupted - try again"
        db.commit()


def purge_old_deleted() -> None:
    """Hard-delete files of recordings soft-deleted more than 30 days ago."""
    with SessionLocal() as db:
        cutoff = datetime.now() - timedelta(days=30)
        for rec in db.scalars(select(Recording).where(Recording.deleted_at.is_not(None), Recording.deleted_at < cutoff)).all():
            name = rec.storage_path
            rec.active_transcript_id = None
            db.flush()
            db.delete(rec)
            storage.delete_file(name)
        db.commit()


