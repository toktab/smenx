"""How long each reply took, so every speed change can be measured instead of guessed.

LiveKit puts the timings on each line of the conversation (ChatMessage.metrics):
  caller's line: how long the end-of-turn wait was, how late speech recognition's text came,
                 how long our own checks took (word fixer + noise check, on_user_turn_completed)
  AI's line:     the AI's first word, the first sentence handed to the voice, the voice's first sound,
                 and the total from the caller's last word to the AI's first sound.
Each reply gets one short line in logs\\agent.log, a row in logs\\timings.csv (open it in Excel),
the numbers on the saved turn in SmenX ("timing"), and a summary line when the call ends.
"""
from __future__ import annotations

import csv
import logging
import statistics
from datetime import datetime
from pathlib import Path

log = logging.getLogger("smenx-phone")

CLIENT_KEYS = {
    "end_of_turn_delay": "turn_end",  # caller's last word -> the turn is declared over
    "transcription_delay": "stt",  # caller's last word -> speech recognition's final text
    "on_user_turn_completed_delay": "checks",  # word fixer + noise check + number capture
}
AI_KEYS = {
    "llm_node_ttft": "ai_first_word",
    "llm_node_ttfs": "first_sentence",
    "tts_node_ttfb": "voice_first_sound",
    "e2e_latency": "total",  # caller's last word -> the AI's first sound
}
CSV_FIELDS = ["time", "call", "model", "turn_end", "stt", "checks", "ai_first_word", "first_sentence",
              "voice_first_sound", "total", "ready_audio"]


def timing_of(role: str, metrics) -> dict[str, float]:
    """The timings of one conversation line, in seconds (only the ones LiveKit measured)."""
    keys = AI_KEYS if role == "ai" else CLIENT_KEYS
    out: dict[str, float] = {}
    for src, name in keys.items():
        try:
            v = float((metrics or {}).get(src))
        except (TypeError, ValueError):
            continue
        if v >= 0:
            out[name] = round(v, 3)
    return out


def model_of(metrics) -> str:
    meta = (metrics or {}).get("llm_metadata") or {}
    name = meta.get("model_name") or ""
    prov = meta.get("model_provider") or ""
    return f"{prov}:{name}" if prov and name else name


def _s(v: float | None) -> str:
    return "-" if v is None else f"{v:.2f}s"


def describe(role: str, t: dict[str, float], model: str = "", ready_audio: bool = False) -> str:
    if role == "ai":
        if ready_audio:
            return f"AI reply timing: ready audio, total {_s(t.get('total'))}"
        return (f"AI reply timing: total {_s(t.get('total'))} (AI first word {_s(t.get('ai_first_word'))}, "
                f"first sentence {_s(t.get('first_sentence'))}, voice first sound {_s(t.get('voice_first_sound'))})"
                + (f" [{model}]" if model else ""))
    return (f"Caller turn timing: end-of-turn wait {_s(t.get('turn_end'))} (speech text {_s(t.get('stt'))}, "
            f"our checks {_s(t.get('checks'))})")


class TimingLog:
    """One per call. client() / ai() are called for each finished line of the conversation."""

    def __init__(self, call_key: str, csv_path: Path | None) -> None:
        self.call_key = call_key
        self.csv_path = csv_path
        self._last_client: dict[str, float] = {}
        self.totals: list[float] = []

    def client(self, t: dict[str, float]) -> None:
        self._last_client = t
        if t:
            log.info(describe("client", t))

    def ai(self, t: dict[str, float], model: str = "", ready_audio: bool = False) -> None:
        if not t:
            return
        log.info(describe("ai", t, model, ready_audio))
        if "total" in t:
            self.totals.append(t["total"])
        row = {"time": datetime.now().isoformat(timespec="seconds"), "call": self.call_key, "model": model,
               **self._last_client, **t, "ready_audio": int(ready_audio)}
        self._last_client = {}
        self._write(row)

    def _write(self, row: dict) -> None:
        if self.csv_path is None:
            return
        try:
            self.csv_path.parent.mkdir(exist_ok=True)
            new = not self.csv_path.exists()
            with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
                if new:
                    w.writeheader()
                w.writerow(row)
        except OSError:  # open in Excel right now: the log line still has it
            log.debug("could not write timings.csv", exc_info=True)

    def summary(self) -> str | None:
        if not self.totals:
            return None
        return (f"Reply times this call: {len(self.totals)} replies, median {statistics.median(self.totals):.2f}s, "
                f"slowest {max(self.totals):.2f}s")
