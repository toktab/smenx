from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import errors
from .config import get_settings
from .db import get_db
from .models import AppSetting, Recording, Transcript
from .routers import ai as ai_router, answerer, backup as backup_router, calls, recordings, test_call, transcripts
from .services.audio import find_ffprobe

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")


def _setup_log_file() -> None:
    """Everything the backend does, with full error details, also goes to backend/logs/backend.log
    (5 files of 5 MB, oldest dropped). Website errors are sent here too (POST /api/client-log)."""
    from logging.handlers import RotatingFileHandler

    from .config import BACKEND_DIR

    d = BACKEND_DIR / "logs"
    d.mkdir(exist_ok=True)
    path = d / "backend.log"
    root = logging.getLogger()
    if any(getattr(h, "baseFilename", None) == str(path) for h in root.handlers):
        return  # already set up (--reload imports the app again)
    fh = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=4, encoding="utf-8", delay=True)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root.addHandler(fh)
    # uvicorn's own loggers (requests, startup errors) do not pass their lines to the root logger
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).addHandler(fh)


_setup_log_file()

DEFAULT_SETTINGS = {
    "theme": "dark",
    "language": "ka",
    "playback_rate": 1.0,
    "font_size": 20,
    "show_uncertain": True,
    "pause_while_editing": True,
    "uncertain_threshold": None,  # None -> use .env value
    "stt_model": None,
    "ai_model": None,
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        recordings.recover_stuck_jobs()
        recordings.purge_old_deleted()
    except Exception as e:  # DB may not be ready yet; /health will say so
        log.warning("Startup maintenance skipped: %s", e)
    yield


app = FastAPI(title="SmenX API", version="1.0.0", lifespan=lifespan)
errors.install(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
)

api = APIRouter(prefix="/api")
api.include_router(recordings.router)
api.include_router(transcripts.router)
api.include_router(ai_router.router)
api.include_router(answerer.router)
api.include_router(backup_router.router)
api.include_router(calls.router)
api.include_router(test_call.router)


@api.get("/health")
def health(db: Session = Depends(get_db)):
    s = get_settings()
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
        db.execute(text("SELECT 1 FROM recordings LIMIT 1"))
    except Exception as e:
        msg = str(e).lower()
        db_status = "no_tables" if "recordings" in msg and ("exist" in msg or "no such" in msg) else "error"
    return {
        "db": db_status,
        "elevenlabs_key": "set" if s.api_key_set else "missing",
        "gemini_key": "set" if s.gemini_key_set else "missing",
        "groq_key": "set" if s.groq_api_key else "missing",
        "mistral_key": "set" if s.mistral_api_key else "missing",
        "ffprobe": "found" if find_ffprobe() else "missing",
        "model": s.elevenlabs_stt_model,
        "max_upload_mb": s.max_upload_mb,
        "max_recording_minutes": s.max_recording_minutes,
    }


@api.get("/settings")
def get_app_settings(db: Session = Depends(get_db)):
    s = get_settings()
    out = dict(DEFAULT_SETTINGS)
    for row in db.scalars(select(AppSetting)):
        out[row.setting_key] = row.setting_value
    if out.get("uncertain_threshold") is None:
        out["uncertain_threshold"] = s.uncertain_logprob_threshold
    total = db.scalar(select(func.coalesce(func.sum(Transcript.cost_usd_estimate), 0)))
    hours = db.scalar(select(func.coalesce(func.sum(Transcript.audio_duration_ms), 0))) or 0
    out["_stats"] = {
        "total_cost_usd": float(total or Decimal(0)),
        "total_audio_hours": round(int(hours) / 3_600_000, 3),
        "recordings": db.scalar(select(func.count()).select_from(Recording).where(Recording.deleted_at.is_(None))),
        "model": s.elevenlabs_stt_model,
        "max_upload_mb": s.max_upload_mb,
        "max_recording_minutes": s.max_recording_minutes,
    }
    return out


@api.put("/settings")
def put_app_settings(body: dict, db: Session = Depends(get_db)):
    for k, v in body.items():
        if k not in DEFAULT_SETTINGS:
            continue
        row = db.get(AppSetting, k)
        if row is None:
            db.add(AppSetting(setting_key=k, setting_value=v))
        else:
            row.setting_value = v
    db.commit()
    return get_app_settings(db)


class ClientLog(BaseModel):
    level: str = Field(default="error", max_length=10)
    message: str = Field(max_length=4000)
    stack: str | None = Field(default=None, max_length=20000)
    url: str | None = Field(default=None, max_length=1000)


@api.post("/client-log")
def client_log(body: ClientLog):
    """Errors from the website (browser) are written to the backend log file."""
    lvl = logging.WARNING if body.level == "warn" else logging.ERROR
    logging.getLogger("website").log(lvl, "%s (page %s)%s", body.message, body.url or "?", f"\n{body.stack}" if body.stack else "")
    return {"ok": True}


app.include_router(api)
