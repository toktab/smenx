"""What happens in a call, sent live to the SmenX website's Test page (the browser is in the same LiveKit room).

The Test page shows each line as speech recognition hears it, then marks it when the caller's turn is finished:
  related   said to the AI, it answers (with the fixed words, if the word fixer changed any)
  ignored   not said to the AI or misheard (TV, side talk, a phrase nobody said): no reply, kept in the saved text
  number    half a phone number: the agent waits for the rest
and the AI's lines and its state (listening, thinking, speaking), and the noise filter (on/off, background level). Only a web test room gets this: in console
mode and on real phone calls (the caller is a SIP phone) nothing is sent. Sending never breaks the call.
"""
from __future__ import annotations

import asyncio
import json
import logging

log = logging.getLogger("smenx-phone")

TOPIC = "smenx"
WEB_TEST_ATTR = "smenx.test"  # the Test page's token puts smenx.test=web on the browser participant


def is_web_test(attributes: dict | None) -> bool:
    return (attributes or {}).get(WEB_TEST_ATTR) == "web"


class LiveFeed:
    def __init__(self, room=None) -> None:
        self.room = room  # None: nothing is sent (console mode, phone calls)
        self._tasks: set[asyncio.Task] = set()
        self.sent: list[dict] = []  # the last messages, for tests

    @property
    def on(self) -> bool:
        return self.room is not None

    def send(self, msg: dict) -> None:
        if self.room is None:
            return
        self.sent = [*self.sent[-50:], msg]
        try:
            payload = json.dumps(msg, ensure_ascii=False).encode("utf-8")
            t = asyncio.get_running_loop().create_task(self._publish(payload))
        except Exception:  # noqa: BLE001  no running loop, or the room is gone
            return
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _publish(self, payload: bytes) -> None:
        try:
            await self.room.local_participant.publish_data(payload, reliable=True, topic=TOPIC)
        except Exception:  # noqa: BLE001
            log.debug("could not send a line to the Test page", exc_info=True)

    # ---- the events -------------------------------------------------------------------------
    def heard(self, text: str, final: bool) -> None:
        if (text or "").strip():
            self.send({"t": "heard", "text": text.strip(), "final": bool(final)})

    def turn(self, heard: str, mark: str, *, text: str | None = None, reason: str = "", by: str = "",
             confidence: float | None = None) -> None:
        """mark: related | ignored | number. text: what the AI was given, when it differs from what was heard."""
        msg: dict = {"t": "turn", "heard": heard, "mark": mark}
        if text and text != heard:
            msg["text"] = text
        if reason:
            msg["reason"] = reason[:200]
        if by:
            msg["by"] = by
        if confidence is not None:
            msg["confidence"] = round(float(confidence), 2)
        self.send(msg)

    def ai(self, text: str) -> None:
        if (text or "").strip():
            self.send({"t": "ai", "text": text.strip()})

    def state(self, who: str, state: str) -> None:
        self.send({"t": "state", "who": who, "state": str(state)})

    def noise(self, mode: str, on: bool, db: float, krisp: bool = False) -> None:
        """The noise filter: its mode, whether it is filtering now, and the background level in dBFS."""
        self.send({"t": "noise", "mode": mode, "on": bool(on), "db": round(float(db)), "krisp": bool(krisp)})

    def echo(self, text: str) -> None:
        """Speech recognition heard the AI's own voice coming back (speakers into the microphone): ignored."""
        if (text or "").strip():
            self.send({"t": "echo", "text": text.strip()})

    def call(self, smenx_id) -> None:
        self.send({"t": "call", "id": smenx_id})
