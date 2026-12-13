"""Second AI (Google Gemini): model listing / online check, word checker, translation."""
from __future__ import annotations

import json
import logging
import re
import time

import httpx

from ..config import get_settings

log = logging.getLogger("ai")

LANG_NAMES = {"en": "English", "ka": "Georgian", "ru": "Russian", "de": "German", "fr": "French", "tr": "Turkish"}


class AIError(Exception):
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _client(timeout: float | None = None) -> httpx.Client:
    s = get_settings()
    return httpx.Client(
        base_url=s.gemini_base_url.rstrip("/"),
        headers={"x-goog-api-key": s.gemini_api_key},
        timeout=httpx.Timeout(timeout or s.ai_timeout_seconds, connect=15),
    )


def _raise_for(r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    try:
        msg = r.json().get("error", {}).get("message", "")
    except Exception:
        msg = r.text[:200]
    if r.status_code in (400, 403) and ("API key" in msg or "API_KEY" in msg or "permission" in msg.lower()):
        raise AIError("bad_api_key", "Gemini API key missing or wrong (check GEMINI_API_KEY in backend/.env).", 401)
    if r.status_code == 429:
        raise AIError("rate_limited", "Gemini free-tier limit reached. Wait a minute (or until tomorrow for the daily limit) and try again.", 429)
    if r.status_code == 404:
        raise AIError("model_not_found", f"Gemini model not available: {msg}", 404)
    raise AIError("provider_error", f"Gemini error {r.status_code}: {msg}")


# ------------------------------------------------------------------ models / health

_EXCLUDE = ("transcribe", "banana", "omni", "customtools", "embedding", "image", "tts", "audio", "live", "aqa", "vision", "learnlm", "gemma", "robotics", "computer")


def _version(mid: str) -> float:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", mid)
    return float(m.group(1)) if m else 0.0


def _rank(mid: str) -> tuple:
    """Higher is better: newer version, stable before preview/exp, flash before flash-lite."""
    unstable = any(x in mid for x in ("preview", "exp", "experimental"))
    lite = "lite" in mid
    dated = bool(re.search(r"-\d{3}$|-\d{2}-\d{4}$|-\d{4}$", mid))
    return (_version(mid), not unstable, not lite, not dated, -len(mid))


def list_models() -> list[dict]:
    s = get_settings()
    if not s.gemini_key_set:
        raise AIError("no_api_key", "Add GEMINI_API_KEY to backend/.env and restart the backend.", 400)
    out = []
    token = None
    try:
        with _client(20) as c:
            for _ in range(5):
                r = c.get("/v1beta/models", params={"pageSize": 200, **({"pageToken": token} if token else {})})
                _raise_for(r)
                body = r.json()
                for m in body.get("models", []):
                    mid = m.get("name", "").removeprefix("models/")
                    if "generateContent" not in m.get("supportedGenerationMethods", []):
                        continue
                    if not mid.startswith("gemini") or any(x in mid for x in _EXCLUDE):
                        continue
                    out.append({"id": mid, "name": m.get("displayName") or mid, "description": (m.get("description") or "")[:200]})
                token = body.get("nextPageToken")
                if not token:
                    break
    except httpx.TransportError as e:
        raise AIError("offline", f"Can't reach Gemini ({e.__class__.__name__}). Check your internet connection.", 503)
    out.sort(key=lambda m: _rank(m["id"]), reverse=True)
    return out


def default_model(models: list[dict]) -> str | None:
    s = get_settings()
    ids = [m["id"] for m in models]
    if s.ai_model and s.ai_model in ids:
        return s.ai_model
    flash = [i for i in ids if "flash" in i]
    return (flash or ids or [None])[0]


def check_model(model_id: str) -> dict:
    s = get_settings()
    if not s.gemini_key_set:
        raise AIError("no_api_key", "Add GEMINI_API_KEY to backend/.env and restart the backend.", 400)
    t0 = time.perf_counter()
    try:
        with _client(15) as c:
            r = c.get(f"/v1beta/models/{model_id}")
            _raise_for(r)
    except httpx.TransportError as e:
        raise AIError("offline", f"Can't reach Gemini ({e.__class__.__name__}).", 503)
    return {"latency_ms": int((time.perf_counter() - t0) * 1000)}


# ------------------------------------------------------------------ generation


def generate_json(model_id: str, system: str, prompt: str, schema: dict, temperature: float = 0.2) -> dict:
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json", "responseSchema": schema},
    }
    last: AIError | None = None
    for attempt in range(2):
        try:
            with _client() as c:
                r = c.post(f"/v1beta/models/{model_id}:generateContent", json=body)
            if r.status_code >= 500:
                last = AIError("provider_error", f"Gemini is unavailable ({r.status_code}).")
                time.sleep(2 * (attempt + 1))
                continue
            _raise_for(r)
            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                reason = (data.get("promptFeedback") or {}).get("blockReason", "no answer")
                raise AIError("empty_response", f"Gemini returned no answer ({reason}).")
            text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                m = re.search(r"\{.*\}", text, re.S)
                if m:
                    return json.loads(m.group(0))
                raise AIError("bad_response", "Gemini returned an answer that isn't valid JSON.")
        except httpx.TransportError as e:
            last = AIError("offline", f"Can't reach Gemini ({e.__class__.__name__}).", 503)
            time.sleep(2)
    raise last or AIError("provider_error", "Gemini call failed")


# ------------------------------------------------------------------ word checker

CHECK_SYSTEM = """You proofread automatic speech-recognition (ASR) output in Georgian.
You get numbered words. Find words that were most likely mis-recognised: a word that does not fit the
meaning of the sentence or the whole text, a non-existent word, a similar-sounding wrong word, a broken
name, or a wrong grammatical form that changes the meaning. Use the whole text to understand the topic.
Be conservative: do NOT flag correct words, style choices, filler words, or missing punctuation.
level "red" = you are about 99% sure the word is wrong. level "yellow" = it looks suspicious but you are not sure.
suggestion = the corrected Georgian word (or words separated by a space) as it should appear; empty if unsure.
reason = one short sentence in {reason_lang}."""

CHECK_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "flags": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "index": {"type": "INTEGER"},
                    "level": {"type": "STRING", "enum": ["yellow", "red"]},
                    "reason": {"type": "STRING"},
                    "suggestion": {"type": "STRING"},
                },
                "required": ["index", "level", "reason"],
            },
        }
    },
    "required": ["flags"],
}

CHUNK = 700
CONTEXT = 60


def check_words(model_id: str, words: list[str], reason_lang: str = "en") -> list[dict]:
    """Returns [{index, level, reason, suggestion}] with indexes into `words`."""
    system = CHECK_SYSTEM.format(reason_lang=LANG_NAMES.get(reason_lang, "English"))
    summary_text = " ".join(words)
    if len(summary_text) > 12000:
        summary_text = summary_text[:12000] + " …"
    flags: dict[int, dict] = {}
    for start in range(0, len(words), CHUNK):
        end = min(start + CHUNK, len(words))
        lo, hi = max(0, start - CONTEXT), min(len(words), end + CONTEXT)
        lines = [f"{i}: {words[i]}" for i in range(lo, hi)]
        prompt = (
            f"Whole transcript (for context):\n{summary_text}\n\n"
            f"Check ONLY words with numbers {start} to {end - 1}. Words outside that range are context.\n"
            + "\n".join(lines)
        )
        out = generate_json(model_id, system, prompt, CHECK_SCHEMA)
        for f in out.get("flags", []):
            try:
                i = int(f.get("index"))
            except (TypeError, ValueError):
                continue
            if not (start <= i < end):
                continue
            level = "red" if f.get("level") == "red" else "yellow"
            sug = (f.get("suggestion") or "").strip()[:255]
            if sug == words[i]:
                if level == "yellow":
                    continue  # AI agrees with the word
                sug = ""
            prev = flags.get(i)
            if prev is None or (level == "red" and prev["level"] == "yellow"):
                flags[i] = {"index": i, "level": level, "reason": (f.get("reason") or "").strip()[:500], "suggestion": sug}
    return sorted(flags.values(), key=lambda x: x["index"])


# ------------------------------------------------------------------ translation

TRANSLATE_SYSTEM = """You translate transcripts of spoken {src} into natural, accurate {dst}.
Keep the meaning, tone and names. Speech-recognition errors may exist: translate what was most likely said.
Return exactly one translated string per input paragraph, in the same order."""

TRANSLATE_SCHEMA = {
    "type": "OBJECT",
    "properties": {"paragraphs": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["paragraphs"],
}


def translate_paragraphs(model_id: str, paragraphs: list[str], dst: str = "en", src: str = "ka") -> list[str]:
    system = TRANSLATE_SYSTEM.format(src=LANG_NAMES.get(src, src), dst=LANG_NAMES.get(dst, dst))
    out: list[str] = []
    batch: list[str] = []
    size = 0

    def flush():
        nonlocal batch, size
        if not batch:
            return
        prompt = "Paragraphs (JSON array):\n" + json.dumps(batch, ensure_ascii=False)
        res = generate_json(model_id, system, prompt, TRANSLATE_SCHEMA, temperature=0.3).get("paragraphs", [])
        res = [str(x) for x in res][: len(batch)]
        res += [""] * (len(batch) - len(res))
        out.extend(res)
        batch, size = [], 0

    for p in paragraphs:
        if batch and (size + len(p) > 8000 or len(batch) >= 40):
            flush()
        batch.append(p)
        size += len(p)
    flush()
    return out
