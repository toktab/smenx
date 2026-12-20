from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    elevenlabs_api_key: str = ""
    elevenlabs_stt_model: str = "scribe_v3"
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    stt_language: str = "ka"
    stt_diarize: bool = True
    database_url: str = "mysql+pymysql://scribe:password@localhost:3306/kartuli_scribe?charset=utf8mb4"
    storage_dir: str = "../storage/audio"
    max_upload_mb: int = 500
    max_recording_minutes: int = 120
    uncertain_logprob_threshold: float = -1.0
    cors_origins: str = "http://localhost:5173"
    stt_rate_usd_per_hour: float = 0.22
    stt_timeout_seconds: float = 900.0

    # Second AI (checker + translation): Google Gemini
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    mistral_api_key: str = ""
    mistral_base_url: str = "https://api.mistral.ai/v1"
    ai_model: str = ""  # empty = newest Gemini Flash (or first Groq/Mistral model if no Gemini key)
    ai_timeout_seconds: float = 180.0

    # Phone agent (phone_agent/): optional shared secret it must send as X-Agent-Token when posting calls
    phone_agent_token: str = ""
    # after a call, re-transcribe its recording with Scribe for the saved text and the call note (0 = off)
    call_rescribe: bool = True
    # after a call, listen 3 times to where the caller said name / number / reason / time, and score each (0 = off)
    call_verify: bool = True
    # the model that writes the call note right after a call ("" = the default AI model)
    call_note_model: str = "gemini-3.5-flash-lite"
    # Gemini models that listen (two listeners; each takes every second one, the next one is its backup)
    call_verify_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-flash-latest,gemini-flash-lite-latest"
    # LiveKit for the website's Test call (empty = read from phone_agent/.env)
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_key_set(self) -> bool:
        return bool(self.gemini_api_key) and self.gemini_api_key != "your_key_here"

    @property
    def api_key_set(self) -> bool:
        return bool(self.elevenlabs_api_key) and self.elevenlabs_api_key != "your_key_here"


@lru_cache
def get_settings() -> Settings:
    return Settings()
