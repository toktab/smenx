"""Decides if what the phone heard was really said to the AI, or only noise.

The microphone also hears a TV, people talking in the room, the caller talking to someone else, and
speech recognition sometimes writes words nobody said. Without a check the answering AI replies to all
of it. Every finished piece of the caller's speech goes to a small fast AI (Groq, with Gemini as backup)
that looks at the last lines of the call and answers: is this part of the conversation with the AI?

It never holds the call up and never loses real words:
  - numbers, phone-number talk and yes/no answers always count (no AI request at all),
  - a single word always counts (there is nothing to judge by),
  - the answering AI waits at most CHECK_WAIT_S for the verdict; slow, rate limited or down = it counts,
  - a line is dropped only when the checker is sure (confidence >= CHECK_MIN_CONFIDENCE).
A dropped line gets no AI reply and stays out of the call note, but it is kept in the saved
transcript, marked "ignored", so staff can see (and hear) what was left out.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import deque
from dataclasses import dataclass

import httpx

from georgian_numbers import number_signature
from number_capture import reply_kind

log = logging.getLogger("smenx-phone")

CHECK_PROMPT = """You watch a Georgian phone call between a caller and a business's AI phone assistant.
The phone microphone also picks up other sound: a TV or radio, people talking in the background, the caller talking
to someone else in the room, and speech recognition sometimes invents short phrases nobody said.
You get the last lines of the call and the newest line heard from the caller's side.
Decide if the newest line is said TO the assistant as part of this call (an answer, a question, a request, a greeting,
a name, a time, a correction, even if off-topic or rude), or if it is NOT meant for the assistant (background talk,
TV, a side conversation, random words that do not fit at all).
When in doubt, it IS meant for the assistant. Misheard words are normal: judge the intent, not the spelling.
Reply with JSON only: {"relevant": true|false, "confidence": <0.0-1.0>, "reason": "<a few English words>"}"""

# words that are part of any phone talk: a line made of them is never noise
_CALL_WORDS = {"ალო", "გისმენთ", "გამარჯობა", "გამარჯობათ", "ბოდიში", "მადლობა", "გმადლობთ", "ნახვამდის",
               "კარგით", "კარგი", "მომისმინეთ", "გაიმეორეთ", "რა", "როგორ", "ვერ", "გავიგე", "გაიგეთ"}
_WORDS = re.compile(r"[ა-ჰᲐ-Ჿ]+|[A-Za-z]+|\d+")


@dataclass
class Verdict:
    relevant: bool
    reason: str = ""
    confidence: float | None = None
    by: str = "rule"  # rule | ai | timeout | error


def always_relevant(text: str, *, number_talk: bool = False) -> str | None:
    """Why a line counts without asking the AI (None: ask). Numbers and yes/no answers must never be lost:
    number capture, word fixer and number moments depend on them."""
    words = _WORDS.findall(text or "")
    if not words:
        return "empty"
    if number_talk:
        return "number talk"
    if any(w.isdigit() for w in words) or number_signature(text):
        return "number"
    if reply_kind(text):
        return "yes/no"
    if len(words) < 2:
        return "one word"
    if all(w.lower() in _CALL_WORDS for w in words):
        return "call words"
    return None


class RelevanceChecker:
    """providers: [(base_url, api_key, model), ...] tried in order, all OpenAI-compatible
    (Groq, and Gemini's https://generativelanguage.googleapis.com/v1beta/openai)."""

    def __init__(self, providers: list[tuple[str, str, str]], *, wait_s: float = 0.6, timeout_s: float = 2.5,
                 min_confidence: float = 0.75) -> None:
        self.providers = [(u.rstrip("/"), k, m) for u, k, m in providers if k]
        self.wait_s, self.timeout_s, self.min_confidence = wait_s, timeout_s, min_confidence
        self._recent: deque[str] = deque(maxlen=6)
        self._tasks: dict[str, asyncio.Task] = {}
        self._pause_until: dict[str, float] = {}  # provider -> rest until (after a rate limit)
        self._http = httpx.AsyncClient(timeout=timeout_s)
        self._said_unavailable = False
        self.ignored = 0

    # ---- the AI request -------------------------------------------------------------------
    async def _ask_one(self, url: str, key: str, model: str, user: dict) -> dict | None:
        if time.monotonic() < self._pause_until.get(url + model, 0):
            return None
        body = {
            "model": model,
            "temperature": 0,
            "max_tokens": 120,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": CHECK_PROMPT},
                         {"role": "user", "content": json.dumps(user, ensure_ascii=False)}],
        }
        if "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        r = await self._http.post(f"{url}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 429:
            wait = float(r.headers.get("retry-after") or 20)
            self._pause_until[url + model] = time.monotonic() + min(max(wait, 5), 60)
            return None
        if r.status_code >= 400:
            log.debug("relevance checker %s: HTTP %s %s", model, r.status_code, r.text[:160])
            return None
        content = r.json()["choices"][0]["message"]["content"] or ""
        return json.loads(content[content.find("{"): content.rfind("}") + 1])

    async def _ask(self, user: dict) -> dict | None:
        for url, key, model in self.providers:
            try:
                out = await self._ask_one(url, key, model, user)
            except Exception as e:  # noqa: BLE001  never breaks the call
                log.debug("relevance checker %s failed: %s", model, e.__class__.__name__)
                out = None
            if isinstance(out, dict) and "relevant" in out:
                self._said_unavailable = False
                return out
        if not self._said_unavailable:
            log.info("Relevance checker not available right now; every line counts")
            self._said_unavailable = True
        return None

    async def _check(self, text: str, recent: list[str]) -> Verdict:
        out = await self._ask({"recent": recent[-5:], "newest_from_caller_side": text})
        if out is None:
            return Verdict(True, "checker unavailable", by="error")
        relevant = out.get("relevant")
        try:
            conf = float(out.get("confidence"))
        except (TypeError, ValueError):
            conf = None
        reason = str(out.get("reason") or "")[:80]
        if relevant is False and conf is not None and conf >= self.min_confidence:
            return Verdict(False, reason, conf, by="ai")
        return Verdict(True, reason, conf, by="ai")

    # ---- live, while the caller talks -----------------------------------------------------
    def context(self, role: str, text: str) -> None:
        """Remember a line of the call that counted (ignored lines are not context)."""
        if text.strip():
            self._recent.append(f"{'AI' if role == 'ai' else 'Caller'}: {text.strip()}")

    def heard(self, text: str) -> None:
        """The caller's words so far in this turn: start checking them in the background, so the
        verdict is usually ready the moment the turn ends."""
        text = text.strip()
        if not self.providers or text in self._tasks or always_relevant(text):
            return
        for old in [p for p, t in self._tasks.items() if not t.done()]:
            if old != text and text.startswith(old):  # the turn grew: the shorter check is no longer needed
                self._tasks.pop(old).cancel()
        self._tasks[text] = asyncio.create_task(self._check(text, list(self._recent)))

    async def verdict(self, text: str, *, number_talk: bool = False) -> Verdict:
        """Called when the caller has finished. Waits at most wait_s; anything unclear counts."""
        text = text.strip()
        why = always_relevant(text, number_talk=number_talk)
        if why or not self.providers:
            return Verdict(True, why or "no checker")
        task = self._tasks.get(text)
        if task is None:
            task = self._tasks[text] = asyncio.create_task(self._check(text, list(self._recent)))
        try:
            v = await asyncio.wait_for(asyncio.shield(task), timeout=self.wait_s)
        except asyncio.TimeoutError:
            return Verdict(True, "too slow", by="timeout")
        except Exception:  # noqa: BLE001
            return Verdict(True, "checker failed", by="error")
        finally:
            if len(self._tasks) > 40:  # keep memory small on long calls
                for p in list(self._tasks)[:-10]:
                    self._tasks.pop(p)
        if not v.relevant:
            self.ignored += 1
        return v

    async def aclose(self) -> None:
        for t in self._tasks.values():
            t.cancel()
        await self._http.aclose()
