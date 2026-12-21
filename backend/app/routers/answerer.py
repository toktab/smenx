"""AI answerer: business profile, AI replies per client turn, and voice for the replies."""
from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..errors import ApiError
from ..models import AiAnswer, AppSetting, Transcript
from ..services import ai_llm as ai
from ..services import tts
from .ai import _is_latest, _new_run, _resolve_model, _source

router = APIRouter(tags=["answerer"])

PROFILE_KEY = "answerer_profile"
EMPTY_PROFILE = {"business": "", "greeting": "", "closing": "", "voice": None}


class Profile(BaseModel):
    business: str = Field(default="", max_length=20000)
    greeting: str = Field(default="", max_length=2000)
    closing: str = Field(default="", max_length=2000)
    voice: str | None = Field(default=None, max_length=100)


def _profile(db: Session) -> dict:
    row = db.get(AppSetting, PROFILE_KEY)
    return {**EMPTY_PROFILE, **(row.setting_value if row and isinstance(row.setting_value, dict) else {})}


@router.get("/answerer/profile")
def get_profile(db: Session = Depends(get_db)):
    return _profile(db)


@router.put("/answerer/profile")
def put_profile(body: Profile, db: Session = Depends(get_db)):
    row = db.get(AppSetting, PROFILE_KEY)
    val = body.model_dump()
    if row is None:
        db.add(AppSetting(setting_key=PROFILE_KEY, setting_value=val))
    else:
        row.setting_value = val
    db.commit()
    return val


NOISE_KEY = "answerer_noise"
NOISE_DEFAULT = {"mode": "auto", "krisp": True}


class NoiseSetting(BaseModel):
    """Noise filter for the phone agent's incoming audio (wind, street, fan).
    off: raw audio. on: always filtered (Krisp on phone and website calls if krisp). auto: on when it is noisy."""

    mode: Literal["off", "on", "auto"] = "auto"
    krisp: bool = True


@router.get("/answerer/noise")
def get_noise(db: Session = Depends(get_db)):
    row = db.get(AppSetting, NOISE_KEY)
    saved = row.setting_value if row and isinstance(row.setting_value, dict) else {}
    try:
        return NoiseSetting(**{**NOISE_DEFAULT, **saved}).model_dump()
    except Exception:  # noqa: BLE001  an old or broken value: the default
        return dict(NOISE_DEFAULT)


@router.put("/answerer/noise")
def put_noise(body: NoiseSetting, db: Session = Depends(get_db)):
    row = db.get(AppSetting, NOISE_KEY)
    val = body.model_dump()
    if row is None:
        db.add(AppSetting(setting_key=NOISE_KEY, setting_value=val))
    else:
        row.setting_value = val
    db.commit()
    return val


def _hash(paras: list[dict], profile: dict) -> str:
    src = json.dumps([[p["speaker"], p["source"]] for p in paras], ensure_ascii=False) + json.dumps(
        [profile["business"], profile["greeting"], profile["closing"]], ensure_ascii=False
    )
    return hashlib.sha256(src.encode("utf-8")).hexdigest()


def _out(a: AiAnswer | None, current: str) -> dict | None:
    if a is None:
        return None
    return {"model_id": a.model_id, **(a.content or {}), "outdated": a.source_hash != current, "updated_at": a.updated_at}


@router.get("/transcripts/{tid}/answers")
def get_answers(tid: int, db: Session = Depends(get_db)):
    if db.get(Transcript, tid) is None:
        raise ApiError(404, "not_found", "Transcript not found")
    paras, _ = _source(db, tid)
    h = _hash(paras, _profile(db))
    a = db.scalar(select(AiAnswer).where(AiAnswer.transcript_id == tid))
    return {"answers": _out(a, h)}


class AnswerIn(BaseModel):
    model: str | None = Field(default=None, max_length=100)


@router.post("/transcripts/{tid}/answers")
async def make_answers(tid: int, body: AnswerIn):
    model = await _resolve_model(body.model)
    run = _new_run("answer", tid)

    def load():
        with SessionLocal() as db:
            if db.get(Transcript, tid) is None:
                raise ApiError(404, "not_found", "Transcript not found")
            paras, _ = _source(db, tid)
            return paras, _profile(db)

    paras, profile = await asyncio.to_thread(load)
    turns = [{"speaker": p["speaker"], "text": p["source"]} for p in paras]
    try:
        replies = await asyncio.to_thread(ai.answer_turns, model, turns, profile["business"], profile["greeting"]) if turns else []
    except ai.AIError as e:
        raise ApiError(e.status, e.code, e.message)
    content = {
        "greeting": profile["greeting"],
        "closing": profile["closing"],
        "turns": [{**p, "reply": r} for p, r in zip(paras, replies)],
    }
    h = _hash(paras, profile)

    def save():
        with SessionLocal() as db:
            a = db.scalar(select(AiAnswer).where(AiAnswer.transcript_id == tid))
            if not _is_latest("answer", tid, run):
                return _out(a, h)
            if a is None:
                a = AiAnswer(transcript_id=tid, model_id=model, content=content, source_hash=h)
                db.add(a)
            else:
                a.model_id, a.content, a.source_hash = model, content, h
            db.commit()
            db.refresh(a)
            return _out(a, h)

    return {"answers": await asyncio.to_thread(save)}


@router.get("/tts/voices")
async def voices():
    try:
        return {"voices": await asyncio.to_thread(tts.list_voices), "default": tts.DEFAULT_VOICE}
    except tts.TTSError as e:
        raise ApiError(e.status, e.code, e.message)
    except Exception as e:  # noqa: BLE001
        raise ApiError(502, "provider_error", f"Couldn't load voices: {e}")


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    voice: str | None = Field(default=None, max_length=100)


@router.post("/tts")
async def speak(body: SpeakIn, db: Session = Depends(get_db)):
    voice = body.voice or _profile(db).get("voice")
    try:
        audio = await asyncio.to_thread(tts.speak, body.text, voice)
    except tts.TTSError as e:
        raise ApiError(e.status, e.code, e.message)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})
