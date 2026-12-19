"""Where in a call recording the caller said their name, number, wish and wanted time, and the
callback number as clean digits for the call summary.

The note AI points at the transcript lines (and the words) where the caller said each thing;
this turns those into seconds from the start of the recording, so the Calls page can jump there.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

FIELDS = ("name", "number", "wants", "time")
_GE_LETTER = re.compile(r"[\u10D0-\u10FF]")
_PAREN = re.compile(r"\(([^)]*)\)")


def _load_reader():
    """phone_agent's Georgian number reader (pure Python): 'ხუთი ცხრა 96' -> '59 96'."""
    path = Path(__file__).resolve().parents[3] / "phone_agent" / "georgian_numbers.py"
    try:
        spec = importlib.util.spec_from_file_location("smenx_georgian_numbers", path)
        mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        return mod.read_spoken_numbers
    except Exception:  # noqa: BLE001 - without it only the digits already written are kept
        return None


_read_spoken = _load_reader()


def number_digits(raw: str | None) -> tuple[str, str]:
    """A callback number as the note AI wrote it -> (digits only, the note in brackets if any).
    'ხუთი ცხრა 96, 1096 (not confirmed)' -> ('59961096', 'not confirmed')."""
    if not raw:
        return "", ""
    extra = "; ".join(x.strip() for x in _PAREN.findall(raw) if x.strip())
    text = _PAREN.sub(" ", raw)
    if _GE_LETTER.search(text) and _read_spoken is not None:
        _, numbers = _read_spoken(text, min_digits=1)
        if numbers:
            text = " ".join(numbers)
    digits = re.sub(r"\D", "", text)
    return digits, extra


def _at(turn: dict, words: str) -> float | None:
    start = turn.get("start")
    if not isinstance(start, (int, float)):
        return None
    end = turn.get("end")
    text = (turn.get("text") or "").lower()
    words = (words or "").strip().lower()
    if words and text and isinstance(end, (int, float)) and end > start:
        pos = text.find(words)
        if pos < 0:  # the AI may quote a little differently: try its first word
            first = words.split()[0] if words.split() else ""
            pos = text.find(first) if first else -1
        if pos > 0:
            return round(start + (end - start) * pos / len(text), 2)
    return round(float(start), 2)


def said_moments(turns: list[dict], said_at: dict | None) -> dict[str, list[float]]:
    """said_at: {field: [{line, words}]} from the note AI, lines are indexes into `turns`.
    Returns {field: [seconds, ...]} in order, only for lines the caller said."""
    out: dict[str, list[float]] = {}
    for field in FIELDS:
        times: list[float] = []
        for item in (said_at or {}).get(field) or []:
            if not isinstance(item, dict):
                continue
            line = item.get("line")
            if not isinstance(line, int) or not 0 <= line < len(turns):
                continue
            turn = turns[line]
            if turn.get("role") != "client":
                continue
            t = _at(turn, str(item.get("words") or ""))
            if t is not None and all(abs(t - x) > 0.5 for x in times):
                times.append(t)
        out[field] = sorted(times)
    return out
