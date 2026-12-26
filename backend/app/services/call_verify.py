"""After a call: the moments where the caller said their name, phone number, reason and wanted time are listened to
again, three times each, and the website shows how sure we are of each value (a percentage).

The phone agent no longer reads the number back to the caller (that made calls slow and repetitive), so this is
where a number, a name or a time gets checked. For each field:
  1. the caller's part of the recording where they said it (left channel = client only, so the AI's voice is out),
     from the moments the call note marked (and the phone agent's number moments);
  2. three independent listens of that clip: ElevenLabs Scribe, and two different Gemini models that hear the audio;
  3. each listen's value is compared with the value in the call note: the same digits for a phone number, the same
     meaning for a name, a reason or a time (a small AI judges that, since wording differs);
  4. percent = listens that agree / listens that worked. Where two or more listens agree on another value,
     that value is shown as a suggestion.
Values the note has no moment for, or did not find at all, are looked for together in everything the caller said, by
the two Gemini models only (Scribe already wrote the whole call down; doing it again would only cost credits). When
both hear the same value it is written into the note, as one a person should still check ("searched").
Results are kept in note["verify"]; while it runs, note["verify"]["done"] / ["total"] show the progress.
"""
from __future__ import annotations

import logging
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

from ..config import get_settings
from . import ai_llm as ai
from .audio import find_ffmpeg
from .call_moments import _read_spoken, number_digits
from .call_when import resolve
from .stt_elevenlabs import STTError, _error_from_response

log = logging.getLogger("calls")

# field -> (note key, what it is, for the listeners)
FIELDS = {
    "name": ("client_name", "the caller's own name (first name, and surname if said)"),
    "number": ("callback_number", "the caller's phone number to call back, as digits only"),
    "wants": ("wants", "why the caller called / what they want (service, problem), in a few words"),
    "time": ("wanted_time", "the day and the hour the caller asked for (appointment or callback)"),
}
PAD_BEFORE_S, PAD_AFTER_S = 0.4, 0.8
MAX_CLIP_S = 20.0  # one piece
MAX_TOTAL_S = 40.0  # all pieces of a field together
MAX_SEARCH_S = 120.0  # ... when a value is looked for in everything the caller said
LISTEN_TIMEOUT_S = 25.0  # a listen or a comparison takes 1-3 s; one that hangs must not hold up the whole check
NEAR_TURN_S = 0.6  # a moment this close to a client line belongs to it


def clip_spans(turns: list[dict], moments: list[float], ranges: list[tuple[float, float]] = (),
               max_total: float = MAX_TOTAL_S) -> list[tuple[float, float]]:
    """`ranges`: start-end pieces that must be inside too (the phone agent's number moments).
    Each moment widened to its whole client line; overlapping ones joined. Several moments far apart
    (the reason said at the start and again later) stay separate pieces, joined into one clip by cut_clip."""
    spans: list[tuple[float, float]] = []
    for t in sorted(moments):
        line = None
        for turn in turns:
            if turn.get("role") != "client" or turn.get("ignored"):
                continue
            a, b = turn.get("start"), turn.get("end")
            if isinstance(a, (int, float)) and a - NEAR_TURN_S <= t and (not isinstance(b, (int, float)) or t <= b + NEAR_TURN_S):
                line = (float(a), float(b) if isinstance(b, (int, float)) else float(a) + 6.0)
        a, b = line or (t - 0.3, t + 6.0)
        for ra, rb in ranges:
            if ra <= b + NEAR_TURN_S and rb >= a - NEAR_TURN_S:
                a, b = min(a, ra), max(b, rb)
        a, b = max(0.0, a - PAD_BEFORE_S), min(b + PAD_AFTER_S, a + MAX_CLIP_S)
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    out, total = [], 0.0
    for a, b in reversed(spans):  # the last ones count most (a correction comes last)
        if total + (b - a) > max_total and out:
            break
        out.insert(0, (round(a, 2), round(b, 2)))
        total += b - a
    return out


def everything_said(turns: list[dict]) -> list[tuple[float, float]]:
    """All the caller's lines, also those the phone agent left out: a number said in pieces can be among them."""
    lines = [{**t, "ignored": False} for t in turns if t.get("role") == "client" and isinstance(t.get("start"), (int, float))]
    return clip_spans(lines, [float(t["start"]) for t in lines], max_total=MAX_SEARCH_S)


def cut_clip(audio: Path, spans: list[tuple[float, float]]) -> bytes:
    """The client channel (left) of each span, joined with short silences, as one 16 kHz mono WAV."""
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg not found")
    pcm = b""
    gap = b"\x00\x00" * int(16000 * 0.4)
    for a, b in spans:
        cmd = [ff, "-v", "error", "-ss", f"{a:.2f}", "-t", f"{max(0.3, b - a):.2f}", "-i", str(audio),
               "-af", "pan=mono|c0=c0", "-ar", "16000", "-ac", "1", "-f", "s16le", "pipe:1"]
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg could not cut the clip: {r.stderr.decode(errors='ignore')[:200]}")
        pcm += (gap if pcm else b"") + r.stdout
    if len(pcm) < 3200:
        raise RuntimeError("the clip is empty")
    return _wav(pcm)


def _wav(pcm: bytes, rate: int = 16000) -> bytes:
    import struct
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


def scribe_text(wav: bytes) -> str:
    s = get_settings()
    if not s.api_key_set:
        raise STTError("bad_api_key", "ElevenLabs API key missing")
    data = {"model_id": s.elevenlabs_stt_model, "language_code": s.stt_language, "diarize": "false",
            "tag_audio_events": "false", "timestamps_granularity": "none"}
    url = s.elevenlabs_base_url.rstrip("/") + "/v1/speech-to-text"
    with httpx.Client(timeout=httpx.Timeout(60, connect=15)) as c:
        r = c.post(url, headers={"xi-api-key": s.elevenlabs_api_key}, data=data, files={"file": ("clip.wav", wav, "audio/wav")})
    if r.status_code != 200:
        raise _error_from_response(r)
    return str(r.json().get("text") or "").strip()


LISTEN_SYSTEM = """You hear a short piece of a Georgian phone call: only the CALLER's voice. Write exactly what the caller
says (Georgian script, numbers as digits), then the value asked for, as the caller finally said it (if they corrected
themselves, the corrected one). Use only what you hear; if it is not said or not clear, value is an empty string."""

LISTEN_SCHEMA = {
    "type": "OBJECT",
    "properties": {"heard": {"type": "STRING"}, "value": {"type": "STRING"}},
    "required": ["heard", "value"],
}


def gemini_listen(model: str, wav: bytes, what: str) -> dict:
    out = ai.gemini_listen_json(model, LISTEN_SYSTEM, f"The value to give: {what}.", LISTEN_SCHEMA, wav, timeout=LISTEN_TIMEOUT_S)
    return {"heard": str(out.get("heard") or "").strip(), "value": str(out.get("value") or "").strip()}


SEARCH_SYSTEM = """You hear a Georgian phone call to a business: only the CALLER's voice, the pieces joined with short
pauses (the assistant's questions are cut out). First write everything the caller says, from the beginning to the end
(Georgian script, numbers as digits). Then give each value asked for, as the caller finally said it (if they corrected
themselves, the corrected one). A short answer alone is often a value: a first name, a day, an hour, a row of digits.
Use only what you hear; a value that is not said or not clear is an empty string."""


JUDGE_SYSTEM = """You compare what independent listeners heard in a short piece of a Georgian phone call with the
value written in the call note. For each listener, in order, give the value it heard (from its value, or from its
words if it gave none; empty if it did not hear it) and whether it agrees with the note's value.
It agrees when it means the same: different spelling, word form, word order, digits or words for a number, or a few
words more or less are fine ("ორშაბათს 13:00" = "ორშაბათი, პირველ საათზე"; "კონსულტაციაზე ჩაწერა" agrees with
"ექიმთან კონსულტაციაზე ჩაწერა კბილის ტკივილის გამო": the note may join parts said at different moments).
It does NOT agree when it heard a different name, day, hour or reason, or heard nothing of it."""

JUDGE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "listens": {
            "type": "ARRAY",
            "items": {"type": "OBJECT", "properties": {"value": {"type": "STRING"}, "agrees": {"type": "BOOLEAN"}},
                      "required": ["value", "agrees"]},
        }
    },
    "required": ["listens"],
}


def _digits_of(text: str) -> str:
    """The phone number in a listener's words: the last whole one when it was said twice ('599.. არა, 599..')."""
    if not text:
        return ""
    if _read_spoken is not None:
        _, numbers = _read_spoken(text, min_digits=7)
        whole = [re.sub(r"\D", "", n) for n in numbers]
        good = [d for d in whole if len(d) in (9, 10, 12)]
        if good or whole:
            return (good or whole)[-1]
    return number_digits(text)[0]


def _same(a: str, b: str) -> bool:
    """Plainly the same words (no AI needed): equal, or one contains the other."""
    x, y = _norm(a), _norm(b)
    return bool(x and y) and (x == y or (len(x) >= 4 and x in y) or (len(y) >= 4 and y in x))


def judge(models: list[str], field: str, note_value: str, listens: list[dict], at: datetime | None = None) -> list[dict]:
    """Fills each working listen's "value" and "agrees"."""
    ok = [x for x in listens if not x.get("error")]
    if field == "number":
        want = _digits_of(note_value)
        for x in ok:
            x["value"] = _digits_of(x.get("value") or "") or _digits_of(x.get("heard") or "")
            x["agrees"] = bool(want) and x["value"] == want
        return listens
    for x in ok:  # plainly the same: no AI needed
        if x.get("value") and (_same(x["value"], note_value) or _key(field, x["value"], at) == _key(field, note_value, at)):
            x["agrees"] = True
    if not note_value:  # nothing to compare with: score() looks for a value two listens share
        for x in ok:
            x["agrees"] = False
        return listens
    rest = [x for x in ok if not x.get("agrees")]
    if not rest:
        return listens
    what = FIELDS[field][1]
    lines = "\n".join(f"Listener {i + 1}: words: {x.get('heard') or '-'} | value: {x.get('value') or '-'}" for i, x in enumerate(rest))
    prompt = f"Field: {what}\nValue in the call note: {note_value}\n\n{lines}"
    err: Exception | None = None
    for m in models:
        try:
            got = ai.generate_json(m, JUDGE_SYSTEM, prompt, JUDGE_SCHEMA, 0.0, timeout=LISTEN_TIMEOUT_S).get("listens") or []
            break
        except Exception as e:  # noqa: BLE001  busy: the next model judges
            err = e
    else:
        log.warning("verify %s: no AI could compare (%s); only plain matches count", field, getattr(err, "message", err))
        got = []
    for i, x in enumerate(rest):
        r = got[i] if i < len(got) and isinstance(got[i], dict) else {}
        x["value"] = str(r.get("value") or x.get("value") or "").strip()
        x["agrees"] = bool(r.get("agrees"))
    return listens


def _norm(v: str) -> str:
    return " ".join(re.findall(r"[ა-ჰ]+|[a-z]+|\d+", (v or "").lower()))


def _key(field: str, value: str, at: datetime | None = None) -> str:
    """The same for two ways of saying one value: "ორშაბათს პირველზე" and "ორშაბათს 13:00". at: when the call was."""
    if field == "number":
        return _digits_of(value)
    when = resolve(value, at) if field == "time" else {}
    return f"{when['day']} {when['clock']}" if any(when.values()) else _norm(value)


def score(field: str, listens: list[dict], at: datetime | None = None) -> dict:
    """percent of the working listens that agree, and a suggestion when 2+ agree on another value."""
    ok = [x for x in listens if not x.get("error")]
    agree = sum(1 for x in ok if x.get("agrees"))
    out = {"agree": agree, "listens": len(ok), "percent": round(100 * agree / len(ok)) if ok else None}
    others: dict[str, int] = {}
    shown: dict[str, str] = {}
    for x in ok:
        if x.get("agrees") or not x.get("value"):
            continue
        key = _key(field, x["value"], at)
        if key:
            others[key] = others.get(key, 0) + 1
            shown.setdefault(key, x["value"])
    best = max(others.items(), key=lambda kv: kv[1], default=None)
    if best and best[1] >= 2 and best[1] > agree:
        out["suggestion"] = shown[best[0]]
        out["suggestion_count"] = best[1]
    return out


def correct_by_ear(r: dict, at: datetime | None = None) -> dict:
    """No listen heard the note's value, and two or three heard the same other one: that one is taken
    (the note was written from the live speech recognition, which misheard). The old value is kept."""
    if r.get("suggestion") and not r.get("agree") and r.get("suggestion_count", 0) >= 2:
        r["corrected_from"] = r["value"]
        r["value"] = r.pop("suggestion")
        r["agree"] = r.pop("suggestion_count")
        r["percent"] = round(100 * r["agree"] / r["listens"]) if r.get("listens") else None
        for x in r.get("heard") or []:
            if not x.get("error"):
                field = str(r.get("field"))
                x["agrees"] = bool(x.get("value")) and _key(field, x["value"], at) == _key(field, r["value"], at)
    return r


def listen_models(models: list[dict]) -> list[str]:
    """Two different Gemini models to listen with (the configured ones first, else the best available)."""
    s = get_settings()
    have = {m["id"] for m in models}
    wanted = [m.strip() for m in (s.call_verify_models or "").split(",") if m.strip()]
    pick = [m for m in wanted if m in have]
    if len(pick) < 2:
        pick += [m["id"] for m in models if ai.provider_of(m["id"]) == "gemini" and "flash" in m["id"]
                 and not any(x in m["id"] for x in ("tts", "image", "live", "audio")) and m["id"] not in pick]
    return pick[:4]  # a backup for each listener


def _listen(models: list[str], i: int, ask) -> dict:
    """Listener i (0 or 1) hears the clip: models i, i + 2 ... until one answers."""
    tried = models[i::2] or models
    err = "no Gemini model"
    for m in tried:
        try:
            return {"by": m, **ask(m)}
        except Exception as e:  # noqa: BLE001
            err = getattr(e, "message", str(e))[:200]
    return {"by": tried[0] if tried else "Gemini", "error": err}


def _compare(field: str, note_value: str, listens: list[dict], judge_models: list[str], at: datetime | None) -> dict:
    try:
        judge(judge_models, field, note_value, listens, at)
    except Exception as e:  # noqa: BLE001
        log.warning("verify %s: judging failed (%s)", field, getattr(e, "message", e))
        for x in listens:
            x.setdefault("agrees", False)
    return correct_by_ear({"field": field, "value": note_value, **score(field, listens, at), "heard": listens}, at)


def search_fields(todo: dict[str, str], wav: bytes, gemini_models: list[str], judge_models: list[str],
                  at: datetime | None = None) -> dict[str, dict]:
    """todo: field -> the note's value ("" = missing). wav: everything the caller said. Both listeners give all these
    values at once: hearing the whole call they find a name or a number that they miss when asked for it alone."""
    text = {"type": "STRING"}
    schema = {"type": "OBJECT", "properties": {"heard": text, **{f: text for f in todo}}, "required": ["heard", *todo]}
    prompt = "The values to give:\n" + "\n".join(f"{f}: {FIELDS[f][1]}" for f in todo)

    def ask(m: str) -> dict:
        return ai.gemini_listen_json(m, SEARCH_SYSTEM, prompt, schema, wav, timeout=LISTEN_TIMEOUT_S)

    with ThreadPoolExecutor(2) as pool:
        answers = [f.result() for f in [pool.submit(_listen, gemini_models, i, ask) for i in (0, 1)]]
    out = {}
    for field, value in todo.items():
        listens = [{"by": a["by"], "error": a["error"]} if a.get("error") else {"by": a["by"], "value": str(a.get(field) or "").strip()}
                   for a in answers]
        out[field] = {**_compare(field, value, listens, judge_models, at), "searched": True}
    return out


def verify_field(field: str, note_value: str, wav: bytes, gemini_models: list[str], judge_models: list[str],
                 at: datetime | None = None) -> dict:
    """wav: the moments where the caller said this value. at: when the call was (UTC)."""
    what = FIELDS[field][1]

    def scribe() -> dict:
        for attempt in range(2):
            try:
                return {"by": "Scribe", "heard": scribe_text(wav), "value": ""}
            except Exception as e:  # noqa: BLE001
                err = getattr(e, "message", str(e))[:200]
                if not getattr(e, "retryable", False):
                    break
                time.sleep(2)
        return {"by": "Scribe", "error": err}

    def ask(m: str) -> dict:
        return gemini_listen(m, wav, what)

    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(scribe), *(pool.submit(_listen, gemini_models, i, ask) for i in (0, 1))]
        listens = [f.result() for f in jobs]
    return _compare(field, note_value, listens, judge_models, at)


def number_heard(r: dict) -> dict | None:
    """The phone number most listens heard: {"value", "agree", "listens"}. Shown at the number moment."""
    ok = [x for x in r.get("heard") or [] if not x.get("error")]
    counts: dict[str, int] = {}
    for x in ok:
        d = x.get("value") or ""
        if len(d) >= 7:
            counts[d] = counts.get(d, 0) + 1
    if not counts:
        return None
    best = max(counts, key=lambda d: (counts[d], len(d) in (9, 12)))
    return {"value": best, "agree": counts[best], "listens": len(ok)}


def fields_to_check(note: dict, numbers: list[dict], turns: list[dict] = ()) -> dict[str, tuple[str, list[float]]]:
    """field -> (the note's value, moments in seconds). No moments: look for it in everything the caller said.
    When the note itself could not be written only the number is checked (the others have nowhere to go)."""
    moments = note.get("moments") or {}
    can_search = bool(note and everything_said(turns))
    out = {}
    for field, (key, _) in FIELDS.items():
        value = str(note.get(key) or "").strip()
        times = list(moments.get(field) or [])
        if field == "number":
            value = re.sub(r"\s*\([^)]*\)", "", value).strip()
            times = sorted({*times, *(float(n["start"]) for n in numbers if n.get("kind") == "phone" and n.get("start") is not None)})
        if times and (value or field == "number") or can_search:  # a value the note missed is listened for too
            out[field] = (value, times)
    return out
