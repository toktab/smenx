"""Marks the exact moments in the call recording where the caller says a phone number.

Each marker has the start and end time of those words (seconds from the start of the recording),
the digits speech recognition heard, how sure it was (its least sure word), and whether the digit count fits a Georgian
number. SmenX shows them on the Calls page: a person can play just that piece and type or confirm
the right number. A marker is saved even when the AI did not understand the number, so nothing is lost.

Times come from Deepgram's word timestamps (session timeline -> wall clock -> recording). If a
provider gives no word times, the segment's times are used, and as a last resort an estimate from
when the words arrived. Works on its own, next to number_capture.py: it only reads what was heard.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from georgian_numbers import expected_digits, number_signature, read_spoken_numbers

_ASKS_NUMBER = re.compile(r"ნომ[ეე]რ|ტელეფონ")
# small words people put between the pieces of a number ("ხუთას ოთხმოცდაცხრამეტი და ოცდაათი")
_FILLERS = {"და", "ანუ", "კიდე", "კიდევ", "ე", "ეე", "ეეე", "მმ", "ჰმ", "აა", "ხო", "ჰო", "ჰოდა", "მერე"}
_PUNCT = " .,!?…-–:;\"'()"
# an answer that starts like this is a yes/no ("კი, ამ ნომერზე"), not a number we failed to read
_YES_NO = {"კი", "დიახ", "ჰო", "ხო", "არა", "არ", "კარგი", "ოკ", "ok"}
MERGE_GAP_S = 3.0  # pieces of one number said with a pause up to this long are one marker
LOW_CONFIDENCE = 0.7  # below this, the marker is shown as "check"


@dataclass
class Word:
    text: str
    start: float  # wall clock (time.time())
    end: float
    conf: float | None = None


@dataclass
class _Segment:
    words: list[Word]
    asked: bool  # the AI had just asked for a phone number
    timing: str  # words | segment | estimate
    first: int  # index of its first word in the whole call


@dataclass
class NumberMoments:
    segments: list[_Segment] = field(default_factory=list)
    asked: bool = False
    anchor_guess: float | None = None  # wall time of the STT timeline's 0, when the real one is unknown
    _count: int = 0

    # ---- input ---------------------------------------------------------------------------
    def ai_said(self, text: str) -> None:
        """The AI finished a line: if it asked for a number, the caller's next words are watched closely."""
        self.asked = bool(_ASKS_NUMBER.search(text or ""))

    def add_event(self, ev, anchor: float | None, arrived: float) -> None:
        """A final transcript from the STT (livekit SpeechEvent)."""
        alts = getattr(ev, "alternatives", None) or []
        if not alts:
            return
        alt = alts[0]
        text = (getattr(alt, "text", "") or "").strip()
        if not text:
            return
        seg_start, seg_end = float(getattr(alt, "start_time", 0) or 0), float(getattr(alt, "end_time", 0) or 0)
        if seg_end > 0:
            guess = arrived - seg_end
            self.anchor_guess = guess if self.anchor_guess is None else min(self.anchor_guess, guess)
        base = anchor if anchor is not None else self.anchor_guess
        timed = []
        for w in getattr(alt, "words", None) or []:
            s, e = getattr(w, "start_time", None), getattr(w, "end_time", None)
            c = getattr(w, "confidence", None)
            if isinstance(s, (int, float)) and isinstance(e, (int, float)) and e > 0 and base is not None:
                timed.append(Word(str(w), base + s, base + e, float(c) if isinstance(c, (int, float)) else None))
            else:
                timed = []
                break
        if timed:
            self.add_words(timed, "words")
            return
        conf = getattr(alt, "confidence", None)
        conf = float(conf) if isinstance(conf, (int, float)) and conf > 0 else None
        if seg_end > 0 and base is not None:
            self.add_text(text, base + seg_start, base + seg_end, conf, "segment")
        else:  # no times at all: the words were said just before they arrived
            n = len(text.split())
            prev_end = self.segments[-1].words[-1].end if self.segments else 0.0
            end = arrived - 0.3
            self.add_text(text, max(prev_end, end - max(1.0, 0.4 * n)), end, conf, "estimate")

    def add_text(self, text: str, start: float, end: float, conf: float | None, timing: str) -> None:
        """A piece without word times: the words are spread over it by their length."""
        parts = text.split()
        total = sum(len(p) for p in parts) or 1
        words, t, span = [], start, max(0.0, end - start)
        for p in parts:
            d = span * len(p) / total
            words.append(Word(p, t, t + d, conf))
            t += d
        self.add_words(words, timing)

    def add_words(self, words: list[Word], timing: str = "words") -> None:
        if not words:
            return
        self.segments.append(_Segment(words, self.asked, timing, self._count))
        self._count += len(words)

    # ---- output --------------------------------------------------------------------------
    def moments(self, t0: float | None) -> list[dict]:
        """All markers so far, times in seconds from t0 (the start of the recording)."""
        if t0 is None:
            return []
        out: list[dict] = []
        for run in self._runs():
            m = _moment(run, t0)
            if m is not None:
                out.append(m)
        covered = {i for m in out for i in m.pop("_idx")}
        for seg in self.segments:  # the AI asked for a number and the answer had none we could read
            idx = set(range(seg.first, seg.first + len(seg.words)))
            words = [_clean(w.text).lower() for w in seg.words if _clean(w.text)]
            if seg.asked and not idx & covered and len(words) >= 2 and words[0] not in _YES_NO:
                out.append(_unclear(seg, t0))
        out.sort(key=lambda m: m["start"])
        return out

    def _runs(self) -> list[list[tuple[int, Word, _Segment]]]:
        """Runs of number words; a pause up to MERGE_GAP_S or a small filler word doesn't break a run."""
        runs: list[list[tuple[int, Word, _Segment]]] = []
        cur: list[tuple[int, Word, _Segment]] = []
        fillers = 0
        for seg in self.segments:
            for k, w in enumerate(seg.words):
                i = seg.first + k
                word = _clean(w.text)
                if not word:
                    continue
                if number_signature(word):
                    if cur and w.start - cur[-1][1].end > MERGE_GAP_S:
                        runs.append(cur)
                        cur = []
                    cur.append((i, w, seg))
                    fillers = 0
                elif cur and word in _FILLERS and fillers == 0:
                    fillers = 1
                else:
                    if cur:
                        runs.append(cur)
                    cur, fillers = [], 0
        if cur:
            runs.append(cur)
        return runs


def _clean(text: str) -> str:
    return (text or "").strip(_PUNCT)


def heard_digits(text: str) -> str:
    """The digits in the caller's words, in the groups they said: 'ხუთი ცხრა ცხრა ოცდაათი' -> '599 30'."""
    _, numbers = read_spoken_numbers(text, min_digits=1)
    if numbers:
        return " ".join(numbers)
    return " ".join(str(g) for g in number_signature(text))


def _status(digits: str, want: int | None) -> str:
    if not digits:
        return "unclear"
    if want is None:
        return "check"
    if len(digits) < want:
        return "incomplete"
    if len(digits) > want:
        return "too_long"
    return "ok"


def _rel(t: float, t0: float) -> float:
    return round(max(0.0, t - t0), 2)


def _moment(run: list[tuple[int, Word, _Segment]], t0: float) -> dict | None:
    text = " ".join(_clean(w.text) for _, w, _s in run)
    heard = heard_digits(text)
    digits = heard.replace(" ", "")
    asked = any(s.asked for _, _w, s in run)
    want = expected_digits(digits)
    # a phone number: starts like one, or the AI had asked for it; prices and times are left out
    if len(digits) < 3 or (want is None and not asked):
        return None
    confs = [w.conf for _, w, _s in run if w.conf is not None]
    conf = round(min(confs), 2) if confs else None  # one unsure digit is enough to check
    status = _status(digits, want)
    timings = {s.timing for _, _w, s in run}
    return {
        "_idx": [i for i, _w, _s in run],
        "key": f"m{run[0][0]}",
        "kind": "phone",
        "start": _rel(run[0][1].start, t0),
        "end": _rel(run[-1][1].end, t0),
        "heard": heard,
        "heard_text": text[:500],
        "digits": len(digits),
        "expected": want,
        "status": status,
        "confidence": conf,
        "low_confidence": conf is not None and conf < LOW_CONFIDENCE,
        "timing": "words" if timings == {"words"} else ("estimate" if "estimate" in timings else "segment"),
    }


def _unclear(seg: _Segment, t0: float) -> dict:
    words = [w for w in seg.words if _clean(w.text)]
    confs = [w.conf for w in words if w.conf is not None]
    conf = round(min(confs), 2) if confs else None  # one unsure digit is enough to check
    return {
        "key": f"u{seg.first}",
        "kind": "phone",
        "start": _rel(words[0].start, t0),
        "end": _rel(words[-1].end, t0),
        "heard": "",
        "heard_text": " ".join(_clean(w.text) for w in words)[:500],
        "digits": 0,
        "expected": None,
        "status": "unclear",
        "confidence": conf,
        "low_confidence": conf is not None and conf < LOW_CONFIDENCE,
        "timing": seg.timing,
    }
