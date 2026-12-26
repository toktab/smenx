from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_llm

client = TestClient(app)

CALL = {
    "caller_number": "+995599123456",
    "dialed_number": "+995706000000",
    "started_at": "2026-12-16T10:00:00+04:00",
    "ended_at": "2026-12-16T10:02:30+04:00",
    "transcript": [
        {"role": "ai", "text": "გამარჯობა, რით შემიძლია დაგეხმაროთ?"},
        {"role": "client", "text": "ხვალ 3 საათზე ჩაწერა მინდა, ნინო ვარ."},
    ],
}


def _fake_models(monkeypatch, note=None, fail=False):
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-x-flash", "provider": "gemini"}])

    def fake_summarize(model, turns, caller, started, lang):
        assert model == "gemini-x-flash"
        assert turns[1]["role"] == "client"
        if fail:
            raise ai_llm.AIError("quota", "Rate limited", 429)
        return note or {"summary": "ნინოს ხვალ 15:00-ზე ჩაწერა უნდა", "category": "appointment", "client_name": "ნინო",
                        "wanted_time": "ხვალ 15:00", "sentiment": "neutral", "follow_up": True, "key_points": ["ჩაწერა"]}

    monkeypatch.setattr(ai_llm, "summarize_call", fake_summarize)


def test_call_is_saved_and_noted(monkeypatch):
    _fake_models(monkeypatch)
    r = client.post("/api/calls", json=CALL)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done"
    assert c["duration_s"] == 150
    assert c["note"]["client_name"] == "ნინო"
    assert c["note_model"] == "gemini-x-flash"
    assert len(c["transcript"]) == 2
    lst = client.get("/api/calls").json()
    assert lst["total"] == 1 and lst["unread"] == 1 and "transcript" not in lst["items"][0]
    client.patch(f"/api/calls/{cid}", json={"is_read": True})
    assert client.get("/api/calls").json()["unread"] == 0


def test_failed_note_can_be_retried(monkeypatch):
    _fake_models(monkeypatch, fail=True)
    cid = client.post("/api/calls", json=CALL).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "failed" and "Rate limited" in c["error_message"]
    _fake_models(monkeypatch)
    r = client.post(f"/api/calls/{cid}/summarize", json={}).json()["call"]
    assert r["status"] == "pending" and r["error_message"] is None  # answers at once, works in the background
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done"


def test_busy_model_another_one_writes_the_note(monkeypatch):
    models = [{"id": i, "provider": p} for i, p in (("gemini-x-flash", "gemini"), ("gemini-y-flash", "gemini"), ("groq:g", "groq"))]
    monkeypatch.setattr(ai_llm, "list_models", lambda: models)
    tried = []

    def busy(model, *a):
        tried.append(model)
        if len(tried) < 5:
            raise ai_llm.AIError("provider_error", "Gemini is unavailable (503).")
        return {"summary": "s", "category": "other", "sentiment": "neutral", "follow_up": False, "key_points": []}

    monkeypatch.setattr(ai_llm, "summarize_call", busy)
    cid = client.post("/api/calls", json=CALL).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert tried == ["gemini-x-flash", "gemini-y-flash", "groq:g", "gemini-x-flash", "gemini-y-flash"]  # round 2
    assert c["status"] == "done" and c["note_model"] == "gemini-y-flash"


def test_writing_the_note_again_keeps_what_a_person_checked(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json=CALL).json()["id"]
    client.patch(f"/api/calls/{cid}/fields/name", json={"value": "ნინო ბ."})
    client.post(f"/api/calls/{cid}/summarize", json={})
    note = client.get(f"/api/calls/{cid}").json()["call"]["note"]
    assert note["client_name"] == "ნინო ბ." and note["verify"]["checked"]["name"]["value"] == "ნინო ბ."


def test_call_without_client_speech_needs_no_ai(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: (_ for _ in ()).throw(AssertionError("AI must not be called")))
    cid = client.post("/api/calls", json={**CALL, "transcript": [{"role": "ai", "text": "გამარჯობა"}]}).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done" and c["note"]["empty"] is True


def test_token_is_checked_when_set(monkeypatch):
    from app.config import get_settings
    _fake_models(monkeypatch)
    monkeypatch.setattr(get_settings(), "phone_agent_token", "s3cret")
    assert client.post("/api/calls", json=CALL).status_code == 401
    assert client.post("/api/calls", json=CALL, headers={"X-Agent-Token": "s3cret"}).status_code == 200


def test_delete_call(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json=CALL).json()["id"]
    assert client.delete(f"/api/calls/{cid}").status_code == 200
    assert client.get(f"/api/calls/{cid}").status_code == 404


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def test_live_call_updates_then_finishes(monkeypatch):
    _fake_models(monkeypatch)
    live = {**CALL, "ended_at": _now(), "live": True, "transcript": [{"role": "ai", "text": "გამარჯობა", "start": 0.5, "end": 2.0}]}
    r = client.post("/api/calls", json=live)
    assert r.json()["status"] == "live"
    cid = r.json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "live" and c["note"] is None and c["transcript"][0]["start"] == 0.5
    # the agent keeps updating while the call goes on
    r = client.put(f"/api/calls/{cid}", json={**CALL, "ended_at": _now(), "live": True, "transcript": CALL["transcript"] + [{"role": "ai", "text": "კარგი", "partial": True}]})
    assert r.status_code == 200
    assert client.get(f"/api/calls/{cid}").json()["call"]["transcript"][-1]["partial"] is True
    # the call ends: the note is written
    client.put(f"/api/calls/{cid}", json=CALL)
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done" and c["note"]["client_name"] == "ნინო"


def test_call_audio_upload_and_play(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json={**CALL, "live": True}).json()["id"]
    assert client.get(f"/api/calls/{cid}/audio").status_code == 404
    assert client.put(f"/api/calls/{cid}/audio", content=b"OggS" + b"1" * 100).json()["bytes"] == 104
    assert client.put(f"/api/calls/{cid}/audio", content=b"OggS" + b"2" * 200).json()["bytes"] == 204  # newer replaces
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["has_audio"] and c["audio_bytes"] == 204
    r = client.get(f"/api/calls/{cid}/audio", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.content == b"OggS"
    client.delete(f"/api/calls/{cid}")
    from app.config import get_settings
    assert not (get_settings().storage_path / f"call-{cid}.ogg").exists()


def test_stale_live_call_is_finished(monkeypatch):
    _fake_models(monkeypatch)
    old = {**CALL, "live": True, "started_at": "2026-01-01T10:00:00+00:00", "ended_at": "2026-01-01T10:01:00+00:00"}
    cid = client.post("/api/calls", json=old).json()["id"]
    fresh = client.post("/api/calls", json={**old, "ended_at": _now()}).json()["id"]
    client.get("/api/calls")
    assert client.get(f"/api/calls/{cid}").json()["call"]["status"] == "done"
    assert client.get(f"/api/calls/{fresh}").json()["call"]["status"] == "live"


def test_fixed_words_keep_what_was_heard(monkeypatch):
    _fake_models(monkeypatch)
    turns = [CALL["transcript"][0], {"role": "client", "text": "კბილი მტკივა", "heard": "ყელი მტკივა"}]
    cid = client.post("/api/calls", json={**CALL, "transcript": turns}).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["transcript"][1] == {"role": "client", "text": "კბილი მტკივა", "heard": "ყელი მტკივა"}
    assert "heard" not in c["transcript"][0]



def test_ignored_noise_is_kept_but_left_out_of_the_note(monkeypatch):
    seen = {}
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-x-flash", "provider": "gemini"}])

    def fake_summarize(model, turns, caller, started, lang):
        seen["turns"] = turns
        return {"summary": "ჩაწერა", "category": "appointment", "sentiment": "neutral", "follow_up": True, "key_points": []}

    monkeypatch.setattr(ai_llm, "summarize_call", fake_summarize)
    noise = {"role": "client", "text": "ტელევიზორი ჩართე", "ignored": True, "ignore_reason": "side talk", "start": 4.0}
    cid = client.post("/api/calls", json={**CALL, "transcript": [*CALL["transcript"], noise]}).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["transcript"][2] == {**noise}
    assert "ignored" not in c["transcript"][1]
    assert [t["text"] for t in seen["turns"]] == [t["text"] for t in CALL["transcript"]]


def test_call_with_only_noise_needs_no_ai(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: (_ for _ in ()).throw(AssertionError("AI must not be called")))
    turns = [CALL["transcript"][0], {"role": "client", "text": "ტელევიზორი ჩართე", "ignored": True}]
    cid = client.post("/api/calls", json={**CALL, "transcript": turns}).json()["id"]
    assert client.get(f"/api/calls/{cid}").json()["call"]["note"]["empty"] is True

MOMENT = {"key": "m12", "kind": "phone", "start": 11.0, "end": 14.0, "heard": "599 37 10 1", "heard_text": "ხუთი ცხრა ცხრა ოცდაჩვიდმეტი ათი ერთი",
          "digits": 8, "expected": 9, "status": "incomplete", "confidence": 0.41, "low_confidence": True, "timing": "words"}


def test_number_moments_are_saved_and_can_be_checked(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json={**CALL, "live": True, "ended_at": _now(), "numbers": [MOMENT]}).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["numbers"][0]["heard"] == "599 37 10 1" and c["numbers"][0]["status"] == "incomplete"
    assert client.get("/api/calls").json()["items"][0]["numbers_open"] == 1
    # a person listens and types the right number
    r = client.patch(f"/api/calls/{cid}/numbers/m12", json={"verified": "599-37-10-12"})
    assert r.status_code == 200, r.text
    n = r.json()["call"]["numbers"][0]
    assert n["verified"] == "599 37 10 12" and n["verified_at"]
    assert client.get("/api/calls").json()["items"][0]["numbers_open"] == 0
    # the agent keeps sending updates: the person's check stays
    client.put(f"/api/calls/{cid}", json={**CALL, "numbers": [{**MOMENT, "end": 14.5}]})
    n = client.get(f"/api/calls/{cid}").json()["call"]["numbers"][0]
    assert n["verified"] == "599 37 10 12" and n["end"] == 14.5
    # taking the check back
    n = client.patch(f"/api/calls/{cid}/numbers/m12", json={"verified": None}).json()["call"]["numbers"][0]
    assert "verified" not in n


def test_checked_moment_is_kept_when_agent_drops_it(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json={**CALL, "live": True, "ended_at": _now(), "numbers": [MOMENT, {**MOMENT, "key": "u3", "start": 2.0, "status": "unclear", "heard": ""}]}).json()["id"]
    client.patch(f"/api/calls/{cid}/numbers/u3", json={"verified": "555 12 34 56"})
    client.put(f"/api/calls/{cid}", json={**CALL, "live": True, "ended_at": _now(), "numbers": [MOMENT]})
    keys = [n["key"] for n in client.get(f"/api/calls/{cid}").json()["call"]["numbers"]]
    assert keys == ["u3", "m12"]


def test_update_without_numbers_keeps_them(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json={**CALL, "live": True, "ended_at": _now(), "numbers": [MOMENT]}).json()["id"]
    client.put(f"/api/calls/{cid}", json=CALL)  # an older agent sends no "numbers"
    assert len(client.get(f"/api/calls/{cid}").json()["call"]["numbers"]) == 1


def test_bad_checked_number_is_refused(monkeypatch):
    _fake_models(monkeypatch)
    cid = client.post("/api/calls", json={**CALL, "numbers": [MOMENT]}).json()["id"]
    assert client.patch(f"/api/calls/{cid}/numbers/m12", json={"verified": "five nine"}).status_code == 422
    assert client.patch(f"/api/calls/{cid}/numbers/nope", json={"verified": "599"}).status_code == 404
