"""TXT / SRT / VTT / JSON builders from word timings (edited version, deleted words hidden)."""
from __future__ import annotations

import json
from dataclasses import dataclass

MAX_CHARS = 42
MAX_CUE_MS = 6000
PARA_PAUSE_MS = 1500


@dataclass
class W:
    text: str
    start_ms: int
    end_ms: int
    speaker: str | None = None
    type: str = "word"


def visible(words: list[dict]) -> list[W]:
    out = []
    for w in words:
        if w.get("is_deleted") or w.get("type") == "spacing":
            continue
        s = w.get("start_ms") or 0
        e = w.get("end_ms") if w.get("end_ms") is not None else s
        out.append(W(w["text"], s, max(e, s), w.get("speaker"), w.get("type", "word")))
    return out


def paragraphs(words: list[W]) -> list[list[W]]:
    paras: list[list[W]] = []
    for w in words:
        if paras:
            last = paras[-1][-1]
            if w.speaker != last.speaker or w.start_ms - last.end_ms > PARA_PAUSE_MS:
                paras.append([w])
                continue
            paras[-1].append(w)
        else:
            paras.append([w])
    return paras


def build_txt(words: list[dict], with_speakers: bool = True) -> str:
    vis = visible(words)
    multi = len({w.speaker for w in vis if w.speaker}) > 1
    lines = []
    for p in paragraphs(vis):
        text = " ".join(w.text for w in p)
        if with_speakers and multi and p[0].speaker:
            text = f"{p[0].speaker}: {text}"
        lines.append(text)
    return "\r\n\r\n".join(lines) + "\r\n"


def cues(words: list[dict]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    cur: list[W] = []

    def flush():
        if cur:
            out.append((cur[0].start_ms, max(cur[-1].end_ms, cur[0].start_ms + 300), " ".join(w.text for w in cur)))
            cur.clear()

    for w in visible(words):
        if cur:
            text_len = len(" ".join(x.text for x in cur)) + 1 + len(w.text)
            gap = w.start_ms - cur[-1].end_ms
            if (
                text_len > MAX_CHARS
                or w.end_ms - cur[0].start_ms > MAX_CUE_MS
                or gap > PARA_PAUSE_MS
                or w.speaker != cur[-1].speaker
            ):
                flush()
        cur.append(w)
    flush()
    # no overlapping cues
    fixed = []
    for i, (s, e, t) in enumerate(out):
        if i + 1 < len(out) and e > out[i + 1][0]:
            e = max(out[i + 1][0], s)
        fixed.append((s, e, t))
    return fixed


def _ts(ms: int, sep: str) -> str:
    h, rem = divmod(int(ms), 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms_ = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms_:03d}"


def build_srt(words: list[dict]) -> str:
    blocks = []
    for i, (s, e, t) in enumerate(cues(words), start=1):
        blocks.append(f"{i}\r\n{_ts(s, ',')} --> {_ts(e, ',')}\r\n{t}\r\n")
    return "\r\n".join(blocks)


def build_vtt(words: list[dict]) -> str:
    blocks = ["WEBVTT\n"]
    for s, e, t in cues(words):
        blocks.append(f"{_ts(s, '.')} --> {_ts(e, '.')}\n{t}\n")
    return "\n".join(blocks)


def build_json(meta: dict, words: list[dict]) -> str:
    vis = [
        {k: w.get(k) for k in ("text", "type", "start_ms", "end_ms", "speaker", "is_edited", "original_text")}
        for w in words
        if not w.get("is_deleted") and w.get("type") != "spacing"
    ]
    return json.dumps({**meta, "words": vis}, ensure_ascii=False, indent=2)
