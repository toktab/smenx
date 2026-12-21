import io
import struct

from fastapi.testclient import TestClient

from app.main import app
from app.services import stt_elevenlabs

client = TestClient(app)

FAKE = {
    "language_code": "ka", "language_probability": 0.98, "text": "გამარჯობა მეგობარო",
    "audio_duration_secs": 1.0, "transcription_id": "abc",
    "words": [
        {"text": "გამარჯობა", "type": "word", "start": 0.1, "end": 0.5, "speaker_id": "speaker_0", "logprob": -0.05},
        {"text": " ", "type": "spacing", "start": 0.5, "end": 0.55},
        {"text": "მეგობარო", "type": "word", "start": 0.55, "end": None, "speaker_id": "speaker_0", "logprob": -2.0},
    ],
}


def wav_bytes(seconds=1.0, rate=8000):
    n = int(seconds * rate)
    data = b"\x00\x00" * n
    hdr = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    return hdr + b"data" + struct.pack("<I", len(data)) + data


def upload(monkeypatch, payload=FAKE, name="test.wav", body=None):
    monkeypatch.setattr(stt_elevenlabs, "call_scribe", lambda path, model, mime: payload)
    return client.post("/api/recordings", files={"file": (name, io.BytesIO(body or wav_bytes()), "audio/wav")},
                       data={"source": "upload"})


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["db"] == "ok"


def test_upload_transcribe_edit_export(monkeypatch):
    r = upload(monkeypatch)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert client.get(f"/api/recordings/{rid}/status").json()["status"] == "ready"
    t = client.get(f"/api/recordings/{rid}/transcript").json()
    words = t["words"]
    assert [w["text"] for w in words] == ["გამარჯობა", "მეგობარო"]
    assert words[1]["start_ms"] == 550 and words[1]["end_ms"] == 550  # null end -> zero length
    assert t["speakers"][0]["display_name"] == "Speaker 1"
    tid = t["transcript"]["id"]

    r = client.patch(f"/api/transcripts/{tid}/words", json={"operations": [{"op": "replace", "word_id": words[0]["id"], "text": "სალამი"}]})
    assert r.status_code == 200, r.text
    t2 = client.get(f"/api/recordings/{rid}/transcript").json()
    assert t2["words"][0]["text"] == "სალამი" and t2["words"][0]["start_ms"] == 100

    srt = client.get(f"/api/transcripts/{tid}/export?format=srt")
    assert srt.content.startswith("﻿".encode()) and "სალამი" in srt.content.decode("utf-8-sig")

    lst = client.get("/api/recordings", params={"search": "სალამი"}).json()
    assert lst["total"] == 1

    # duplicate detection
    r = upload(monkeypatch)
    assert r.status_code == 200 and r.json()["duplicate_of"] == rid

    # audio range request
    a = client.get(f"/api/recordings/{rid}/audio", headers={"Range": "bytes=0-9"})
    assert a.status_code == 206 and len(a.content) == 10


def test_bad_type_and_content(monkeypatch):
    r = upload(monkeypatch, name="x.txt")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_type"
    r = upload(monkeypatch, name="x.wav", body=b"not really audio at all")
    assert r.status_code == 415


def test_provider_error_marks_failed(monkeypatch):
    def boom(*a):
        raise stt_elevenlabs.STTError("bad_api_key", "ElevenLabs API key missing or wrong (check backend/.env).")
    monkeypatch.setattr(stt_elevenlabs, "call_scribe", boom)
    r = client.post("/api/recordings", files={"file": ("a.wav", io.BytesIO(wav_bytes(0.5)), "audio/wav")})
    rid = r.json()["id"]
    st = client.get(f"/api/recordings/{rid}/status").json()
    assert st["status"] == "failed" and "API key" in st["error_message"]


def test_errors_shape():
    r = client.get("/api/recordings/nope")
    assert r.status_code == 404 and r.json() == {"error": {"code": "not_found", "message": "Recording not found"}}


def test_noise_setting_default_save_and_reject():
    assert client.get("/api/answerer/noise").json() == {"mode": "auto", "krisp": True}
    r = client.put("/api/answerer/noise", json={"mode": "on", "krisp": False})
    assert r.status_code == 200 and r.json() == {"mode": "on", "krisp": False}
    assert client.get("/api/answerer/noise").json() == {"mode": "on", "krisp": False}
    assert client.put("/api/answerer/noise", json={"mode": "loud"}).status_code in (400, 422)
    # the business profile is a separate setting: saving it keeps the noise filter
    client.put("/api/answerer/profile", json={"business": "x", "greeting": "", "closing": ""})
    assert client.get("/api/answerer/noise").json()["mode"] == "on"
