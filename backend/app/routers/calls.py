"""Phone calls answered by the AI and their AI-written notes.

phone_agent creates the call when it starts (status "live"), updates it every few seconds while the
call goes on (transcript + stereo recording: client left, AI right), and finishes it at the end.
If the agent is killed mid-call, the call is finished here once it stops updating (STALE_AFTER_S).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..errors import ApiError
from ..models import AppSetting, CallNote
from ..services import ai_llm as ai
from ..services import call_facts, call_rescribe, call_verify
from ..services.call_moments import number_digits

router = APIRouter(tags=["calls"])
log = logging.getLogger("calls")

STALE_AFTER_S = 90  # a live call with no update for this long is treated as ended (agent closed)
MAX_AUDIO_BYTES = 300 * 1024 * 1024


class Turn(BaseModel):
    role: str = Field(pattern=r"^(client|ai)$")
    text: str = Field(max_length=5000)
    start: float | None = Field(default=None, ge=0)  # seconds from the start of the recording
    end: float | None = Field(default=None, ge=0)
    interrupted: bool = False  # the AI was cut off by the client
    partial: bool = False  # still being said when this was saved
    heard: str | None = Field(default=None, max_length=5000)  # speech recognition's words, when misheard words were fixed in text
    ignored: bool = False  # heard on the line but not said to the AI (TV, background talk): no reply, not in the note
    ignore_reason: str | None = Field(default=None, max_length=200)
    timing: dict[str, float] | None = None  # how long this turn/reply took, in seconds (phone_agent turn_timing.py)
    from_recording: bool = False  # text heard again from the finished recording (Scribe); live text is in "heard"


class NumberMoment(BaseModel):
    """Where in the recording the caller said a phone number (sent by phone_agent, number_moments.py)."""

    key: str = Field(max_length=40, pattern=r"^[A-Za-z0-9_-]+$")  # stable for the whole call
    kind: str = Field(default="phone", pattern=r"^(phone|number)$")
    start: float = Field(ge=0)  # seconds from the start of the recording
    end: float = Field(ge=0)
    heard: str = Field(default="", max_length=60)  # digits as heard, in the caller's groups: "599 37 10 12"
    heard_text: str = Field(default="", max_length=500)  # the words speech recognition wrote
    digits: int = Field(default=0, ge=0, le=40)
    expected: int | None = Field(default=None, ge=0, le=40)  # digits a Georgian number of this kind has
    status: str = Field(default="check", pattern=r"^(ok|incomplete|too_long|unclear|check)$")
    confidence: float | None = Field(default=None, ge=0, le=1)  # speech recognition's least sure word
    low_confidence: bool = False
    timing: str = Field(default="words", pattern=r"^(words|segment|estimate)$")  # how exact start/end are


class CallIn(BaseModel):
    caller_number: str | None = Field(default=None, max_length=40)
    dialed_number: str | None = Field(default=None, max_length=40)
    started_at: datetime | None = None
    ended_at: datetime | None = None  # while live: the time of this update
    transcript: list[Turn] = Field(default_factory=list, max_length=2000)
    live: bool = False  # the call is still going on: save it, but write no note yet
    numbers: list[NumberMoment] | None = Field(default=None, max_length=500)  # None: agent sent none, keep the old
    audio_follows: bool = False  # the finished recording comes right after: re-transcribe it, then write the note


def _naive_utc(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc)
    return d.replace(tzinfo=None)


def _audio_file(c: CallNote):
    return get_settings().storage_path / c.audio_path if c.audio_path else None


def _facts(c: CallNote) -> dict:
    busy = c.status in ("live", "pending") or c.id in _noting or c.id in _refining or c.id in _verifying
    return call_facts.facts(c, busy)


def _out(c: CallNote, full: bool = True) -> dict:
    d = {
        "id": c.id,
        "caller_number": c.caller_number,
        "dialed_number": c.dialed_number,
        "started_at": c.started_at.isoformat() if c.started_at else None,
        "ended_at": c.ended_at.isoformat() if c.ended_at else None,
        "duration_s": c.duration_s,
        "status": c.status,
        "error_message": c.error_message,
        "note": c.note,
        "note_model": c.note_model,
        "is_read": c.is_read,
        "has_audio": bool(c.audio_path),
        "audio_bytes": c.audio_bytes,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
    d["facts"] = _facts(c)
    d["level"] = call_facts.worst(d["facts"])
    nums = c.numbers or []
    # the callback number for the summary, digits only (the note AI sometimes writes words: "ხუთი ცხრა 96")
    digits, extra = number_digits((c.note or {}).get("callback_number"))
    if not digits:  # no note (or no number in it): the number heard again from the recording
        digits = next((n["ai_check"]["value"] for n in nums if (n.get("ai_check") or {}).get("agree", 0) >= 2), "")
    d["callback_digits"], d["callback_extra"] = digits, extra
    d["numbers_count"] = len(nums)
    d["numbers_open"] = sum(1 for n in nums if not n.get("verified"))  # not checked by a person yet
    if full:
        d["transcript"] = c.transcript or []
        d["numbers"] = nums
    return d


_KEPT_FIELDS = ("verified", "verified_at", "ai_check")


def _merge_numbers(old: list[dict], new: list[NumberMoment]) -> list[dict]:
    """The agent's newest markers, keeping what a person checked. A checked marker the agent no longer
    sends (its words were joined into another one) is kept too, so a person's work is never lost."""
    by_key = {n.get("key"): n for n in old}
    out = []
    for m in new:
        d = m.model_dump()
        prev = by_key.pop(m.key, None) or {}
        d.update({k: prev[k] for k in _KEPT_FIELDS if prev.get(k)})
        out.append(d)
    out += [n for n in by_key.values() if n.get("verified")]
    out.sort(key=lambda n: n.get("start") or 0)
    return out


def _check_token(token: str | None):
    want = get_settings().phone_agent_token
    if want and not (token and secrets.compare_digest(token, want)):
        raise ApiError(401, "bad_token", "Wrong or missing X-Agent-Token")


def _note_lang(db: Session) -> str:
    row = db.get(AppSetting, "language")
    return row.setting_value if row and row.setting_value in ("ka", "en") else "ka"


NOTE_ROUNDS_S = (0, 5, 20, 45)  # waits before each round over all models: "busy" (503) usually passes in seconds


async def _write_note(model: str | None, turns: list[dict], caller: str | None, started: str | None, lang: str) -> tuple[dict, str]:
    """The note and the model that wrote it. A busy, slow or used-up model: the next one writes it (other Gemini
    models, then Groq / Mistral); all of them busy: again after a wait. Raises the first model's error at the end."""
    first_err: ai.AIError | None = None
    for wait in NOTE_ROUNDS_S:
        await asyncio.sleep(wait)
        try:
            models = await asyncio.to_thread(ai.list_models)
        except ai.AIError as e:
            first_err = first_err or e
            if e.code in ("no_api_key", "bad_api_key"):  # waiting does not help
                break
            continue
        fast = get_settings().call_note_model
        # a quick model by default: the note is ready seconds after the call (the fields are then checked
        # by ear anyway); the bigger models took 30-50 s
        first = model or (fast if fast and fast in {m["id"] for m in models} else ai.default_model(models))
        if not first:
            raise first_err or ai.AIError("no_model", "No AI model available", 502)
        for m in ai.fallback_models(models, first):
            try:
                return await asyncio.to_thread(ai.summarize_call, m, turns, caller, started, lang), m
            except ai.AIError as e:
                log.warning("call note: %s failed (%s)", m, e.message)
                first_err = first_err or e
    raise first_err or ai.AIError("no_model", "No AI model available", 502)


async def _summarize(cid: int, model: str | None = None) -> None:
    """Writes the AI call note. Never raises: a failure is stored on the row so it can be retried."""
    def load():
        with SessionLocal() as db:
            c = db.get(CallNote, cid)
            if c is None:
                return None
            return (c.transcript or [], c.caller_number, c.started_at.isoformat() if c.started_at else None, _note_lang(db))

    data = await asyncio.to_thread(load)
    if data is None:
        return
    turns, caller, started, lang = data
    turns = [t for t in turns if not t.get("ignored")]  # noise the agent did not answer stays out of the note
    note, err, used = None, None, None
    if not any(t.get("role") == "client" and t.get("text") for t in turns):
        note, used = {"summary": "", "category": "other", "sentiment": "neutral", "follow_up": False, "key_points": [], "empty": True}, None
    else:
        try:
            note, used = await _write_note(model, turns, caller, started, lang)
        except ai.AIError as e:
            err = e.message
        except Exception as e:  # noqa: BLE001
            log.exception("call note failed")
            err = f"{e.__class__.__name__}: {e}"

    def save():
        with SessionLocal() as db:
            c = db.get(CallNote, cid)
            if c is None or c.status == "live":  # the call went on meanwhile: the final update notes it again
                return
            if note is not None:
                checked = ((c.note or {}).get("verify") or {}).get("checked")
                if checked:  # written again: what a person confirmed or typed stays
                    note.update({_NOTE_KEY[f]: x["value"] for f, x in checked.items() if f in _NOTE_KEY})
                    note["verify"] = {"status": "done", "done": 0, "total": 0, "fields": {}, "checked": checked}
                c.note, c.note_model, c.status, c.error_message = note, used, "done", None
            else:
                c.status, c.error_message = "failed", (err or "unknown error")[:2000]
            db.commit()

    await asyncio.to_thread(save)


_noting: set[int] = set()  # calls whose note is being written (again) right now


async def _note_and_verify(cid: int, model: str | None = None) -> None:
    _noting.add(cid)
    try:
        await _summarize(cid, model)
    finally:
        _noting.discard(cid)
    await _verify(cid)


_refining: set[int] = set()  # calls whose recording is being re-transcribed right now
NOTE_WAIT_S = 180  # a finished call whose recording never arrived gets its note anyway after this long


async def _refine_and_summarize(cid: int) -> None:
    """The caller's words heard again from the whole recording with Scribe (much better Georgian than live),
    then the call note. A Scribe failure only means the live text is used."""
    if cid in _refining:
        return
    _refining.add(cid)
    try:
        s = get_settings()

        def load():
            with SessionLocal() as db:
                c = db.get(CallNote, cid)
                if c is None or c.status == "live":
                    return None
                f = _audio_file(c)
                return (c.transcript or []), list(c.numbers or []), (f if f is not None and f.exists() else None)

        data = await asyncio.to_thread(load)
        if data is None:
            return
        turns, numbers, audio = data
        if s.call_rescribe and s.api_key_set and audio is not None and any(t.get("role") == "client" for t in turns):
            try:
                words = await asyncio.to_thread(call_rescribe.scribe_client_words, audio)
                new_turns, changed = call_rescribe.merge_into_turns(turns, words, numbers)
                if changed:
                    def save():
                        with SessionLocal() as db:
                            c = db.get(CallNote, cid)
                            if c is not None and c.status != "live":
                                c.transcript = new_turns
                                db.commit()

                    await asyncio.to_thread(save)
                log.info("call %s: %d lines improved from the recording", cid, changed)
            except Exception as e:  # noqa: BLE001
                log.warning("call %s: recording not re-transcribed (%s); the live text is used", cid, getattr(e, "message", e))
        await _summarize(cid)
        await _verify(cid)
    finally:
        _refining.discard(cid)


_verifying: set[int] = set()


def _save_verify(cid: int, result: dict, fixed: dict | None = None) -> None:
    """fixed: field -> the value all the listens heard instead of the note's (written into the note,
    unless a person already checked that field)."""
    with SessionLocal() as db:
        c = db.get(CallNote, cid)
        if c is not None and isinstance(c.note, dict):
            mine = (c.note.get("verify") or {}).get("checked") or {}
            for field, value in (fixed or {}).items():
                if field not in mine:
                    c.note = {**c.note, _NOTE_KEY[field]: value}
            now = dict(result)
            checked = (c.note.get("verify") or {}).get("checked")
            if checked:  # a person may confirm a field while the check is running
                now["checked"] = checked
            c.note = {**c.note, "verify": now}
            db.commit()


def _save_number_check(cid: int, check: dict | None) -> None:
    """The number heard again from the recording, kept at the moment it was said (the last one with digits).
    It is there even when the AI note could not be written."""
    with SessionLocal() as db:
        c = db.get(CallNote, cid)
        if c is None or not check:
            return
        nums = [dict(n) for n in c.numbers or []]
        phones = [n for n in nums if n.get("kind") == "phone"]
        target = next((n for n in reversed(phones) if n.get("digits")), phones[-1] if phones else None)
        if target is None:
            return
        target["ai_check"] = check
        c.numbers = nums
        db.commit()


async def _verify(cid: int) -> None:
    """Listens 3 times to each moment the caller said their name, number, reason and time (call_verify.py).
    Never raises; progress and results go to note["verify"]."""
    s = get_settings()
    if not s.call_verify or cid in _verifying:
        return
    _verifying.add(cid)
    try:
        def load():
            with SessionLocal() as db:
                c = db.get(CallNote, cid)
                if c is None or c.status not in ("done", "failed") or (c.note or {}).get("empty"):
                    return None
                f = _audio_file(c)
                if f is None or not f.exists():
                    return None
                return dict(c.note or {}), list(c.transcript or []), list(c.numbers or []), f, c.started_at

        data = await asyncio.to_thread(load)
        if data is None:
            return
        note, turns, numbers, audio, at = data
        todo = call_verify.fields_to_check(note, numbers, turns)
        if not todo:
            return
        result: dict = {"status": "running", "done": 0, "total": len(todo), "fields": {}}
        await asyncio.to_thread(_save_verify, cid, result)
        try:
            models = await asyncio.to_thread(ai.list_models)
            listeners = call_verify.listen_models(models)
            first = ai.default_model(models)
            # the fast listener models judge first (a few words to compare); busy: the next one judges
            judges = list(dict.fromkeys([*listeners, *([first] if first else [])]))
        except Exception as e:  # noqa: BLE001
            # the list of models failed: the configured ones may still answer
            listeners = judges = [m.strip() for m in s.call_verify_models.split(",") if m.strip()]
            log.warning("call %s: no AI models for the check (%s)", cid, getattr(e, "message", e))
        lock = asyncio.Lock()

        async def one(field: str, value: str, times: list[float]) -> None:
            ranges = [(float(n["start"]), float(n["end"])) for n in numbers if n.get("kind") == "phone" and n.get("digits")
                      and n.get("start") is not None and n.get("end") is not None] if field == "number" else []
            spans = call_verify.clip_spans(turns, times, ranges)
            try:
                if not spans:
                    raise RuntimeError("no moment in the recording")
                wav = await asyncio.to_thread(call_verify.cut_clip, audio, spans)
                r = await asyncio.to_thread(call_verify.verify_field, field, value, wav, listeners, judges, at)
                r.update(start=spans[0][0], end=spans[-1][1], spans=spans)
            except Exception as e:  # noqa: BLE001
                log.warning("call %s: %s not checked (%s)", cid, field, e)
                r = {"value": value, "error": str(e)[:200], "spans": spans}
            await done(field, r)

        async def search(missing: dict[str, str]) -> None:
            """The values without a known moment, all at once in everything the caller said."""
            try:
                wav = await asyncio.to_thread(call_verify.cut_clip, audio, call_verify.everything_said(turns))
                got = await asyncio.to_thread(call_verify.search_fields, missing, wav, listeners, judges, at)
            except Exception as e:  # noqa: BLE001
                log.warning("call %s: %s not looked for (%s)", cid, ", ".join(missing), e)
                got = {f: {"value": v, "error": str(e)[:200]} for f, v in missing.items()}
            for field, r in got.items():
                await done(field, r)

        async def done(field: str, r: dict) -> None:
            async with lock:  # each field shows on the website as soon as it is done
                result["fields"][field] = r
                result["done"] += 1
                # a value heard differently is corrected at once, not when the slowest field is done
                await asyncio.to_thread(_save_verify, cid, result, {field: r["value"]} if r.get("corrected_from") is not None else None)
                if field == "number":
                    await asyncio.to_thread(_save_number_check, cid, call_verify.number_heard(r))

        missing = {f: v for f, (v, times) in todo.items() if not times}
        jobs = [one(f, v, times) for f, (v, times) in todo.items() if times]
        await asyncio.gather(*jobs, *([search(missing)] if missing else []))  # all fields at once
        result["status"] = "done"
        await asyncio.to_thread(_save_verify, cid, result)
        log.info("call %s checked by ear: %s", cid,
                 ", ".join(f"{k} {v.get('percent')}%" for k, v in result["fields"].items()))
    except Exception:  # noqa: BLE001
        log.exception("call %s: check by ear failed", cid)
        await asyncio.to_thread(_end_verify, cid)
    finally:
        _verifying.discard(cid)


def _end_verify(cid: int) -> None:
    """A check that broke off is not left "running" forever."""
    with SessionLocal() as db:
        c = db.get(CallNote, cid)
        v = (c.note or {}).get("verify") if c is not None else None
        if v and v.get("status") == "running":
            c.note = {**c.note, "verify": {**v, "status": "done"}}
            db.commit()


def _apply(c: CallNote, body: CallIn) -> None:
    c.caller_number = body.caller_number
    c.dialed_number = body.dialed_number
    c.started_at = _naive_utc(body.started_at)
    c.ended_at = _naive_utc(body.ended_at)
    c.duration_s = max(0, int((c.ended_at - c.started_at).total_seconds())) if c.started_at and c.ended_at else None
    c.transcript = [t.model_dump(exclude_defaults=True) | {"role": t.role, "text": t.text} for t in body.transcript]
    if body.numbers is not None:
        c.numbers = _merge_numbers(c.numbers or [], body.numbers)


@router.post("/calls")
async def create_call(body: CallIn, background: BackgroundTasks, x_agent_token: str | None = Header(default=None)):
    """Saves the call at once. A finished call gets its AI note right after the response (pending -> done/failed)."""
    _check_token(x_agent_token)

    def add():
        with SessionLocal() as db:
            c = CallNote(status="live" if body.live else "pending")
            _apply(c, body)
            db.add(c)
            db.commit()
            return c.id

    try:
        cid = await asyncio.to_thread(add)
    except Exception as e:  # noqa: BLE001
        log.exception("could not save call")
        if "call_notes" in str(e) and ("exist" in str(e).lower() or "1146" in str(e)):
            raise ApiError(500, "db_not_updated", "The call_notes table is missing: close SmenX and start it again (it updates the database), or run setup.ps1")
        raise
    if not body.live and not body.audio_follows:
        background.add_task(_note_and_verify, cid)
    return {"id": cid, "status": "live" if body.live else "pending"}


@router.put("/calls/{cid}")
async def update_call(cid: int, body: CallIn, background: BackgroundTasks, x_agent_token: str | None = Header(default=None)):
    """phone_agent: newer transcript of a call (live = still going on; live=false = the call ended)."""
    _check_token(x_agent_token)

    def save():
        with SessionLocal() as db:
            c = db.get(CallNote, cid)
            if c is None:
                raise ApiError(404, "not_found", "Call not found")
            _apply(c, body)
            c.status = "live" if body.live else "pending"
            c.error_message = None
            db.commit()

    await asyncio.to_thread(save)
    if not body.live and not body.audio_follows:  # with audio_follows the note waits for the recording
        background.add_task(_note_and_verify, cid)
    return {"id": cid, "status": "live" if body.live else "pending"}


@router.put("/calls/{cid}/audio")
async def put_call_audio(cid: int, request: Request, background: BackgroundTasks,
                         x_agent_token: str | None = Header(default=None)):
    """phone_agent: the call's recording so far (Ogg Opus, stereo: client left, AI right). Replaces the old one."""
    _check_token(x_agent_token)
    with SessionLocal() as db:
        if db.get(CallNote, cid) is None:
            raise ApiError(404, "not_found", "Call not found")
    name = f"call-{cid}.ogg"
    target = get_settings().storage_path / name
    tmp = target.with_suffix(".part")
    size = 0
    with open(tmp, "wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_AUDIO_BYTES:
                f.close()
                tmp.unlink(missing_ok=True)
                raise ApiError(413, "too_large", "Recording is too large")
            f.write(chunk)
    os.replace(tmp, target)  # the player never sees a half-written file

    def save():
        with SessionLocal() as db:
            c = db.get(CallNote, cid)
            if c is None:
                return False
            c.audio_path, c.audio_bytes = name, size
            db.commit()
            return c.status == "pending" and c.note is None  # the call has ended: its final recording

    if await asyncio.to_thread(save):
        background.add_task(_refine_and_summarize, cid)
    return {"ok": True, "bytes": size}


@router.get("/calls/{cid}/audio")
def get_call_audio(cid: int, db: Session = Depends(get_db)):
    c = db.get(CallNote, cid)
    f = _audio_file(c) if c else None
    if f is None or not f.exists():
        raise ApiError(404, "not_found", "This call has no recording")
    # FileResponse answers Range requests, so the player can seek
    return FileResponse(f, media_type="audio/ogg", headers={"Cache-Control": "no-cache"})


def _finish_stale(db: Session, background: BackgroundTasks) -> None:
    """Live calls whose agent stopped updating (window closed, PC crashed) are ended and noted."""
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=STALE_AFTER_S)
    stale = db.scalars(select(CallNote).where(CallNote.status == "live")).all()
    for c in stale:
        last = c.ended_at or c.started_at
        if last is None or last < cutoff:
            c.status = "pending"
            db.commit()
            background.add_task(_refine_and_summarize, c.id)
    # finished calls still waiting for their recording (the agent was closed before sending it): note them anyway
    note_cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=NOTE_WAIT_S)
    waiting = db.scalars(select(CallNote).where(CallNote.status == "pending")).all()
    for c in waiting:
        last = c.ended_at or c.started_at
        if c.id not in _refining and c.id not in _noting and c.error_message is None and (last is None or last < note_cutoff):
            background.add_task(_refine_and_summarize, c.id)


@router.get("/calls")
def list_calls(background: BackgroundTasks, page: int = 1, page_size: int = 30, db: Session = Depends(get_db)):
    _finish_stale(db, background)
    page_size = max(1, min(page_size, 1000))
    q = select(CallNote).order_by(CallNote.created_at.desc(), CallNote.id.desc())
    total = db.scalar(select(func.count()).select_from(CallNote))
    unread = db.scalar(select(func.count()).select_from(CallNote).where(CallNote.is_read.is_(False)))
    rows = db.scalars(q.options(defer(CallNote.transcript)).offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    return {"items": [_out(c, full=False) for c in rows], "total": total, "unread": unread}


@router.get("/people")
def list_people(background: BackgroundTasks, db: Session = Depends(get_db)):
    """Everybody who called, one row each, with the visit they asked for (services/call_facts.py)."""
    _finish_stale(db, background)
    rows = db.scalars(select(CallNote).where(CallNote.status.in_(("done", "failed"))).options(defer(CallNote.transcript))
                      .order_by(CallNote.id.desc())).all()
    return {"items": call_facts.people([(c, _facts(c)) for c in rows])}


@router.get("/calls/{cid}")
def get_call(cid: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    _finish_stale(db, background)
    c = db.get(CallNote, cid)
    if c is None:
        raise ApiError(404, "not_found", "Call not found")
    if ((c.note or {}).get("verify") or {}).get("status") == "running" and cid not in _verifying and c.status == "done":
        background.add_task(_verify, cid)  # the backend was closed in the middle of this check: do it again
    return {"call": _out(c)}


class CallPatch(BaseModel):
    is_read: bool | None = None


@router.patch("/calls/{cid}")
def patch_call(cid: int, body: CallPatch, db: Session = Depends(get_db)):
    c = db.get(CallNote, cid)
    if c is None:
        raise ApiError(404, "not_found", "Call not found")
    if body.is_read is not None:
        c.is_read = body.is_read
    db.commit()
    return {"call": _out(c)}


class NumberCheck(BaseModel):
    verified: str | None = Field(default=None, max_length=40)  # the right number; None or "" = not checked


def _clean_number(raw: str) -> str:
    """'+995 599-37-10-12' -> '+995 599 37 10 12': digits in the groups typed, one space between."""
    s = re.sub(r"[\s\-().]+", " ", raw.strip()).strip()
    if not re.fullmatch(r"\+?\d+(?: \d+)*", s):
        raise ApiError(422, "bad_number", "Type the number with digits only (spaces are fine)")
    if len(re.sub(r"\D", "", s)) < 3:
        raise ApiError(422, "bad_number", "The number is too short")
    return s


@router.patch("/calls/{cid}/numbers/{key}")
def check_number(cid: int, key: str, body: NumberCheck, db: Session = Depends(get_db)):
    """A person listened to the moment and typed or confirmed the right number (or took the check back)."""
    c = db.get(CallNote, cid)
    if c is None:
        raise ApiError(404, "not_found", "Call not found")
    nums = [dict(n) for n in (c.numbers or [])]
    m = next((n for n in nums if n.get("key") == key), None)
    if m is None:
        raise ApiError(404, "not_found", "This number moment is not in the call")
    if body.verified and body.verified.strip():
        m["verified"] = _clean_number(body.verified)
        m["verified_at"] = datetime.now(timezone.utc).isoformat()
    else:
        m.pop("verified", None)
        m.pop("verified_at", None)
    c.numbers = nums  # a new list, so the JSON column is saved
    db.commit()
    return {"call": _out(c)}


class FieldCheck(BaseModel):
    value: str | None = Field(default=None, max_length=300)  # the right value; None or "" takes the check back


_NOTE_KEY = {"name": "client_name", "number": "callback_number", "wants": "wants", "time": "wanted_time"}


@router.patch("/calls/{cid}/fields/{field}")
def check_field(cid: int, field: str, body: FieldCheck, db: Session = Depends(get_db)):
    """A person listened to the moment and confirmed the name / number / reason / time, or typed the right one."""
    if field not in _NOTE_KEY:
        raise ApiError(404, "not_found", "Unknown field")
    c = db.get(CallNote, cid)
    if c is None:
        raise ApiError(404, "not_found", "Call not found")
    if c.status in ("live", "pending"):
        raise ApiError(409, "busy", "The note is still being written, try again in a moment")
    note = dict(c.note or {"summary": "", "category": "other", "sentiment": "neutral", "follow_up": False, "key_points": []})
    verify = dict(note.get("verify") or {})
    checked = dict(verify.get("checked") or {})
    value = (body.value or "").strip()
    if value:
        if field == "number":
            value = _clean_number(value)
        prev = checked.get(field) or {}
        original = prev["original"] if "original" in prev else str(note.get(_NOTE_KEY[field]) or "")
        checked[field] = {"value": value, "at": datetime.now(timezone.utc).isoformat(), "original": original}
        note[_NOTE_KEY[field]] = value
        note.pop("empty", None)
    else:
        old = checked.pop(field, None)
        if old:
            note[_NOTE_KEY[field]] = old.get("original") or ""
    verify["checked"] = checked
    note["verify"] = verify
    c.note = note
    db.commit()
    return {"call": _out(c)}


class SummarizeIn(BaseModel):
    model: str | None = Field(default=None, max_length=100)


@router.post("/calls/{cid}/verify")
async def verify_again(cid: int, background: BackgroundTasks):
    """Listen again to the name / number / reason / time moments (runs in the background)."""
    background.add_task(_verify, cid)
    return {"ok": True}


@router.post("/calls/{cid}/summarize")
async def resummarize(cid: int, body: SummarizeIn, background: BackgroundTasks):
    """"Try again": writes the note and checks it by ear in the background; the page shows "pending" meanwhile."""
    with SessionLocal() as db:
        c = db.get(CallNote, cid)
        if c is None:
            raise ApiError(404, "not_found", "Call not found")
        if c.status != "live" and cid not in _noting and cid not in _refining:
            _noting.add(cid)
            c.status, c.error_message = "pending", None
            db.commit()
            background.add_task(_note_and_verify, cid, body.model)
        return {"call": _out(c)}


@router.delete("/calls/{cid}")
def delete_call(cid: int, db: Session = Depends(get_db)):
    c = db.get(CallNote, cid)
    if c is None:
        raise ApiError(404, "not_found", "Call not found")
    f = _audio_file(c)
    if f is not None:
        f.unlink(missing_ok=True)
    db.delete(c)
    db.commit()
    return {"ok": True}
