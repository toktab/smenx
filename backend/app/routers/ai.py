"""Model pickers (speech-to-text + second AI), online checks, AI word checker and translation."""
from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..errors import ApiError
from ..models import Speaker, Transcript, Word, WordFlag, Translation
from ..services import ai_llm as ai
from ..services.export import paragraphs, visible

router = APIRouter(tags=["ai"])

# Latest run per (kind, transcript). A cancelled run that finishes late must not overwrite a newer one.
_latest_run: dict[tuple[str, int], int] = {}
_run_counter = 0


def _new_run(kind: str, tid: int) -> int:
    global _run_counter
    _run_counter += 1
    _latest_run[(kind, tid)] = _run_counter
    return _run_counter


def _is_latest(kind: str, tid: int, run: int) -> bool:
    return _latest_run.get((kind, tid)) == run

STT_MODELS = [
    {"id": "scribe_v3", "name": "ElevenLabs Scribe v3", "provider": "elevenlabs"},
    {"id": "scribe_v2", "name": "ElevenLabs Scribe v2", "provider": "elevenlabs"},
]


# ------------------------------------------------------------------ speech-to-text models


@router.get("/stt/models")
def stt_models():
    s = get_settings()
    return {"models": STT_MODELS, "default": s.elevenlabs_stt_model if any(m["id"] == s.elevenlabs_stt_model for m in STT_MODELS) else "scribe_v3"}


@router.get("/stt/check")
def stt_check(model: str = "scribe_v3"):
    """Quick online + key check: an empty request is rejected as 400 (key OK) or 401 (bad key); no audio, no cost."""
    s = get_settings()
    if model not in {m["id"] for m in STT_MODELS}:
        return {"ok": False, "status": "unknown_model", "message": f"Unknown model {model}"}
    if not s.api_key_set:
        return {"ok": False, "status": "no_api_key", "message": "Add ELEVENLABS_API_KEY to backend/.env and restart the backend."}
    t0 = time.perf_counter()
    try:
        r = httpx.post(
            s.elevenlabs_base_url.rstrip("/") + "/v1/speech-to-text",
            headers={"xi-api-key": s.elevenlabs_api_key},
            data={"model_id": model},
            timeout=15,
        )
    except httpx.TransportError as e:
        return {"ok": False, "status": "offline", "message": f"Can't reach ElevenLabs ({e.__class__.__name__})."}
    ms = int((time.perf_counter() - t0) * 1000)
    if r.status_code == 401:
        return {"ok": False, "status": "bad_api_key", "message": "ElevenLabs rejected the API key."}
    if r.status_code in (400, 422):
        return {"ok": True, "status": "online", "message": "Online", "latency_ms": ms}
    if r.status_code == 429:
        return {"ok": True, "status": "busy", "message": "Online, but rate-limited right now", "latency_ms": ms}
    return {"ok": False, "status": "error", "message": f"ElevenLabs answered {r.status_code}"}


@router.get("/stt/usage")
async def stt_usage_info(model: str | None = None):
    """Plan, credits used / left, reset date and approximate minutes of audio left."""
    from ..services import stt_usage

    s = get_settings()
    model = model or s.elevenlabs_stt_model
    if not s.api_key_set:
        return {"ok": False, "status": "no_api_key", "message": "Add ELEVENLABS_API_KEY to backend/.env and restart the backend."}
    try:
        d = await asyncio.to_thread(stt_usage.fetch_subscription)
    except PermissionError as e:
        return {"ok": False, "status": "bad_api_key", "message": str(e)}
    except httpx.HTTPStatusError as e:
        return {"ok": False, "status": "error", "message": f"ElevenLabs answered {e.response.status_code}"}
    except httpx.TransportError as e:
        return {"ok": False, "status": "offline", "message": f"Can't reach ElevenLabs ({e.__class__.__name__})."}
    used = int(d.get("character_count") or 0)
    limit = int(d.get("character_limit") or 0)
    left = max(0, limit - used)
    rate, rate_source, samples = await asyncio.to_thread(stt_usage.credits_per_minute, model)
    reset = d.get("next_character_count_reset_unix")
    return {
        "ok": True,
        "model": model,
        "tier": d.get("tier"),
        "status": d.get("status"),
        "billing_period": d.get("billing_period"),
        "credits_used": used,
        "credits_limit": limit,
        "credits_left": left,
        "reset_at": datetime.fromtimestamp(reset).isoformat() if reset else None,
        "credits_per_minute": round(rate, 1),
        "rate_source": rate_source,
        "rate_samples": samples,
        "minutes_left": round(left / rate, 1) if rate > 0 else None,
        "overage_usd": (d.get("current_overage") or {}).get("amount"),
    }


# ------------------------------------------------------------------ second AI models


@router.get("/ai/models")
async def ai_models():
    models, providers = await asyncio.to_thread(ai.list_all)
    if not models:
        errs = [p for p in providers if p["status"] != "no_api_key"] or providers
        return {"ok": False, "status": errs[0]["status"], "message": errs[0]["message"], "models": [], "default": None, "providers": providers}
    return {"ok": True, "status": "online", "message": "Online", "models": models, "default": ai.default_model(models), "providers": providers}


@router.get("/ai/check")
async def ai_check(model: str):
    try:
        info = await asyncio.to_thread(ai.check_model, model)
    except ai.AIError as e:
        return {"ok": False, "status": e.code, "message": e.message}
    return {"ok": True, "status": "online", "message": "Online", **info}


async def _resolve_model(model: str | None) -> str:
    if model:
        return model
    try:
        models = await asyncio.to_thread(ai.list_models)
    except ai.AIError as e:
        raise ApiError(e.status, e.code, e.message)
    m = ai.default_model(models)
    if not m:
        raise ApiError(502, "no_model", "No Gemini model available for this API key")
    return m


# ------------------------------------------------------------------ verify (AI word checker)


class VerifyIn(BaseModel):
    model: str | None = Field(default=None, max_length=100)
    reason_lang: str = Field(default="en", pattern=r"^[a-z]{2}$")


def _flag_out(f: WordFlag) -> dict:
    return {
        "id": f.id, "word_id": f.word_id, "level": f.level, "reason": f.reason, "suggestion": f.suggestion,
        "status": f.status, "model_id": f.model_id,
    }


@router.get("/transcripts/{tid}/flags")
def get_flags(tid: int, db: Session = Depends(get_db)):
    if db.get(Transcript, tid) is None:
        raise ApiError(404, "not_found", "Transcript not found")
    rows = db.scalars(select(WordFlag).where(WordFlag.transcript_id == tid).order_by(WordFlag.id)).all()
    last = max((r.created_at for r in rows), default=None)
    return {"flags": [_flag_out(f) for f in rows], "checked_at": last}


@router.post("/transcripts/{tid}/verify")
async def verify(tid: int, body: VerifyIn):
    model = await _resolve_model(body.model)
    run = _new_run("verify", tid)

    def load():
        with SessionLocal() as db:
            if db.get(Transcript, tid) is None:
                raise ApiError(404, "not_found", "Transcript not found")
            rows = db.scalars(
                select(Word).where(Word.transcript_id == tid, Word.is_deleted.is_(False), Word.type == "word").order_by(Word.position)
            ).all()
            confirmed = set(
                db.scalars(select(WordFlag.word_id).where(WordFlag.transcript_id == tid, WordFlag.status == "correct")).all()
            )
            return [(w.id, w.text) for w in rows], confirmed

    words, confirmed = await asyncio.to_thread(load)
    if not words:
        return {"flags": [], "model": model, "checked_at": datetime.now()}
    try:
        found = await asyncio.to_thread(ai.check_words, model, [t for _, t in words], body.reason_lang)
    except ai.AIError as e:
        raise ApiError(e.status, e.code, e.message)

    def save():
        with SessionLocal() as db:
            if not _is_latest("verify", tid, run):  # cancelled / superseded: keep the newer result
                rows = db.scalars(select(WordFlag).where(WordFlag.transcript_id == tid).order_by(WordFlag.id)).all()
                return [_flag_out(r) for r in rows]
            db.execute(delete(WordFlag).where(WordFlag.transcript_id == tid, WordFlag.status == "open"))
            for f in found:
                wid = words[f["index"]][0]
                if wid in confirmed:
                    continue  # the user already said this word is right
                db.add(WordFlag(transcript_id=tid, word_id=wid, level=f["level"], reason=f["reason"],
                                suggestion=f["suggestion"] or None, status="open", model_id=model))
            db.commit()
            rows = db.scalars(select(WordFlag).where(WordFlag.transcript_id == tid).order_by(WordFlag.id)).all()
            return [_flag_out(r) for r in rows]

    flags = await asyncio.to_thread(save)
    return {"flags": flags, "model": model, "checked_at": datetime.now()}


class FlagPatch(BaseModel):
    status: str = Field(pattern=r"^(open|correct|replaced|dismissed)$")


@router.patch("/flags/{fid}")
def patch_flag(fid: int, body: FlagPatch, db: Session = Depends(get_db)):
    f = db.get(WordFlag, fid)
    if f is None:
        raise ApiError(404, "not_found", "Flag not found")
    f.status = body.status
    f.resolved_at = None if body.status == "open" else datetime.now()
    db.commit()
    return _flag_out(f)


# ------------------------------------------------------------------ translation


class TranslateIn(BaseModel):
    lang: str = Field(default="en", pattern=r"^[a-z]{2}$")
    model: str | None = Field(default=None, max_length=100)


def _source(db: Session, tid: int) -> tuple[list[dict], str]:
    speakers = {s.id: s.display_name for s in db.scalars(select(Speaker).where(Speaker.transcript_id == tid))}
    rows = db.scalars(select(Word).where(Word.transcript_id == tid).order_by(Word.position)).all()
    words = [
        {"text": w.text, "type": w.type, "start_ms": w.start_ms, "end_ms": w.end_ms,
         "speaker": speakers.get(w.speaker_id), "is_deleted": bool(w.is_deleted)}
        for w in rows
    ]
    paras = [
        {"speaker": p[0].speaker, "start_ms": p[0].start_ms, "end_ms": max((w.end_ms or 0) for w in p), "source": " ".join(w.text for w in p)}
        for p in paragraphs(visible(words))
    ]
    h = hashlib.sha256("\n".join(p["source"] for p in paras).encode("utf-8")).hexdigest()
    return paras, h


def _translation_out(t: Translation | None, current_hash: str) -> dict | None:
    if t is None:
        return None
    return {
        "lang": t.lang, "model_id": t.model_id, "paragraphs": t.content or [],
        "outdated": t.source_hash != current_hash, "updated_at": t.updated_at,
    }


@router.get("/transcripts/{tid}/translation")
def get_translation(tid: int, lang: str = "en", db: Session = Depends(get_db)):
    if db.get(Transcript, tid) is None:
        raise ApiError(404, "not_found", "Transcript not found")
    _, h = _source(db, tid)
    t = db.scalar(select(Translation).where(Translation.transcript_id == tid, Translation.lang == lang))
    return {"translation": _translation_out(t, h)}


@router.post("/transcripts/{tid}/translate")
async def translate(tid: int, body: TranslateIn):
    model = await _resolve_model(body.model)
    run = _new_run("translate", tid)

    def load():
        with SessionLocal() as db:
            if db.get(Transcript, tid) is None:
                raise ApiError(404, "not_found", "Transcript not found")
            return _source(db, tid)

    paras, h = await asyncio.to_thread(load)
    try:
        out = await asyncio.to_thread(ai.translate_paragraphs, model, [p["source"] for p in paras], body.lang)
    except ai.AIError as e:
        raise ApiError(e.status, e.code, e.message)
    content = [{**p, "text": t} for p, t in zip(paras, out)]

    def save():
        with SessionLocal() as db:
            t = db.scalar(select(Translation).where(Translation.transcript_id == tid, Translation.lang == body.lang))
            if not _is_latest("translate", tid, run):  # cancelled / superseded
                return _translation_out(t, h)
            if t is None:
                t = Translation(transcript_id=tid, lang=body.lang, model_id=model, content=content, source_hash=h)
                db.add(t)
            else:
                t.model_id, t.content, t.source_hash = model, content, h
            db.commit()
            db.refresh(t)
            return _translation_out(t, h)

    return {"translation": await asyncio.to_thread(save)}
