"""After a phone call: the caller's words heard again from the finished recording with ElevenLabs Scribe.

Live, the phone agent hears the caller through Deepgram, fast but less exact in Georgian. Once the call is over
there is time for the better transcriber: the stereo recording (client left, AI right) goes to Scribe with one
transcript per channel, and the client channel's words replace the text of each client turn they fall in.
What the agent heard live stays in the turn's "heard", so staff (and the call note) see both.

Left as they are:
  - turns with digits: phone numbers the caller already confirmed on the call (Scribe may write them differently),
  - turns still being said (partial), and turns Scribe found no words in.
Caller words that fall in no turn (said during the greeting, or over the AI) are added as ignored turns, so staff
can see them; they stay out of the note because the client channel can also carry an echo of the AI's voice.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx

from ..config import get_settings
from .stt_elevenlabs import STTError, _error_from_response

log = logging.getLogger("calls")

CLIENT_CHANNEL = 0
BEFORE_S, AFTER_S = 0.4, 0.8  # a word slightly outside a turn's start/end still belongs to it
NEAREST_S = 1.5  # ... or to the nearest client turn this close
RUN_GAP_S = 1.0  # unassigned words further apart than this are separate lines
UNHEARD_REASON = "heard only in the recording (said during the greeting or over the AI)"


def normalize(s: str) -> str:
    """Lowercase (Mtavruli capitals too), no punctuation: lines equal here differ only in how they are written."""
    return " ".join(re.findall(r"[ა-ჰ]+|[a-z]+|\d+", (s or "").lower()))


def scribe_client_words(path: Path, mime_type: str = "audio/ogg") -> list[dict]:
    """The client channel's words: [{"text", "start", "end"}] in seconds. Raises STTError."""
    s = get_settings()
    if not s.api_key_set:
        raise STTError("bad_api_key", "ElevenLabs API key missing")
    data = {
        "model_id": s.elevenlabs_stt_model,
        "language_code": s.stt_language,
        "timestamps_granularity": "word",
        "diarize": "false",  # the channels already tell client from AI
        "use_multi_channel": "true",
        "tag_audio_events": "false",
    }
    url = s.elevenlabs_base_url.rstrip("/") + "/v1/speech-to-text"
    try:
        with open(path, "rb") as fh, httpx.Client(timeout=httpx.Timeout(s.stt_timeout_seconds, connect=30)) as client:
            r = client.post(url, headers={"xi-api-key": s.elevenlabs_api_key}, data=data,
                            files={"file": (path.name, fh, mime_type)})
    except httpx.TransportError as e:
        raise STTError("network_error", f"Could not reach ElevenLabs: {e.__class__.__name__}", retryable=True) from e
    if r.status_code != 200:
        raise _error_from_response(r)
    return client_words(r.json())


def client_words(resp: dict) -> list[dict]:
    """Reads Scribe's answer in any of its shapes: one transcript per channel, all words with a channel_index,
    or a plain mono transcript (then every word counts as the client's)."""
    if isinstance(resp.get("transcripts"), list):
        chosen = [t for t in resp["transcripts"] if t.get("channel_index", 0) == CLIENT_CHANNEL]
        items = (chosen[0] if chosen else {}).get("words") or []
    else:
        items = [w for w in resp.get("words") or [] if w.get("channel_index", CLIENT_CHANNEL) == CLIENT_CHANNEL]
    out = []
    for w in items:
        if w.get("type", "word") != "word":
            continue
        text = str(w.get("text") or "").strip()
        try:
            start, end = float(w["start"]), float(w.get("end", w["start"]))
        except (KeyError, TypeError, ValueError):
            continue
        if text:
            out.append({"text": text, "start": start, "end": max(start, end)})
    out.sort(key=lambda w: w["start"])
    return out


def merge_into_turns(turns: list[dict], words: list[dict], numbers: list[dict] | None = None) -> tuple[list[dict], int]:
    """The call's turns with the client turns' text taken from Scribe's words. Returns (turns, lines changed).
    `numbers`: the phone agent's number moments. Words said there are the caller's number, never noise."""
    if not words:
        return turns, 0
    result = [dict(t) for t in turns]
    clients = [i for i, t in enumerate(result) if t.get("role") == "client" and t.get("start") is not None]
    starts = sorted(float(t["start"]) for t in result if t.get("start") is not None)

    def window(t: dict) -> tuple[float, float]:
        start = float(t["start"])
        end = t.get("end")
        if end is None:  # no end saved: up to the next line, at most 15 s
            later = [s for s in starts if s > start]
            end = min(later[0], start + 15) if later else start + 15
        return start - BEFORE_S, float(end) + AFTER_S

    windows = {i: window(result[i]) for i in clients}
    got: dict[int, list[str]] = {i: [] for i in clients}
    unassigned: list[dict] = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        inside = [i for i, (a, b) in windows.items() if a <= mid <= b]
        if inside:
            i = min(inside, key=lambda i: abs(mid - (windows[i][0] + windows[i][1]) / 2))
        else:
            near = [(min(abs(mid - a), abs(mid - b)), i) for i, (a, b) in windows.items()]
            near = [x for x in near if x[0] <= NEAREST_S]
            if not near:
                unassigned.append(w)
                continue
            i = min(near)[1]
        got[i].append(w["text"])

    changed = 0
    for i, texts in got.items():
        t = result[i]
        old = t.get("text") or ""
        new = " ".join(texts).strip()
        if not new or t.get("partial") or re.search(r"\d", old):
            continue
        if normalize(new) == normalize(old):
            continue
        t["heard"] = t.get("heard") or old
        t["text"] = new
        t["from_recording"] = True
        changed += 1

    spoken = [(float(n["start"]) - BEFORE_S, float(n["end"]) + AFTER_S) for n in numbers or []
              if n.get("kind", "phone") == "phone" and n.get("start") is not None and n.get("end") is not None and n.get("digits")]

    def moment(w: dict) -> tuple[float, float] | None:
        mid = (w["start"] + w["end"]) / 2
        return next((x for x in spoken if x[0] <= mid <= x[1]), None)

    run: list[dict] = []
    for w in [*unassigned, None]:
        if w is not None and (not run or (moment(w) == moment(run[-1])
                                          and (moment(w) or w["start"] - run[-1]["end"] <= RUN_GAP_S))):
            run.append(w)  # a number said in pieces stays one line
            continue
        is_number = bool(run) and moment(run[0]) is not None
        if len(run) >= 2 or is_number:
            line = {"role": "client", "text": " ".join(x["text"] for x in run), "start": round(run[0]["start"], 2),
                    "end": round(run[-1]["end"], 2), "from_recording": True}
            if not is_number:
                line |= {"ignored": True, "ignore_reason": UNHEARD_REASON}
            result.append(line)
            changed += 1
        run = [w] if w is not None else []
    result.sort(key=lambda t: t.get("start", float("inf")))
    return result, changed
