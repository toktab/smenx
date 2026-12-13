"""ElevenLabs Scribe: call the batch speech-to-text API and map the response into DB rows."""
from __future__ import annotations

import logging
import time
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Recording, Speaker, Transcript, Word
from .audio import probe_duration_ms
from .storage import resolve
from .word_ops import POSITION_GAP, rebuild_edited_text

log = logging.getLogger("stt")

SPEAKER_COLORS = ["#7C6CFF", "#3DD68C", "#F5B544", "#FF7A90", "#4CC3FF", "#C78BFF", "#FF9F5A", "#5BE3C6"]


class STTError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


def _error_from_response(r: httpx.Response) -> STTError:
    detail = ""
    try:
        body = r.json()
        d = body.get("detail", body)
        detail = d.get("message") if isinstance(d, dict) else str(d)
    except Exception:
        detail = r.text[:300]
    if r.status_code == 401:
        return STTError("bad_api_key", "ElevenLabs API key missing or wrong (check backend/.env).")
    if r.status_code == 402 or "quota" in (detail or "").lower() or "credit" in (detail or "").lower():
        return STTError("no_credits", "Out of ElevenLabs credits.")
    if r.status_code == 422 or r.status_code == 400:
        return STTError("provider_validation", f"ElevenLabs rejected the request: {detail}")
    if r.status_code == 429 or r.status_code >= 500:
        return STTError("provider_unavailable", f"ElevenLabs is busy or unavailable ({r.status_code}).", retryable=True)
    return STTError("provider_error", f"ElevenLabs error {r.status_code}: {detail}")


def call_scribe(path: Path, model_id: str, mime_type: str) -> dict:
    s = get_settings()
    if not s.api_key_set:
        raise STTError("bad_api_key", "ElevenLabs API key missing or wrong (check backend/.env).")
    data = {
        "model_id": model_id,
        "language_code": s.stt_language,
        "timestamps_granularity": "word",
        "diarize": "true" if s.stt_diarize else "false",
        "tag_audio_events": "false",
    }
    url = s.elevenlabs_base_url.rstrip("/") + "/v1/speech-to-text"
    attempts = 2  # 1 automatic retry
    for attempt in range(attempts):
        try:
            with open(path, "rb") as fh, httpx.Client(timeout=httpx.Timeout(s.stt_timeout_seconds, connect=30)) as client:
                r = client.post(
                    url,
                    headers={"xi-api-key": s.elevenlabs_api_key},
                    data=data,
                    files={"file": (path.name, fh, mime_type)},
                )
            if r.status_code == 200:
                return r.json()
            err = _error_from_response(r)
        except httpx.TransportError as e:
            err = STTError("network_error", f"Could not reach ElevenLabs: {e.__class__.__name__}", retryable=True)
        if not err.retryable or attempt == attempts - 1:
            raise err
        log.warning("Scribe call failed (%s), retrying", err.message)
        time.sleep(3 * (attempt + 1))
    raise STTError("provider_error", "Unknown error")


def to_ms(v) -> int | None:
    if v is None:
        return None
    try:
        return max(int(round(float(v) * 1000)), 0)
    except (TypeError, ValueError):
        return None


def map_words(items: list[dict]) -> list[dict]:
    """Normalise provider words: ms timings, fill null times with previous end (zero length)."""
    out = []
    prev_end = 0
    for it in items:
        t = it.get("type") or "word"
        if t not in ("word", "spacing", "audio_event"):
            t = "word"
        text = (it.get("text") or "")[:255]
        if t != "spacing" and not text.strip():
            continue
        s, e = to_ms(it.get("start")), to_ms(it.get("end"))
        if s is None:
            s = prev_end
        if e is None or e < s:
            e = s
        prev_end = max(prev_end, e)
        out.append({
            "type": t, "text": text if t == "spacing" else text.strip(), "start_ms": s, "end_ms": e,
            "speaker": it.get("speaker_id"), "logprob": it.get("logprob"),
        })
    return out


def store_transcript(db: Session, rec: Recording, model_id: str, resp: dict) -> Transcript:
    s = get_settings()
    version = (db.scalar(select(func.max(Transcript.version)).where(Transcript.recording_id == rec.id)) or 0) + 1
    words = map_words(resp.get("words") or [])
    dur_ms = to_ms(resp.get("audio_duration_secs")) or rec.duration_ms
    cost = None
    if dur_ms:
        cost = (Decimal(dur_ms) / Decimal(3_600_000) * Decimal(str(s.stt_rate_usd_per_hour))).quantize(Decimal("0.0001"))
    lp = resp.get("language_probability")
    tr = Transcript(
        recording_id=rec.id, version=version, provider="elevenlabs", model_id=model_id,
        language_code=(resp.get("language_code") or s.stt_language)[:10],
        language_probability=Decimal(str(round(float(lp), 4))) if lp is not None else None,
        provider_request_id=(resp.get("transcription_id") or None),
        full_text=resp.get("text") or "", raw_response=resp,
        word_count=sum(1 for w in words if w["type"] == "word"),
        audio_duration_ms=dur_ms, cost_usd_estimate=cost,
    )
    db.add(tr)
    db.flush()

    speakers: dict[str, Speaker] = {}
    for w in words:
        lab = w["speaker"]
        if lab and lab not in speakers:
            sp = Speaker(
                transcript_id=tr.id, provider_label=str(lab)[:50], display_name=f"Speaker {len(speakers) + 1}",
                color=SPEAKER_COLORS[len(speakers) % len(SPEAKER_COLORS)],
            )
            db.add(sp)
            speakers[lab] = sp
    db.flush()

    db.add_all([
        Word(
            transcript_id=tr.id, position=(i + 1) * POSITION_GAP, type=w["type"], text=w["text"],
            original_text=w["text"], start_ms=w["start_ms"], end_ms=w["end_ms"],
            speaker_id=speakers[w["speaker"]].id if w["speaker"] in speakers else None,
            logprob=w["logprob"], is_edited=False, is_inserted=False, is_deleted=False,
        )
        for i, w in enumerate(words)
    ])
    db.flush()
    rebuild_edited_text(db, tr)
    rec.active_transcript_id = tr.id
    if dur_ms:
        rec.duration_ms = dur_ms
    return tr


def run_transcription(recording_id: int, model_id: str | None = None) -> None:
    """Background job: uploaded -> transcribing -> ready | failed."""
    from ..db import SessionLocal

    s = get_settings()
    model = model_id or s.elevenlabs_stt_model
    db = SessionLocal()
    try:
        rec = db.get(Recording, recording_id)
        if rec is None:
            return
        rec.status = "transcribing"
        rec.error_message = None
        db.commit()
        path = resolve(rec.storage_path)
        if rec.duration_ms is None:
            rec.duration_ms = probe_duration_ms(path)
            db.commit()
        if rec.duration_ms is not None and rec.duration_ms < 100:
            raise STTError("too_short", "Audio is shorter than 100 ms.")
        from . import stt_usage

        before = stt_usage.credits_used()
        resp = call_scribe(path, model, rec.mime_type)
        store_transcript(db, rec, model, resp)
        rec.status = "ready"
        db.commit()
        if rec.duration_ms:
            import time

            time.sleep(2)  # let ElevenLabs update the counter
            stt_usage.record_sample(model, rec.duration_ms / 1000, before, stt_usage.credits_used())
    except STTError as e:
        db.rollback()
        _fail(db, recording_id, e.message)
    except Exception as e:  # noqa: BLE001
        log.exception("Transcription failed")
        db.rollback()
        _fail(db, recording_id, f"Unexpected error: {e}")
    finally:
        db.close()


def _fail(db: Session, recording_id: int, message: str) -> None:
    rec = db.get(Recording, recording_id)
    if rec is not None:
        rec.status = "failed"
        rec.error_message = message[:2000]
        db.commit()
