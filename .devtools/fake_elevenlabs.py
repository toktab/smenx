"""Fake ElevenLabs speech-to-text server for local testing without an API key.
Run: venv\\Scripts\\python.exe ..\\.devtools\\fake_elevenlabs.py  (listens on 127.0.0.1:8765)
Then set ELEVENLABS_BASE_URL=http://127.0.0.1:8765 in backend/.env"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import tempfile

import uvicorn
from fastapi import FastAPI, File, Form, Header, UploadFile
from fastapi.responses import JSONResponse

from app.services.audio import probe_duration_ms

app = FastAPI()
TEXT = ("გამარჯობა ეს არის სატესტო ჩანაწერი ქართული მეტყველების ამოცნობისთვის "
        "ჩვენ ვამოწმებთ როგორ მუშაობს სიტყვების მონიშვნა და რედაქტირება "
        "თითოეულ სიტყვას აქვს დაწყებისა და დასრულების დრო").split()


@app.post("/v1/speech-to-text")
async def stt(file: UploadFile = File(...), model_id: str = Form(...), xi_api_key: str = Header(default="")):
    if xi_api_key == "bad":
        return JSONResponse({"detail": {"status": "invalid_api_key", "message": "Invalid API key"}}, 401)
    with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename or "a.wav").suffix) as f:
        f.write(await file.read())
    dur = (probe_duration_ms(Path(f.name)) or 10000) / 1000
    words, t, i = [], 0.2, 0
    while t < dur - 0.3:
        w = TEXT[i % len(TEXT)]
        length = 0.15 + 0.06 * len(w)
        words.append({"text": w, "type": "word", "start": round(t, 3), "end": round(min(t + length, dur), 3),
                      "speaker_id": "speaker_0" if (i // 12) % 2 == 0 else "speaker_1",
                      "logprob": -1.6 if i % 9 == 4 else -0.1})
        words.append({"text": " ", "type": "spacing", "start": round(t + length, 3), "end": round(t + length + 0.12, 3)})
        t += length + 0.12 + (1.8 if i % 25 == 24 else 0)
        i += 1
    return {"language_code": "ka", "language_probability": 0.99, "text": " ".join(w["text"] for w in words if w["type"] == "word"),
            "audio_duration_secs": dur, "transcription_id": "fake-" + model_id, "words": words}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765)
