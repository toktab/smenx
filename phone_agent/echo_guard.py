"""Echo guard: while the AI talks, words that are only the AI's own voice coming back into the microphone are dropped.

On a laptop without headphones the speakers play the AI and the microphone hears it again. Echo cancellation
removes most of it, but what is left reaches speech recognition, which writes the AI's own sentence back (often
garbled) as if the caller said it: the AI then stops itself or answers its own words.

While the AI speaks (and a moment after it stops, for the echo still in the room and recognition's delay),
every piece speech recognition hears is compared word by word with what the AI is saying (fuzzy, because the
echo comes back garbled). Words that match the AI's words are echo and are taken out. If what is left is fewer
than min_words words, the whole piece is dropped: no interruption, nothing in the caller's text. If the caller
really talks over the AI, their own words do not match the AI's, so they stay and interrupt as before.
"""
from __future__ import annotations

import dataclasses
import re
import time
from difflib import SequenceMatcher

_WORD = re.compile(r"[\w\u10A0-\u10FF]+", re.UNICODE)


def words_of(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text or "")]


def similar(a: str, b: str, threshold: float = 0.72) -> bool:
    """Same word, allowing for a garbled echo (a letter or two different, an ending lost)."""
    if a == b:
        return True
    if min(len(a), len(b)) <= 2:
        return False  # short words only on an exact match
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True  # an ending lost or added
    return SequenceMatcher(None, a, b).ratio() >= threshold


class EchoGuard:
    def __init__(self, tail_s: float = 1.5, min_words: int = 2, clock=time.time) -> None:
        self.tail_s = tail_s  # after the AI stops, echo can still arrive this long
        self.min_words = min_words  # fewer real words than this: the piece is all echo
        self._clock = clock
        self.speaking = False
        self.stopped_at = 0.0
        self.current = ""  # what the AI is saying now (grows as it speaks)
        self.previous = ""  # the AI's line before it
        self.user_started_at = 0.0  # when the caller's current speech started (voice activity)
        self.dropped = 0  # pieces dropped as echo, for the log

    # ---- what the AI says ----------------------------------------------------------------------
    def new_line(self) -> None:
        """The AI starts a new line (its text can come a little before its voice)."""
        if self.current.strip():
            self.previous = self.current
        self.current = ""

    def ai_text(self, text: str) -> None:
        """A piece of the AI's current line (as it is spoken)."""
        self.current += text

    def ai_state(self, speaking: bool) -> None:
        if not speaking and self.speaking:
            self.stopped_at = self._clock()
        self.speaking = speaking

    def user_speaking(self) -> None:
        """Voice activity: the caller (or the echo) started making sound."""
        self.user_started_at = self._clock()

    @property
    def active(self) -> bool:
        if self.speaking:
            return True
        if self._clock() - self.stopped_at > self.tail_s:
            return False
        # after the AI stopped: only speech that began while it was still talking can be its echo;
        # an answer started after it ("ხვალ" to "ხვალ თუ ზეგ?") is the caller's
        return self.user_started_at <= self.stopped_at + 0.3

    # ---- what was heard --------------------------------------------------------------------------
    def split(self, heard: str) -> tuple[list[int], list[str]]:
        """Indexes of the heard words that are echo, and all heard words."""
        heard_words = words_of(heard)
        ai_words = set(words_of(self.current) + words_of(self.previous))
        if not ai_words:
            return [], heard_words
        echo = [i for i, w in enumerate(heard_words) if any(similar(w, a) for a in ai_words)]
        return echo, heard_words

    def clean(self, heard: str) -> str | None:
        """None: keep as it is. "": all echo, drop it. Other text: the caller's own words, echo taken out."""
        if not self.active or not (heard or "").strip():
            return None
        echo, heard_words = self.split(heard)
        if not echo:
            return None
        kept = [w for i, w in enumerate(heard_words) if i not in set(echo)]
        if len(kept) < self.min_words:
            return ""
        return " ".join(kept)

    def filter_event(self, ev):
        """A livekit SpeechEvent with the echo taken out, or None to drop it. Unchanged if nothing matched."""
        alts = getattr(ev, "alternatives", None) or []
        if not alts:
            return ev
        alt = alts[0]
        cleaned = self.clean(getattr(alt, "text", "") or "")
        if cleaned is None:
            return ev
        if cleaned == "":
            self.dropped += 1
            return None
        keep = set(cleaned.split())
        words = getattr(alt, "words", None)
        if words:
            words = [w for w in words if str(w).lower() in keep or not words_of(str(w))]
        new_alt = dataclasses.replace(alt, text=cleaned, words=words or None)
        return dataclasses.replace(ev, alternatives=[new_alt, *alts[1:]])
