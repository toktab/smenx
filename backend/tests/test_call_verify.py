"""The check by ear after a call: which part of the recording is listened to, and how the percentage is counted."""
from app.services import call_verify as v

TURNS = [
    {"role": "ai", "text": "გამარჯობა", "start": 0.0, "end": 2.0},
    {"role": "client", "text": "თორნიკე", "start": 10.0, "end": 11.5},
    {"role": "client", "text": "ხუთი ცხრა ცხრა ...", "start": 30.0, "end": 36.0},
    {"role": "client", "text": "არა, 599 38 08 22", "start": 50.0, "end": 55.0},
]


def test_spans_take_whole_client_lines():
    assert v.clip_spans(TURNS, [10.2]) == [(9.6, 12.3)]
    assert v.clip_spans(TURNS, [31.0, 51.0]) == [(29.6, 36.8), (49.6, 55.8)]
    assert v.clip_spans(TURNS, []) == []


def test_number_judged_by_digits_last_number_counts():
    listens = [
        {"by": "Scribe", "heard": "599380822. არა. 599380822.", "value": ""},
        {"by": "a", "heard": "599 38 08 22", "value": "599 38 08 22"},
        {"by": "b", "heard": "599 38 18 22", "value": "599381822"},
    ]
    v.judge([], "number", "599380822", listens)
    assert [x["agrees"] for x in listens] == [True, True, False]
    r = v.score("number", listens)
    assert r["percent"] == 67 and "suggestion" not in r


def test_plain_match_needs_no_ai_and_failed_listen_not_counted():
    listens = [
        {"by": "Scribe", "heard": "თორნიკე.", "value": "თორნიკე"},
        {"by": "a", "heard": "თორნიკე", "value": "თორნიკე"},
        {"by": "b", "error": "busy"},
    ]
    v.judge([], "name", "თორნიკე", listens)
    assert v.score("name", listens)["percent"] == 100


def test_two_listens_agreeing_on_another_value_is_a_suggestion():
    listens = [
        {"by": "Scribe", "value": "ნინო", "agrees": False},
        {"by": "a", "value": "ნინო", "agrees": False},
        {"by": "b", "value": "თორნიკე", "agrees": True},
    ]
    r = v.score("name", listens)
    assert r["percent"] == 33 and r["suggestion"] == "ნინო"


def test_fields_to_check_uses_note_moments_and_agent_numbers():
    note = {"client_name": "თორნიკე", "callback_number": "599380822 (unclear)", "wants": "", "wanted_time": "ორშაბათს",
            "moments": {"name": [10.2], "number": [31.0], "time": []}}
    got = v.fields_to_check(note, [{"kind": "phone", "start": 50.5}])
    assert got == {"name": ("თორნიკე", [10.2]), "number": ("599380822", [31.0, 50.5])}


def test_person_confirms_or_corrects_a_field(client=None):
    from fastapi.testclient import TestClient
    from app.db import SessionLocal
    from app.main import app
    from app.models import CallNote

    with SessionLocal() as db:
        c = CallNote(caller_number="test-verify", status="done",
                     note={"client_name": "ნინო", "callback_number": "59938022", "verify": {"status": "done", "fields": {}}})
        db.add(c)
        db.commit()
        cid = c.id
    try:
        tc = TestClient(app)
        r = tc.patch(f"/api/calls/{cid}/fields/name", json={"value": "თორნიკე"}).json()["call"]["note"]
        assert r["client_name"] == "თორნიკე" and r["verify"]["checked"]["name"]["original"] == "ნინო"
        r = tc.patch(f"/api/calls/{cid}/fields/name", json={"value": "თორნიკე ბ."}).json()["call"]["note"]
        assert r["verify"]["checked"]["name"]["original"] == "ნინო"
        r = tc.patch(f"/api/calls/{cid}/fields/number", json={"value": "599 38 08 22"}).json()["call"]["note"]
        assert r["callback_number"] == "599 38 08 22"
        r = tc.patch(f"/api/calls/{cid}/fields/name", json={"value": None}).json()["call"]["note"]
        assert r["client_name"] == "ნინო" and "name" not in r["verify"]["checked"]
        assert tc.patch(f"/api/calls/{cid}/fields/other", json={"value": "x"}).status_code == 404
    finally:
        with SessionLocal() as db:
            db.delete(db.get(CallNote, cid))
            db.commit()


def test_all_listens_heard_another_value_corrects_it():
    listens = [{"by": "Scribe", "value": "599380822"}, {"by": "a", "value": "599 38 08 22"}, {"by": "b", "value": "599380822"}]
    v.judge([], "number", "59938022", listens)
    r = v.correct_by_ear({"field": "number", "value": "59938022", **v.score("number", listens), "heard": listens})
    assert r["value"] == "599380822" and r["corrected_from"] == "59938022" and r["percent"] == 100
    assert all(x["agrees"] for x in r["heard"])


def test_number_range_of_the_agent_is_inside_the_clip():
    turns = [{"role": "client", "text": "599", "start": 41.16, "end": 41.48}]
    assert v.clip_spans(turns, [41.05], [(41.05, 45.13)]) == [(40.65, 45.93)]


def test_number_is_checked_even_when_the_note_failed(monkeypatch):
    from fastapi.testclient import TestClient
    from app.db import SessionLocal
    from app.main import app
    from app.models import CallNote
    from app.services import ai_llm

    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-a-flash", "provider": "gemini"}, {"id": "gemini-b-flash", "provider": "gemini"}])

    def busy(*a):
        raise ai_llm.AIError("provider_error", "Gemini is unavailable (503).")

    monkeypatch.setattr(ai_llm, "summarize_call", busy)
    monkeypatch.setattr(v, "cut_clip", lambda audio, spans: b"wav")
    monkeypatch.setattr(v, "scribe_text", lambda wav: "599 38 08 22")
    monkeypatch.setattr(v, "gemini_listen", lambda m, wav, what: {"heard": "", "value": "599380822" if "a" in m[7:8] else "599380824"})
    with SessionLocal() as db:
        c = CallNote(status="failed", transcript=TURNS, audio_path="x.ogg",
                     numbers=[{"key": "u1", "kind": "phone", "start": 29.0, "end": 29.0, "digits": 0},
                              {"key": "m2", "kind": "phone", "start": 30.0, "end": 36.0, "digits": 8, "heard": "599 38 0 22"}])
        db.add(c)
        db.commit()
        cid = c.id
    from app.config import get_settings
    (get_settings().storage_path / "x.ogg").write_bytes(b"OggS")
    tc = TestClient(app)
    tc.post(f"/api/calls/{cid}/summarize", json={})
    c = tc.get(f"/api/calls/{cid}").json()["call"]
    assert c["status"] == "failed" and c["note"] is None
    assert c["numbers"][1]["ai_check"] == {"value": "599380822", "agree": 2, "listens": 3} and "ai_check" not in c["numbers"][0]
    assert c["callback_digits"] == "599380822"
