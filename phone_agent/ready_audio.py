"""Fixed lines (the greeting, "ბოდიში, სად შევცდი?" ...) said from audio made once, instead of asking the voice
service every time: the line starts at once and costs no voice credits.

The audio is made the first time a line is needed (that call still uses the voice service as usual) and kept in
ready_audio\\ as a WAV file. The file name comes from the voice, the voice model and the exact text, so changing any
of them in SmenX simply makes a new file; old files can be deleted at any time.
Lines with digits are not kept: the voice gets digits as Georgian words, and they usually change between calls.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import wave
from pathlib import Path
from typing import AsyncIterator

from livekit import rtc

log = logging.getLogger("smenx-phone")

FRAME_MS = 20


class ReadyAudio:
    def __init__(self, folder: Path, voice_key: str) -> None:
        self.folder = folder
        self.voice_key = voice_key
        self._making: set[str] = set()

    @staticmethod
    def can_keep(text: str) -> bool:
        return bool(text.strip()) and not re.search(r"\d", text)

    def path(self, text: str) -> Path:
        h = hashlib.sha256(f"{self.voice_key}\n{text.strip()}".encode("utf-8")).hexdigest()[:20]
        return self.folder / f"{h}.wav"

    def get(self, text: str) -> list[rtc.AudioFrame] | None:
        """The line's audio as 20 ms frames, or None if it was not made yet (or the file is broken)."""
        if not self.can_keep(text):
            return None
        p = self.path(text)
        if not p.exists():
            return None
        try:
            with wave.open(str(p), "rb") as w:
                rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
                data = w.readframes(w.getnframes())
        except (OSError, wave.Error, EOFError):
            log.debug("ready audio %s unreadable, made again", p.name, exc_info=True)
            p.unlink(missing_ok=True)
            return None
        if width != 2 or not data:
            return None
        per = rate * FRAME_MS // 1000
        step = per * ch * 2
        frames = []
        for i in range(0, len(data), step):
            chunk = data[i:i + step]
            n = len(chunk) // (ch * 2)
            if n:
                frames.append(rtc.AudioFrame(data=chunk[: n * ch * 2], sample_rate=rate, num_channels=ch,
                                             samples_per_channel=n))
        return frames

    async def make(self, tts, text: str) -> bool:
        """Makes the line's audio with the voice service and keeps it. Never raises."""
        if not self.can_keep(text) or self.path(text).exists() or text in self._making:
            return False
        self._making.add(text)
        try:
            frames: list[rtc.AudioFrame] = []
            async with tts.synthesize(text.strip()) as stream:
                async for ev in stream:
                    frames.append(ev.frame)
            if not frames:
                return False
            rate, ch = frames[0].sample_rate, frames[0].num_channels
            if any(f.sample_rate != rate or f.num_channels != ch for f in frames):
                return False
            self.folder.mkdir(exist_ok=True)
            p = self.path(text)
            tmp = p.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(ch)
                w.setsampwidth(2)
                w.setframerate(rate)
                for f in frames:
                    w.writeframes(bytes(f.data))
            tmp.replace(p)
            log.info("Ready audio made for %r", text[:40])
            return True
        except Exception as e:  # noqa: BLE001  the call goes on with the voice service
            log.debug("could not make ready audio for %r: %s", text[:40], e)
            return False
        finally:
            self._making.discard(text)

    async def make_all(self, tts, texts: list[str]) -> None:
        for t in dict.fromkeys(texts):
            await self.make(tts, t)
            await asyncio.sleep(0)


async def play(frames: list[rtc.AudioFrame]) -> AsyncIterator[rtc.AudioFrame]:
    for f in frames:
        yield f
