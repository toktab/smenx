from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_llm, call_rescribe
from app.services.call_rescribe import client_words, merge_into_turns

client = TestClient(app)

TURNS = [
    {"role": "ai", "text": "გამარჯობა, რით შემიძლია დაგეხმაროთ?", "start": 0.0, "end": 6.0},
    {"role": "client", "text": "ყელი მტკივა და მინდა ჩაწერა", "start": 7.0, "end": 9.5},
    {"role": "ai", "text": "როგორ გქვიათ?", "start": 10.5, "end": 11.5},
    {"role": "client", "text": "ჩემი ნომერია 599 12 34 56", "start": 12.0, "end": 15.0},
]
WORDS = [  # Scribe, client channel
    {"text": "ალო", "start": 2.0, "end": 2.3}, {"text": "გისმენთ", "start": 2.4, "end": 2.9},  # over the greeting
    {"text": "კბილი", "start": 7.1, "end": 7.5}, {"text": "მტკივა", "start": 7.6, "end": 8.0},
    {"text": "და", "start": 8.1, "end": 8.2}, {"text": "მინდა", "start": 8.3, "end": 8.6},
    {"text": "ჩაწერა.", "start": 8.7, "end": 9.2},
    {"text": "ჩემი", "start": 12.1, "end": 12.4}, {"text": "ნომერია", "start": 12.5, "end": 13.0},
]


def test_scribe_words_replace_client_text_and_keep_live_text():
    turns, changed = merge_into_turns(TURNS, WORDS)
    client_turn = next(t for t in turns if t.get("text", "").startswith("კბილი"))
    assert client_turn["heard"] == "ყელი მტკივა და მინდა ჩაწერა" and client_turn["from_recording"]
    # a confirmed phone number is never rewritten
    assert any(t["text"] == "ჩემი ნომერია 599 12 34 56" and "heard" not in t for t in turns)
    # words said over the greeting become an ignored line, in time order
    extra = turns[1]
    assert extra["text"] == "ალო გისმენთ" and extra["ignored"] and extra["start"] == 2.0
    assert changed == 2 and [t["role"] for t in turns] == ["ai", "client", "client", "ai", "client"]


def test_same_words_in_other_case_change_nothing():
    turns = [{"role": "client", "text": "Გამარჯობა, კბილი", "start": 1.0, "end": 2.0}]
    words = [{"text": "გამარჯობა", "start": 1.0, "end": 1.4}, {"text": "კბილი", "start": 1.5, "end": 1.9}]
    out, changed = merge_into_turns(turns, words)
    assert changed == 0 and out[0]["text"] == "Გამარჯობა, კბილი"
    assert merge_into_turns(turns, []) == (turns, 0)


def test_scribe_answer_shapes():
    per_channel = {"transcripts": [
        {"channel_index": 1, "words": [{"text": "AI", "start": 0, "end": 1, "type": "word"}]},
        {"channel_index": 0, "words": [{"text": "კი", "start": 1, "end": 1.2, "type": "word"},
                                       {"text": " ", "start": 1.2, "end": 1.3, "type": "spacing"}]},
    ]}
    assert client_words(per_channel) == [{"text": "კი", "start": 1.0, "end": 1.2}]
    combined = {"words": [{"text": "AI", "start": 0, "end": 1, "channel_index": 1},
                          {"text": "არა", "start": 2, "end": 2.3, "channel_index": 0}]}
    assert [w["text"] for w in client_words(combined)] == ["არა"]


def test_finished_call_note_waits_for_recording(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-x-flash", "provider": "gemini"}])
    noted = []

    def fake_summarize(model, turns, caller, started, lang):
        noted.append([t["text"] for t in turns])
        return {"summary": "s", "category": "appointment", "sentiment": "neutral", "follow_up": True, "key_points": []}

    monkeypatch.setattr(ai_llm, "summarize_call", fake_summarize)
    monkeypatch.setattr(call_rescribe, "scribe_client_words", lambda path, mime_type="audio/ogg": WORDS)
    call = {"caller_number": "+995599123456", "started_at": "2026-12-16T10:00:00+04:00",
            "ended_at": "2026-12-16T10:00:20+04:00", "transcript": TURNS}
    cid = client.post("/api/calls", json={**call, "live": True}).json()["id"]
    client.put(f"/api/calls/{cid}/audio", content=b"OggS" + b"1" * 50)  # while live: nothing happens
    assert noted == []
    client.put(f"/api/calls/{cid}", json={**call, "audio_follows": True})  # the call ended, recording follows
    assert noted == []
    client.put(f"/api/calls/{cid}/audio", content=b"OggS" + b"2" * 50)
    assert len(noted) == 1 and "კბილი მტკივა და მინდა ჩაწერა." in noted[0]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done"
    fixed = next(t for t in c["transcript"] if t.get("from_recording") and not t.get("ignored"))
    assert fixed["heard"] == "ყელი მტკივა და მინდა ჩაწერა"


def test_scribe_failure_still_writes_the_note(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-x-flash", "provider": "gemini"}])
    monkeypatch.setattr(ai_llm, "summarize_call", lambda *a: {"summary": "s", "category": "other", "sentiment": "neutral",
                                                             "follow_up": False, "key_points": []})

    def boom(path, mime_type="audio/ogg"):
        raise call_rescribe.STTError("provider_unavailable", "busy")

    monkeypatch.setattr(call_rescribe, "scribe_client_words", boom)
    call = {"started_at": "2026-12-16T10:00:00+04:00", "ended_at": "2026-12-16T10:00:20+04:00", "transcript": TURNS}
    cid = client.post("/api/calls", json={**call, "audio_follows": True}).json()["id"]
    client.put(f"/api/calls/{cid}/audio", content=b"OggS" + b"3" * 50)
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "done" and c["transcript"][1]["text"] == "ყელი მტკივა და მინდა ჩაწერა"


def test_timing_is_kept_on_turns(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: [])
    call = {"live": True, "transcript": [{"role": "ai", "text": "კი", "timing": {"total": 1.42, "ai_first_word": 0.61}}]}
    cid = client.post("/api/calls", json=call).json()["id"]
    assert client.get(f"/api/calls/{cid}").json()["call"]["transcript"][0]["timing"]["total"] == 1.42


def test_number_said_in_pieces_is_one_line_and_not_ignored():
    """26 Dec web test: Scribe heard "5 9 9 ... 38 08 22", but the live line had a wrong time, so it was left out."""
    turns = [{"role": "ai", "text": "რომელ ნომერზე დაგიკავშირდეთ?", "start": 38.1, "end": 40.1},
             {"role": "client", "text": "ხუთი ცხრა ცხრა, ოცდათვრამეტი, ნულა 22.", "start": 48.85}]
    words = [{"text": "599", "start": 41.16, "end": 41.48}, {"text": "38", "start": 43.12, "end": 43.5},
             {"text": "08", "start": 43.6, "end": 44.0}, {"text": "22.", "start": 44.2, "end": 44.78}]
    numbers = [{"kind": "phone", "start": 39.25, "end": 39.25, "digits": 0}, {"kind": "phone", "start": 41.05, "end": 45.13, "digits": 8}]
    out, _ = merge_into_turns(turns, words, numbers)
    assert out[1]["text"] == "599 38 08 22." and "ignored" not in out[1]
    assert (out[1]["start"], out[1]["end"]) == (41.16, 44.78)
