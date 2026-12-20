"""Fixes words the speech recognition misheard, while the caller is still talking.

Example: the caller says "კბილი მტკივა" but it is heard as "ყელი მტკივა" in a dental clinic.
Every finished piece of speech goes to a small fast AI (Groq by default, so the answering
AI's free quota is not used). It looks at the business words and the last lines of the call
and swaps only words that clearly don't fit. It runs beside the call and never holds it up:
the answering AI waits at most FIX_WAIT_S for it, then goes on with what was heard.
If the fixer is slow, rate limited or down, the heard text is used as it is.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import logging
import re
import time
from collections import deque
from pathlib import Path

import httpx

from georgian_numbers import number_signature

log = logging.getLogger("smenx-phone")

FIX_PROMPT = """You fix speech-recognition mistakes in a Georgian phone call to a business.
You get the business's key words, the last lines of the call, and the newest line heard from the caller.
Change a word ONLY when it clearly does not fit the context and a similar-sounding Georgian word fits much better
(for example "ყელი" heard in a dental clinic when the caller means "კბილი").
Keep everything else exactly as heard: same words, same order, same numbers and number words (ხუთი, ცხრა, ...), even if they look odd. Never answer the caller, never add words. Never change yes/no/not words (კი, დიახ, არა, არ, არი, ...).
If nothing is clearly wrong, return the line unchanged.
Reply with JSON only: {"text": "<the line, fixed>"}"""

CLEANUP_PROMPT = """You clean up speech-recognition mistakes in the transcript of a finished Georgian phone call to a business.
You get the business's key words and the whole call. Lines from "client" were heard by speech recognition and may
contain misheard words; "ai" lines are correct. Fix only words that clearly do not fit and where a similar-sounding
Georgian word fits much better. Never add, drop or reorder content, never change numbers.
Reply with JSON only: {"fixes": [{"i": <line index>, "text": "<the whole line, fixed>"}]} listing only changed lines."""

KEYTERM_PROMPT = """From this business description, list the words a caller is most likely to say that a Georgian speech
recognizer could miss: the business name, services, products, staff names, places, special terms. Georgian words as
written in the text, single words or short phrases (1-3 words), most important first, at most 40.
Reply with JSON only: {"terms": ["...", "..."]}"""


def small_change(heard: str, fixed: str, max_ratio: float = 0.4) -> bool:
    """True when the fix only swaps a few words (guards against the AI rewriting or answering)."""
    a, b = heard.split(), fixed.split()
    if not b or abs(len(a) - len(b)) > max(1, len(a) // 4):
        return False
    changed = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in
                  difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes() if op != "equal")
    return changed <= max(1, round(len(a) * max_ratio))


# yes / no / not: a "fix" that changes one of these turns the meaning around ('ეგ არი' -> 'ეგ არა')
_KEEP = {"არა", "არ", "ვერ", "ნუ", "კი", "დიახ", "ხო", "ჰო", "კარგი", "არი", "არის", "სწორია", "სწორი"}


def _meaning_words(s: str) -> list[str]:
    return [w for w in re.findall(r"[ა-ჰᲐ-Ჿ]+", s.lower()) if w in _KEEP]


_GEO = re.compile(r"[ა-ჰ]")
_LATIN = re.compile(r"[A-Za-z]")


def normalize(s: str) -> str:
    """Lowercase, Mtavruli capitals as normal letters ('Გამარჯობა' -> 'გამარჯობა'), no punctuation or extra spaces:
    two lines that are equal here differ only in how they are written."""
    s = (s or "").lower()  # Python maps Mtavruli (U+1C90..) to Mkhedruli
    return " ".join(re.findall(r"[ა-ჰ]+|[a-z]+|\d+", s))


def _foreign(s: str) -> int:
    """Letters that are neither Georgian nor Latin (Hebrew, Cyrillic, ...)."""
    return sum(1 for ch in s if ch.isalpha() and not ("\u10a0" <= ch <= "\u10ff" or "\u1c90" <= ch <= "\u1cbf"
                                                       or "\u2d00" <= ch <= "\u2d2f" or ch.isascii()))


def bad_fix(heard: str, fixed: str) -> str | None:
    """Why a fix must not be used (None: it may be used)."""
    if normalize(heard) == normalize(fixed):
        return "only capitals or punctuation"
    if len(_LATIN.findall(fixed)) > len(_LATIN.findall(heard)):
        return "adds Latin letters"  # 'დიდი' -> 'დიდიi'
    if _foreign(fixed) > _foreign(heard):
        return "adds letters of another alphabet"  # 'უბრალოდ' -> 'פשוטად' (20 Dec web test)
    for w in re.findall(r"\S+", fixed):
        core = w.strip(".,!?;:…\"'()-")
        if _GEO.search(core) and _LATIN.search(core):
            return "mixes Georgian and Latin in one word"
    if not small_change(heard, fixed):
        return "too big a change"
    if _digits(fixed) != _digits(heard):
        return "changes a number"
    if _meaning_words(fixed) != _meaning_words(heard):
        return "changes yes/no/not"
    return None


def _digits(s: str) -> list[int]:
    """The numbers in a line, written in digits or said in words: a fix must never change them."""
    return number_signature(s)


class WordFixer:
    def __init__(self, *, api_key: str, model: str, base_url: str = "https://api.groq.com/openai/v1",
                 business: str = "", keyterms: list[str] | None = None, wait_s: float = 0.25,
                 timeout_s: float = 3.0, on_change=None) -> None:
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")
        self.business = business
        self.keyterms = keyterms or []
        self.wait_s, self.timeout_s = wait_s, timeout_s
        self.on_change = on_change  # called when a fix arrives (the website then shows it)
        self.fixed: dict[str, str] = {}  # heard piece -> fixed piece
        self._tasks: dict[str, asyncio.Task] = {}
        self._recent: deque[str] = deque(maxlen=6)
        self._pause_until = 0.0  # after a rate limit, rest instead of hammering the API
        self._http = httpx.AsyncClient(timeout=timeout_s)
        self._said_unavailable = False

    # ---- the AI request -------------------------------------------------------------------
    async def _ask(self, system: str, user: dict, *, timeout: float | None = None, max_tokens: int = 400,
                   json_mode: bool = True) -> dict | None:
        if time.monotonic() < self._pause_until:
            return None
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(user, ensure_ascii=False)}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        try:
            r = await self._http.post(f"{self.base_url}/chat/completions", json=body,
                                      headers={"Authorization": f"Bearer {self.api_key}"},
                                      timeout=timeout or self.timeout_s)
            if r.status_code == 429:
                wait = float(r.headers.get("retry-after") or 20)
                self._pause_until = time.monotonic() + min(max(wait, 5), 60)
                log.debug("word fixer rate limited for %.0f s", wait)
                return None
            if r.status_code >= 400:
                try:
                    why = str(r.json().get("error", {}).get("message", ""))[:160]
                except Exception:  # noqa: BLE001
                    why = r.text[:160]
                log.debug("word fixer: HTTP %s %s", r.status_code, why)
                if r.status_code == 400 and json_mode and "json" in why.lower():
                    # Groq's JSON mode refused the model's answer: ask once more and read the JSON ourselves
                    return await self._ask(system, user, timeout=timeout, max_tokens=max_tokens, json_mode=False)
                if not self._said_unavailable:
                    log.info("Word fixer not available right now (HTTP %s: %s); using the heard text", r.status_code, why)
                    self._said_unavailable = True
                return None
            content = r.json()["choices"][0]["message"]["content"] or ""
            self._said_unavailable = False
            return json.loads(content[content.find("{"): content.rfind("}") + 1])
        except Exception as e:  # noqa: BLE001  never breaks the call
            if not self._said_unavailable:
                log.info("Word fixer not available right now (%s); using the heard text", e.__class__.__name__)
                self._said_unavailable = True
            return None

    # ---- live, while the caller talks -----------------------------------------------------
    def context(self, role: str, text: str) -> None:
        """Remember a line of the call (the fixer reads the last few)."""
        if text.strip():
            self._recent.append(f"{'AI' if role == 'ai' else 'Caller'}: {text.strip()}")

    def heard(self, piece: str) -> None:
        """A finished piece of the caller's speech: start fixing it in the background."""
        piece = piece.strip()
        # one word alone has no context to judge by: the fixer only guessed there ('იყვნენ' -> 'გაიყვან')
        if len(piece.split()) < 2 or piece in self._tasks or not re.search(r"[ა-ჰ]", piece):
            return
        self._tasks[piece] = asyncio.create_task(self._fix(piece, list(self._recent)))

    async def _fix(self, piece: str, recent: list[str]) -> str:
        out = await self._ask(FIX_PROMPT, {"business_words": ", ".join(self.keyterms[:40]) or self.business[:600],
                                           "recent": recent[-4:], "heard": piece}, max_tokens=300)
        text = str((out or {}).get("text") or "").strip()
        why = bad_fix(piece, text) if text and text != piece else "no change"
        if why is None:
            self.fixed[piece] = text
            log.debug("word fix: %r -> %r", piece, text)
        elif why != "no change":
            log.debug("word fix not used (%s): %r -> %r", why, piece, text)
            if self.on_change:
                self.on_change()
        return self.fixed.get(piece, piece)

    def apply(self, text: str) -> str:
        """The text with every fix known so far."""
        for heard, fixed in self.fixed.items():
            if heard in text:
                text = text.replace(heard, fixed, 1)
        return text

    async def fix_turn(self, text: str) -> str:
        """Called when the caller has finished: wait a moment for fixes still running, then fix."""
        running = [t for p, t in self._tasks.items() if p in text and not t.done()]
        if running:
            await asyncio.wait(running, timeout=self.wait_s)
        return self.apply(text)

    # ---- after the call -------------------------------------------------------------------
    async def cleanup(self, turns: list[dict], timeout: float = 8.0) -> list[dict]:
        """One pass over the whole saved call. Changed client lines keep what was heard in 'heard'."""
        lines = [{"i": i, "role": t["role"], "text": t["text"]} for i, t in enumerate(turns)]
        if not any(t["role"] == "client" for t in turns):
            return turns
        out = await self._ask(CLEANUP_PROMPT, {"business_words": ", ".join(self.keyterms[:40]) or self.business[:600],
                                               "call": lines}, timeout=timeout, max_tokens=2000)
        result = [dict(t) for t in turns]
        for fix in (out or {}).get("fixes") or []:
            try:
                i, text = int(fix["i"]), str(fix["text"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 <= i < len(result)) or result[i]["role"] != "client" or not text:
                continue
            heard = result[i].get("heard") or result[i]["text"]
            if text != result[i]["text"] and len(heard.split()) >= 2 and bad_fix(heard, text) is None:
                result[i]["heard"] = heard
                result[i]["text"] = text
        return result

    # ---- words to tell the speech recognition --------------------------------------------
    async def keyterms_for(self, business: str, cache: Path) -> list[str]:
        """Business words for Deepgram, worked out once per business text and kept in a file."""
        if not business.strip():
            return []
        h = hashlib.sha256(business.encode()).hexdigest()[:16]
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("hash") == h:
                return saved.get("terms") or []
        except (OSError, ValueError):
            pass
        out = await self._ask(KEYTERM_PROMPT, {"business": business[:6000]}, timeout=6, max_tokens=600)
        terms = clean_terms((out or {}).get("terms") or [])
        if terms:
            try:
                cache.write_text(json.dumps({"hash": h, "terms": terms}, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass
        return terms

    async def aclose(self) -> None:
        for t in self._tasks.values():
            t.cancel()
        await self._http.aclose()


def clean_terms(terms, limit: int = 40) -> list[str]:
    """Short, unique terms; Deepgram allows about 100 words in total."""
    out: list[str] = []
    words = 0
    for t in terms:
        t = re.sub(r"\s+", " ", str(t)).strip(" ,.;:\"'")
        n = len(t.split())
        if not t or n > 3 or len(t) > 40 or t in out:
            continue
        if words + n > 90 or len(out) >= limit:
            break
        out.append(t)
        words += n
    return out
