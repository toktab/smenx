"""Second AI (Gemini, Groq, Mistral): model listing / online checks, word checker, translation.

Model ids are "<provider>:<model>", e.g. "groq:llama-3.3-70b-versatile". An id without a
prefix is a Gemini model (older saved settings)."""
from __future__ import annotations

import base64

import json
import logging
import re
import time

import httpx

from ..config import get_settings
from .call_moments import said_moments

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


def _gemini_list_models() -> list[dict]:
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


def _gemini_check_model(model_id: str) -> dict:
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


def _gemini_generate_json(model_id: str, system: str, prompt: str, schema: dict, temperature: float = 0.2,
                          audio: tuple[bytes, str] | None = None, timeout: float | None = None) -> dict:
    parts: list[dict] = [{"text": prompt}]
    if audio is not None:  # (bytes, mime type): Gemini listens to it
        parts.insert(0, {"inline_data": {"mime_type": audio[1], "data": base64.b64encode(audio[0]).decode("ascii")}})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json", "responseSchema": schema},
    }
    last: AIError | None = None
    for attempt in range(2):
        try:
            with _client(timeout) as c:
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
            if timeout and isinstance(e, httpx.TimeoutException):
                break  # the caller set a short limit and has another model to try: don't wait as long again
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
    small = provider_of(model_id) != "gemini"  # Groq/Mistral free tiers have small token-per-minute limits
    chunk, ctx_chars = (250, 3000) if small else (CHUNK, 12000)
    summary_text = " ".join(words)
    if len(summary_text) > ctx_chars:
        summary_text = summary_text[:ctx_chars] + " …"
    flags: dict[int, dict] = {}
    for start in range(0, len(words), chunk):
        end = min(start + chunk, len(words))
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
    limit = 8000 if provider_of(model_id) == "gemini" else 2500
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
        if batch and (size + len(p) > limit or len(batch) >= 40):
            flush()
        batch.append(p)
        size += len(p)
    flush()
    return out


# ------------------------------------------------------------------ providers (OpenAI-compatible: Groq, Mistral)

PROVIDERS = {
    "gemini": {"name": "Google Gemini"},
    "groq": {"name": "Groq"},
    "mistral": {"name": "Mistral"},
}


def provider_of(model_id: str) -> str:
    p, sep, _ = model_id.partition(":")
    return p if sep and p in PROVIDERS else "gemini"


def _bare(model_id: str) -> str:
    p, sep, rest = model_id.partition(":")
    return rest if sep and p in PROVIDERS else model_id


def _oa_conf(provider: str) -> tuple[str, str, str]:
    """(base_url, api_key, env var name)"""
    s = get_settings()
    if provider == "groq":
        return s.groq_base_url.rstrip("/"), s.groq_api_key, "GROQ_API_KEY"
    return s.mistral_base_url.rstrip("/"), s.mistral_api_key, "MISTRAL_API_KEY"


def _key_set(provider: str) -> bool:
    s = get_settings()
    if provider == "gemini":
        return s.gemini_key_set
    key = _oa_conf(provider)[1]
    return bool(key) and key != "your_key_here"


def _oa_raise(provider: str, r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    name, env = PROVIDERS[provider]["name"], _oa_conf(provider)[2]
    try:
        err = r.json()
        msg = (err.get("error") or {}).get("message") if isinstance(err.get("error"), dict) else (err.get("message") or err.get("detail") or "")
    except Exception:
        msg = r.text[:200]
    if r.status_code in (401, 403):
        raise AIError("bad_api_key", f"{name} API key missing or wrong (check {env} in backend/.env).", 401)
    if r.status_code == 402:
        hint = " Open console.mistral.ai, go to Billing and choose the free Experiment plan." if provider == "mistral" else ""
        raise AIError("no_plan", f"{name} account has no active plan yet.{hint}", 402)
    if r.status_code == 403 and "tier" in (msg or "").lower():
        raise AIError("tier_not_allowed", f"This {name} model isn't included in your plan. Pick another one.", 403)
    if r.status_code == 429:
        raise AIError("rate_limited", f"{name} free-tier limit reached. Wait a minute and try again.", 429)
    if r.status_code == 404:
        raise AIError("model_not_found", f"{name} model not available: {msg}", 404)
    raise AIError("provider_error", f"{name} error {r.status_code}: {msg}")


def _oa_client(provider: str, timeout: float | None = None) -> httpx.Client:
    base, key, _ = _oa_conf(provider)
    return httpx.Client(
        base_url=base,
        headers={"Authorization": f"Bearer {key}"},
        timeout=httpx.Timeout(timeout or get_settings().ai_timeout_seconds, connect=15),
    )


_OA_EXCLUDE = ("whisper", "tts", "guard", "embed", "moderation", "ocr", "audio", "vision", "voxtral", "transcribe", "prompt-guard", "orpheus", "playai", "compound")


def _oa_rank(provider: str, mid: str) -> tuple:
    prefs = {
        "groq": ("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "70b", "120b", "versatile"),
        "mistral": ("mistral-large-latest", "mistral-medium-latest", "large", "medium"),
    }[provider]
    score = next((len(prefs) - i for i, p in enumerate(prefs) if p in mid), 0)
    return (score, "latest" in mid, -len(mid))


def _oa_list_models(provider: str) -> list[dict]:
    name, env = PROVIDERS[provider]["name"], _oa_conf(provider)[2]
    if not _key_set(provider):
        raise AIError("no_api_key", f"Add {env} to backend/.env and restart the backend.", 400)
    try:
        with _oa_client(provider, 20) as c:
            r = c.get("/models")
            _oa_raise(provider, r)
            data = r.json().get("data", [])
    except httpx.TransportError as e:
        raise AIError("offline", f"Can't reach {name} ({e.__class__.__name__}).", 503)
    out, seen = [], set()
    for m in data:
        mid = m.get("id", "")
        if not mid or mid in seen or any(x in mid.lower() for x in _OA_EXCLUDE):
            continue
        if m.get("active") is False or m.get("deprecation"):
            continue
        caps = m.get("capabilities")
        if isinstance(caps, dict) and caps.get("completion_chat") is False:
            continue
        seen.add(mid)
        out.append({"id": f"{provider}:{mid}", "name": mid, "description": (m.get("description") or "")[:200]})
    out.sort(key=lambda x: _oa_rank(provider, x["name"]), reverse=True)
    return out


def _oa_check_model(provider: str, model: str) -> dict:
    """Tiny 1-token request: proves the key, the plan and the model all work (listing models alone doesn't)."""
    name = PROVIDERS[provider]["name"]
    if not _key_set(provider):
        raise AIError("no_api_key", f"Add {_oa_conf(provider)[2]} to backend/.env and restart the backend.", 400)
    t0 = time.perf_counter()
    try:
        with _oa_client(provider, 20) as c:
            r = c.post("/chat/completions", json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "Hi"}]})
            _oa_raise(provider, r)
    except httpx.TransportError as e:
        raise AIError("offline", f"Can't reach {name} ({e.__class__.__name__}).", 503)
    return {"latency_ms": int((time.perf_counter() - t0) * 1000)}


def _oa_generate_json(provider: str, model: str, system: str, prompt: str, schema: dict, temperature: float,
                      timeout: float | None = None) -> dict:
    name = PROVIDERS[provider]["name"]
    if not _key_set(provider):
        raise AIError("no_api_key", f"Add {_oa_conf(provider)[2]} to backend/.env and restart the backend.", 400)
    sys_full = system + "\n\nAnswer with ONLY a JSON object that matches this JSON schema (types in OpenAPI style):\n" + json.dumps(schema)
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": sys_full}, {"role": "user", "content": prompt}],
    }
    last: AIError | None = None
    for attempt in range(3):
        try:
            with _oa_client(provider, timeout) as c:
                r = c.post("/chat/completions", json=body)
            if r.status_code >= 500:
                last = AIError("provider_error", f"{name} is unavailable ({r.status_code}).")
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 429 and attempt < 2:
                wait = float(r.headers.get("retry-after") or 0) or 10.0 * (attempt + 1)
                last = AIError("rate_limited", f"{name} free-tier limit reached. Wait a minute and try again.", 429)
                time.sleep(min(wait, 30))
                continue
            _oa_raise(provider, r)
            choices = r.json().get("choices") or []
            text = (choices[0].get("message") or {}).get("content") if choices else None
            if not text:
                raise AIError("empty_response", f"{name} returned no answer.")
            if isinstance(text, list):  # Mistral can return content chunks
                text = "".join(x.get("text", "") for x in text if isinstance(x, dict))
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                m = re.search(r"\{.*\}", text, re.S)
                if m:
                    return json.loads(m.group(0))
                raise AIError("bad_response", f"{name} returned an answer that isn't valid JSON.")
        except httpx.TransportError as e:
            last = AIError("offline", f"Can't reach {name} ({e.__class__.__name__}).", 503)
            if timeout and isinstance(e, httpx.TimeoutException):
                break
            time.sleep(2)
    raise last or AIError("provider_error", f"{name} call failed")


# ------------------------------------------------------------------ public API (dispatch by provider)


def list_all() -> tuple[list[dict], list[dict]]:
    """(models, providers status). Models carry a "provider" field; providers without a key are reported, not raised."""
    models, providers = [], []
    for pid, p in PROVIDERS.items():
        try:
            ms = _gemini_list_models() if pid == "gemini" else _oa_list_models(pid)
            if pid != "gemini" and ms:
                try:  # listing works even without a plan; a 1-token call shows whether the account can actually generate
                    _oa_check_model(pid, _bare(ms[0]["id"]))
                except AIError as e:
                    if e.code in ("no_plan", "bad_api_key"):
                        raise
            for m in ms:
                m["provider"] = pid
            models += ms
            providers.append({"id": pid, "name": p["name"], "ok": True, "status": "online", "message": "Online", "count": len(ms)})
        except AIError as e:
            providers.append({"id": pid, "name": p["name"], "ok": False, "status": e.code, "message": e.message, "count": 0})
    return models, providers


def list_models() -> list[dict]:
    models, providers = list_all()
    if not models:
        errs = [p for p in providers if p["status"] != "no_api_key"] or providers
        raise AIError(errs[0]["status"], errs[0]["message"], 400 if errs[0]["status"] == "no_api_key" else 502)
    return models


def default_model(models: list[dict]) -> str | None:
    s = get_settings()
    ids = [m["id"] for m in models]
    if s.ai_model and s.ai_model in ids:
        return s.ai_model
    for pid in PROVIDERS:  # first provider that works, in order Gemini -> Groq -> Mistral
        mine = [m["id"] for m in models if m.get("provider") == pid]
        if mine:
            flash = [i for i in mine if "flash" in i] if pid == "gemini" else []
            return (flash or mine)[0]
    return None


def check_model(model_id: str) -> dict:
    p = provider_of(model_id)
    return _gemini_check_model(_bare(model_id)) if p == "gemini" else _oa_check_model(p, _bare(model_id))


def fallback_models(models: list[dict], first: str | None = None) -> list[str]:
    """Models to try in turn: `first`, two other Gemini Flash models (one is often busy while another is not),
    then the best model of every other provider that works."""
    out = [first] if first else []
    flash = [m["id"] for m in models if provider_of(m["id"]) == "gemini" and "flash" in m["id"] and m["id"] not in out]
    s = get_settings()
    named = [x.strip() for x in (s.call_verify_models or "").split(",")]
    flash.sort(key=lambda i: named.index(i) if i in named else len(named))  # the quick ones first
    out += flash[:2]
    for pid in PROVIDERS:
        if pid != "gemini":
            out += [m["id"] for m in models if provider_of(m["id"]) == pid and m["id"] not in out][:1]
    return out


def generate_json(model_id: str, system: str, prompt: str, schema: dict, temperature: float = 0.2,
                  timeout: float | None = None) -> dict:
    p = provider_of(model_id)
    if p == "gemini":
        return _gemini_generate_json(_bare(model_id), system, prompt, schema, temperature, timeout=timeout)
    return _oa_generate_json(p, _bare(model_id), system, prompt, schema, temperature, timeout)


def gemini_listen_json(model_id: str, system: str, prompt: str, schema: dict, audio: bytes, mime: str = "audio/wav",
                       timeout: float | None = None) -> dict:
    """Gemini hears a short audio clip and answers as JSON (Gemini models only)."""
    if provider_of(model_id) != "gemini":
        raise AIError("not_gemini", "Only Gemini models can listen to audio", 400)
    return _gemini_generate_json(_bare(model_id), system, prompt, schema, 0.0, audio=(audio, mime), timeout=timeout)


# ------------------------------------------------------------------ AI answerer

ANSWER_SYSTEM = """You are the voice/chat assistant of a business and you answer its clients.
Everything you know about the business is below. Use ONLY these facts for prices, services, hours,
addresses and policies. If the answer is not in the business info, say politely that you will check
and get back to them (or offer to connect them with a staff member). Never invent facts.
Reply in the same language the client speaks (usually Georgian), polite and formal (თქვენ form) but short:
one sentence, two at most. No filler openings ("რა თქმა უნდა", "გასაგებია"), no repeating the client's words,
one question at a time. Do not repeat the greeting in every reply.

BUSINESS INFO:
{business}"""

ANSWER_SCHEMA = {
    "type": "OBJECT",
    "properties": {"replies": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["replies"],
}


def answer_turns(model_id: str, turns: list[dict], business: str, greeting: str = "") -> list[str]:
    """turns: [{speaker, text}] in order. Returns one AI reply per turn."""
    system = ANSWER_SYSTEM.format(business=business.strip() or "(no business info was given yet)")
    out: list[str] = []
    batch_size = 25 if provider_of(model_id) == "gemini" else 10
    history = (f"AI (opening): {greeting}\n" if greeting else "")
    for start in range(0, len(turns), batch_size):
        batch = turns[start : start + batch_size]
        listing = "\n".join(f"{i}: [{t.get('speaker') or 'Client'}] {t['text']}" for i, t in enumerate(batch))
        prompt = (
            (f"Conversation so far (for context):\n{history[-6000:]}\n\n" if history else "")
            + f"Client turns to answer ({len(batch)}). Return exactly {len(batch)} replies, one per turn, in order. "
            "Each reply should make sense as the next thing the AI says after that turn.\n" + listing
        )
        res = generate_json(model_id, system, prompt, ANSWER_SCHEMA, temperature=0.4).get("replies", [])
        res = [str(x).strip() for x in res][: len(batch)]
        res += [""] * (len(batch) - len(res))
        out += res
        for t, r in zip(batch, res):
            history += f"Client: {t['text']}\nAI: {r}\n"
    return out


# ------------------------------------------------------------------ phone call notes

NOTE_TIMEOUT_S = 60.0  # a model slower than this is given up and the next one writes the note

CALL_NOTE_SYSTEM = """You read the transcript of a phone call between a business's AI phone assistant and a client.
Write a short, accurate call note for the business owner. Use only what was said in the call; never invent
names, numbers, dates or prices. If something was not said, leave that field empty.
Write the note text in {lang_name}. Keep phone numbers, names and times exactly as the client said them.
"callback_number": the client's phone number, written ONLY with digits (for example 599313710), never with words,
even when the client said it in words. The assistant usually does not read it back (it is checked from the
recording later). If it was read back and the client corrected it, use the corrected one, not the earlier wrong ones.
If the number heard is incomplete or clearly wrong, give what was heard followed by " (unclear)".
"wanted_time" is the day/time the client asked for (appointment or callback), as said.
"sentiment" is one of: positive, neutral, negative, angry.
"category" is one of: question, appointment, callback, message, complaint, other.
"follow_up" is true when a person from the business must do something (call back, confirm, fix a problem).
"said_at" marks every time the CLIENT said each thing, so the owner can jump to that moment in the recording:
"name" (their name), "number" (their phone number, every time they said or repeated it, also partly),
"wants" (the reason they called / what they want), "time" (the day or time they asked for).
Each item is {{"line": the number in [brackets] of a Client line, "words": the client's exact words for it from that line}}.
Only Client lines, never AI lines; an empty list when the client never said it."""

_SAID_LIST = {
    "type": "ARRAY",
    "items": {"type": "OBJECT", "properties": {"line": {"type": "INTEGER"}, "words": {"type": "STRING"}}, "required": ["line"]},
}

CALL_NOTE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "category": {"type": "STRING"},
        "client_name": {"type": "STRING"},
        "callback_number": {"type": "STRING"},
        "wants": {"type": "STRING"},
        "wanted_time": {"type": "STRING"},
        "sentiment": {"type": "STRING"},
        "follow_up": {"type": "BOOLEAN"},
        "follow_up_action": {"type": "STRING"},
        "key_points": {"type": "ARRAY", "items": {"type": "STRING"}},
        "said_at": {
            "type": "OBJECT",
            "properties": {k: _SAID_LIST for k in ("name", "number", "wants", "time")},
        },
    },
    "required": ["summary", "category", "sentiment", "follow_up", "key_points"],
}

_LANG_NAMES = {"ka": "Georgian", "en": "English", "ru": "Russian"}


def summarize_call(model_id: str, turns: list[dict], caller_number: str | None = None, started_at: str | None = None, lang: str = "ka") -> dict:
    """turns: [{role: 'client'|'ai', text}] in order. Returns the call note (CALL_NOTE_SCHEMA)."""
    system = CALL_NOTE_SYSTEM.format(lang_name=_LANG_NAMES.get(lang, "Georgian"))
    lines = "\n".join(
        f"[{i}] {'AI' if t.get('role') == 'ai' else 'Client'}: {t.get('text', '').strip()}" for i, t in enumerate(turns) if t.get("text")
    )
    meta = []
    if caller_number:
        meta.append(f"Caller ID shown by the phone network: {caller_number}")
    if started_at:
        meta.append(f"Call started at: {started_at}")
    prompt = ("\n".join(meta) + "\n\n" if meta else "") + "TRANSCRIPT:\n" + lines[-30000:]
    note = generate_json(model_id, system, prompt, CALL_NOTE_SCHEMA, temperature=0.1, timeout=NOTE_TIMEOUT_S)
    note.setdefault("key_points", [])
    note["follow_up"] = bool(note.get("follow_up"))
    note["moments"] = said_moments(turns, note.pop("said_at", None))  # seconds in the recording, per field
    return note
