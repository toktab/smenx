"""Noise filter: auto switches on in steady noise, stays off in a quiet room, off mode never touches the audio."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
rtc = pytest.importorskip("livekit.rtc")
from noise_filter import AutoSwitch, HighPass, NoiseFilterInput, clean_setting, level_db  # noqa: E402

RATE = 24000
STEP = RATE // 20  # 50 ms frames, like LiveKit's room input


def run(nf: NoiseFilterInput, x: np.ndarray) -> np.ndarray:
    out = []
    for i in range(0, len(x), STEP):
        f = rtc.AudioFrame(x[i : i + STEP].tobytes(), RATE, 1, STEP)
        out.append(np.frombuffer(nf.process(f).data, dtype=np.int16))
    return np.concatenate(out)


def noisy(seconds: float, amp: float, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(RATE * seconds)
    rumble = np.cumsum(rng.standard_normal(n))
    rumble -= np.convolve(rumble, np.ones(1200) / 1200, "same")
    rumble /= np.abs(rumble).max()
    return np.clip(rumble * amp + rng.standard_normal(n) * amp / 5, -32768, 32767).astype(np.int16)


def test_auto_turns_on_in_wind_and_lowers_it():
    x = noisy(6, 3000)
    nf = NoiseFilterInput(None, "auto")
    y = run(nf, x)
    assert nf.active
    late = slice(RATE * 3, None)
    assert level_db(y[late]) < level_db(x[late]) - 4


def test_auto_stays_off_when_quiet_and_passes_audio_unchanged():
    x = noisy(4, 30)
    nf = NoiseFilterInput(None, "auto")
    y = run(nf, x)
    assert not nf.active
    assert np.array_equal(x, y)


def test_off_mode_is_raw():
    x = noisy(2, 3000)
    nf = NoiseFilterInput(None, "off")
    assert np.array_equal(run(nf, x), x)
    assert not nf.active


def test_on_mode_filters_from_the_start():
    x = noisy(2, 3000)
    nf = NoiseFilterInput(None, "on")
    y = run(nf, x)
    assert nf.active and not np.array_equal(x, y)


def test_krisp_mode_only_measures():
    x = noisy(2, 3000)
    nf = NoiseFilterInput(None, "on", krisp=True)
    assert np.array_equal(run(nf, x), x)
    assert nf.background_db > -50


def test_auto_switch_hysteresis_and_minimum_time_on():
    s = AutoSwitch(on_db=-52, off_db=-58, min_on_s=6)
    assert s.update(-60, 0) is False
    assert s.update(-50, 1) is True
    assert s.update(-55, 2) is True  # between the two levels: stays on
    assert s.update(-65, 3) is True  # quiet, but on for only 2 s
    assert s.update(-65, 8) is False


def test_high_pass_cuts_rumble_keeps_voice_band():
    t = np.arange(RATE) / RATE
    hp = HighPass(RATE, 1)
    low = (np.sin(2 * np.pi * 40 * t) * 10000).astype(np.int16).reshape(-1, 1)
    assert level_db(hp(low)[RATE // 2 :]) < level_db(low) - 20
    hp = HighPass(RATE, 1)
    voice = (np.sin(2 * np.pi * 800 * t) * 10000).astype(np.int16).reshape(-1, 1)
    assert abs(level_db(hp(voice)[RATE // 2 :]) - level_db(voice)) < 0.5


def test_clean_setting_defaults():
    assert clean_setting(None) == {"mode": "auto", "krisp": True}
    assert clean_setting({"mode": "ON", "krisp": False}) == {"mode": "on", "krisp": False}
    assert clean_setting({"mode": "loud"})["mode"] == "auto"
