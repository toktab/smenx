"""ElevenLabs plan / credits left, and a measured credits-per-minute rate for speech-to-text."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone

import httpx

from ..config import get_settings

log = logging.getLogger("usage")
_lock = threading.Lock()

# Used until this app has measured real transcriptions. 6 credits were charged for a
# 9.9 s Scribe v3 clip on this account (Dec 2026) -> about 36 credits per minute.
DEFAULT_CREDITS_PER_MINUTE = 36.0
MAX_SAMPLES = 50


def _samples_file():
    return get_settings().storage_path.parent / "stt_usage_samples.json"


def fetch_subscription(timeout: float = 15) -> dict:
    s = get_settings()
    r = httpx.get(
        s.elevenlabs_base_url.rstrip("/") + "/v1/user/subscription",
        headers={"xi-api-key": s.elevenlabs_api_key},
        timeout=timeout,
    )
    if r.status_code == 401:
        raise PermissionError("ElevenLabs rejected the API key")
    r.raise_for_status()
    return r.json()


def credits_used() -> tuple[int, int] | None:
    """(character_count, next_reset_unix) or None if unavailable. Never raises."""
    try:
        d = fetch_subscription(10)
        return int(d.get("character_count", 0)), int(d.get("next_character_count_reset_unix") or 0)
    except Exception as e:  # noqa: BLE001
        log.info("Could not read ElevenLabs usage: %s", e)
        return None


def _load() -> list[dict]:
    try:
        return json.loads(_samples_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []


def record_sample(model: str, seconds: float, before, after) -> None:
    """Store credits spent for one transcription (skipped if the counter reset in between)."""
    if not before or not after or seconds <= 0:
        return
    if before[1] != after[1]:
        return
    spent = after[0] - before[0]
    if spent <= 0:
        return
    with _lock:
        samples = _load()
        samples.append({"model": model, "seconds": round(seconds, 2), "credits": spent, "at": datetime.now(timezone.utc).isoformat()})
        _samples_file().write_text(json.dumps(samples[-MAX_SAMPLES:]), encoding="utf-8")


def credits_per_minute(model: str) -> tuple[float, str, int]:
    """(rate, 'measured'|'default', samples used)."""
    samples = [x for x in _load() if x.get("model") == model] or _load()
    secs = sum(x["seconds"] for x in samples)
    if secs >= 5:
        return sum(x["credits"] for x in samples) / (secs / 60), "measured", len(samples)
    return DEFAULT_CREDITS_PER_MINUTE, "default", 0
