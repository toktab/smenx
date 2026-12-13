"""Text to speech for AI answers (ElevenLabs, cached on disk so replaying costs nothing)."""
from __future__ import annotations

import hashlib

import httpx

from ..config import get_settings

DEFAULT_VOICE = "EXAVITQu4vr4xnSDxMaL"  # "Sarah"
TTS_MODEL = "eleven_v4_turbo"  # supports Georgian


class TTSError(Exception):
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _dir():
    d = get_settings().storage_path.parent / "tts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_voices() -> list[dict]:
    s = get_settings()
    r = httpx.get(s.elevenlabs_base_url.rstrip("/") + "/v1/voices", headers={"xi-api-key": s.elevenlabs_api_key}, timeout=20)
    if r.status_code == 401:
        raise TTSError("bad_api_key", "ElevenLabs rejected the API key", 401)
    r.raise_for_status()
    return [{"id": v["voice_id"], "name": v.get("name", v["voice_id"])} for v in r.json().get("voices", [])]


def speak(text: str, voice: str | None = None) -> bytes:
    s = get_settings()
    voice = voice or DEFAULT_VOICE
    text = text.strip()[:2000]
    key = hashlib.sha256(f"{TTS_MODEL}|{voice}|{text}".encode("utf-8")).hexdigest()
    f = _dir() / f"{key}.mp3"
    if f.exists():
        return f.read_bytes()
    try:
        r = httpx.post(
            s.elevenlabs_base_url.rstrip("/") + f"/v1/text-to-speech/{voice}",
            headers={"xi-api-key": s.elevenlabs_api_key, "Accept": "audio/mpeg"},
            json={"text": text, "model_id": TTS_MODEL},
            timeout=60,
        )
    except httpx.TransportError as e:
        raise TTSError("offline", f"Can't reach ElevenLabs ({e.__class__.__name__}).", 503)
    if r.status_code == 401:
        raise TTSError("bad_api_key", "ElevenLabs rejected the API key", 401)
    if r.status_code in (402, 429) or "quota" in r.text.lower():
        raise TTSError("quota", "ElevenLabs credits are used up or rate-limited.", 429)
    if r.status_code >= 400:
        raise TTSError("provider_error", f"ElevenLabs TTS error {r.status_code}: {r.text[:200]}")
    f.write_bytes(r.content)
    return r.content
