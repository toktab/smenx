"""Noise filter for the caller's audio, before speech recognition hears it (like Discord's noise suppression).

Raw audio with wind, a fan, traffic or a TV in it makes speech recognition "hear" words nobody said.
The setting is on the SmenX website (Settings, Phone answerer, Noise filter) and is read at the start of each call:

  off   raw audio
  on    always filtered. Phone and website calls (through LiveKit Cloud) also get LiveKit's Krisp noise
        cancellation, the same kind of filter Discord uses, when "Krisp" is ticked
  auto  the agent measures the background noise all the time and turns the filter on by itself when it is
        loud (wind, street, fan), and off again when it is quiet, so a clean voice stays untouched

The filter itself is a 150 Hz low cut (wind is mostly deep rumble) followed by WebRTC's noise suppression
(the one browsers use for calls). It runs
on this PC, costs nothing and works in every mode: console, website test and phone. It always processes the
audio, also while it is "off" in auto mode, so it is warmed up the moment it switches on.

The background level is the quiet part of the last few seconds (the 20th percentile of 10 ms levels), so
speech itself does not count as noise, but steady or frequent noise does.
"""
from __future__ import annotations

import logging
import math
import time
from collections import deque
from collections.abc import Callable

import numpy as np
from livekit import rtc
from livekit.agents.voice import io

log = logging.getLogger("smenx-phone")

MODES = ("off", "on", "auto")
DEFAULT = {"mode": "auto", "krisp": True}


def clean_setting(raw: dict | None) -> dict:
    """The website's setting, with safe defaults for anything missing or wrong."""
    raw = raw if isinstance(raw, dict) else {}
    mode = str(raw.get("mode") or DEFAULT["mode"]).lower()
    return {
        "mode": mode if mode in MODES else DEFAULT["mode"],
        "krisp": bool(raw.get("krisp", DEFAULT["krisp"])),
    }


def level_db(samples: np.ndarray) -> float:
    """Loudness of int16 samples in dBFS (0 = loudest possible, -90 = silence)."""
    if samples.size == 0:
        return -90.0
    rms = math.sqrt(float(np.mean(np.square(samples.astype(np.float32)))))
    return max(-90.0, 20 * math.log10(max(rms, 1e-9) / 32768.0))


class NoiseMeter:
    """Background noise level: the quiet part of the last few seconds."""

    def __init__(self, window_s: float = 3.0, percentile: float = 20.0) -> None:
        self.levels: deque[float] = deque(maxlen=max(10, int(window_s * 100)))  # one per 10 ms
        self.percentile = percentile

    def add(self, db: float) -> None:
        self.levels.append(db)

    @property
    def ready(self) -> bool:
        return len(self.levels) >= min(100, self.levels.maxlen or 100)  # at least 1 s heard

    @property
    def background_db(self) -> float:
        if not self.levels:
            return -90.0
        return float(np.percentile(np.fromiter(self.levels, dtype=np.float32), self.percentile))


class AutoSwitch:
    """Turns the filter on when the background is loud, off when it has been quiet for a while.
    Two thresholds (on above on_db, off below off_db) and a minimum time on, so it does not flicker."""

    def __init__(self, on_db: float = -52.0, off_db: float = -58.0, min_on_s: float = 6.0) -> None:
        self.on_db, self.off_db, self.min_on_s = on_db, off_db, min_on_s
        self.active = False
        self._since = 0.0

    def update(self, background_db: float, now: float) -> bool:
        if not self.active and background_db >= self.on_db:
            self.active, self._since = True, now
        elif self.active and background_db <= self.off_db and now - self._since >= self.min_on_s:
            self.active, self._since = False, now
        return self.active


class HighPass:
    """Cuts the deep rumble under the voice, where most wind noise is (2nd-order Butterworth, 150 Hz).
    Phone lines drop everything under 300 Hz anyway, so speech recognition loses nothing."""

    def __init__(self, rate: int, channels: int, cutoff_hz: float = 150.0) -> None:
        w = 2 * math.pi * cutoff_hz / rate
        alpha = math.sin(w) / math.sqrt(2)
        cw, a0 = math.cos(w), 1 + alpha
        self.b = ((1 + cw) / 2 / a0, -(1 + cw) / a0, (1 + cw) / 2 / a0)
        self.a = (-2 * cw / a0, (1 - alpha) / a0)
        self.state = [[0.0, 0.0, 0.0, 0.0] for _ in range(channels)]  # x1 x2 y1 y2 per channel

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """x: int16 samples (n, channels) -> filtered int16 (n, channels)."""
        b0, b1, b2 = self.b
        a1, a2 = self.a
        y = np.empty(x.shape, dtype=np.float64)
        for c in range(x.shape[1]):
            x1, x2, y1, y2 = self.state[c]
            col = x[:, c].astype(np.float64).tolist()
            out = y[:, c]
            for i, v in enumerate(col):
                r = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
                x2, x1, y2, y1 = x1, v, y1, r
                out[i] = r
            self.state[c] = [x1, x2, y1, y2]
        return np.clip(np.rint(y), -32768, 32767).astype(np.int16)


class NoiseFilterInput(io.AudioInput):
    """Wraps the session's audio input: every frame passes through here before VAD and speech recognition."""

    def __init__(
        self,
        source: io.AudioInput,
        mode: str = "auto",
        *,
        on_db: float = -52.0,
        off_db: float = -58.0,
        min_on_s: float = 6.0,
        on_change: Callable[[bool, float], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        krisp: bool = False,
    ) -> None:
        super().__init__(label="NoiseFilter", source=source)
        self.mode = mode if mode in MODES else "auto"
        self.meter = NoiseMeter()
        self.switch = AutoSwitch(on_db, off_db, min_on_s)
        self.on_change = on_change
        self._clock = clock
        # Krisp already cleans this audio inside LiveKit: here it is only measured (two filters in a row
        # make the voice sound worse, LiveKit warns against it)
        self.krisp = krisp and self.mode == "on"
        self._apm: rtc.AudioProcessingModule | None = None
        self._apm_rate = 0
        self._hp: HighPass | None = None
        self.switches = 0  # how often auto turned it on or off, for the log
        self.filtered_s = 0.0  # seconds of audio that went out filtered
        self.total_s = 0.0

    @property
    def active(self) -> bool:
        return self.mode == "on" or (self.mode == "auto" and self.switch.active)

    @property
    def background_db(self) -> float:
        return self.meter.background_db

    async def __anext__(self) -> rtc.AudioFrame:
        frame = await self.source.__anext__()  # type: ignore[union-attr]
        try:
            return self.process(frame)
        except Exception:  # noqa: BLE001  the call goes on with raw audio
            log.exception("Noise filter failed; this frame goes through unfiltered")
            return frame

    def _get_apm(self, rate: int) -> rtc.AudioProcessingModule:
        if self._apm is None or self._apm_rate != rate:
            self._apm = rtc.AudioProcessingModule(noise_suppression=True, high_pass_filter=True)
            self._apm_rate = rate
            self._hp = None
        return self._apm

    def process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        rate, ch, n = frame.sample_rate, frame.num_channels, frame.samples_per_channel
        self.total_s += n / rate
        if self.mode == "off":
            return frame
        if self.krisp:
            self._measure(frame)
            self.filtered_s += n / rate
            return frame
        step = rate // 100  # the filter works in 10 ms pieces
        raw = np.frombuffer(frame.data, dtype=np.int16).reshape(n, ch)
        out = raw.copy()
        apm = self._get_apm(rate)
        if self._hp is None:
            self._hp = HighPass(rate, ch)
        low_cut = self._hp(raw)  # always, so its state is right when auto switches on
        was = self.active
        for i in range(0, n - n % step, step):
            piece = raw[i : i + step]
            self.meter.add(level_db(piece))
            sub = rtc.AudioFrame(low_cut[i : i + step].tobytes(), rate, ch, step)
            apm.process_stream(sub)  # always, so it is warmed up when auto turns it on
            if self.mode == "auto" and self.meter.ready:
                self.switch.update(self.meter.background_db, self._clock())
            if self.active:
                out[i : i + step] = np.frombuffer(sub.data, dtype=np.int16).reshape(step, ch)
                self.filtered_s += 0.01
        if self.active != was:
            self.switches += 1
            log.info("Noise filter %s (background %.0f dB)", "on" if self.active else "off", self.background_db)
            if self.on_change:
                try:
                    self.on_change(self.active, self.background_db)
                except Exception:  # noqa: BLE001
                    log.debug("noise filter on_change failed", exc_info=True)
        if not self.active and not was:
            return frame
        return rtc.AudioFrame(out.tobytes(), rate, ch, n)

    def _measure(self, frame: rtc.AudioFrame) -> None:
        n, step = frame.samples_per_channel, frame.sample_rate // 100
        raw = np.frombuffer(frame.data, dtype=np.int16).reshape(n, frame.num_channels)
        for i in range(0, n - n % step, step):
            self.meter.add(level_db(raw[i : i + step]))

    def summary(self) -> str:
        share = (self.filtered_s / self.total_s * 100) if self.total_s else 0
        how = "Krisp" if self.krisp else "WebRTC"
        return f"mode {self.mode} ({how}), filtered {share:.0f}% of the call, background {self.background_db:.0f} dB"


def krisp_options():
    """LiveKit Cloud's Krisp noise cancellation (phone and website calls only), or None if not installed."""
    try:
        from livekit.plugins import noise_cancellation
    except Exception as e:  # noqa: BLE001
        log.warning("Krisp noise cancellation is not installed (%s); run setup.bat again. Using the normal filter.", e)
        return None
    return noise_cancellation.NC()
