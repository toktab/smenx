from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_llm
from app.services.call_moments import number_digits, said_moments

client = TestClient(app)


def test_number_words_become_digits():
    assert number_digits("ხუთი ცხრა 96, 1096") == ("59961096", "")
    assert number_digits("599 31 37 10") == ("599313710", "")
    assert number_digits("+995 599 31 37 10") == ("995599313710", "")
    assert number_digits("599313710 (not confirmed)") == ("599313710", "not confirmed")
    assert number_digits(None) == ("", "")


TURNS = [
    {"role": "ai", "text": "რა გქვიათ?", "start": 0.0, "end": 1.0},
    {"role": "client", "text": "ნინო ვარ, ხვალ სამ საათზე მინდა ჩაწერა", "start": 2.0, "end": 6.0},
    {"role": "client", "text": "ხუთი ცხრა ცხრა ოცდაათი", "start": 10.0, "end": 12.0},
    {"role": "client", "text": "კიდევ ერთხელ: ხუთი ცხრა ცხრა ოცდაათი", "start": 20.0},
]


def test_said_moments_point_into_the_recording():
    m = said_moments(TURNS, {
        "name": [{"line": 1, "words": "ნინო ვარ"}],
        "time": [{"line": 1, "words": "ხვალ სამ საათზე"}],
        "number": [{"line": 2, "words": "ხუთი ცხრა"}, {"line": 3, "words": "ხუთი ცხრა ცხრა ოცდაათი"}],
        "wants": [{"line": 0, "words": "რა"}, {"line": 99}],  # AI lines and lines out of range are left out
    })
    assert m["name"] == [2.0]
    assert 2.0 < m["time"][0] < 4.0  # inside the turn, where "ხვალ" starts
    assert m["number"] == [10.0, 20.0]  # turn 3 has no end time: its start
    assert m["wants"] == []
    assert said_moments(TURNS, None) == {"name": [], "number": [], "wants": [], "time": []}


def test_call_out_has_clean_callback_digits(monkeypatch):
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-x-flash", "provider": "gemini"}])
    monkeypatch.setattr(ai_llm, "summarize_call", lambda *a: {
        "summary": "s", "category": "callback", "callback_number": "ხუთი ცხრა ცხრა 31 37 10", "sentiment": "neutral",
        "follow_up": False, "key_points": [], "moments": {"name": [], "number": [3.5], "wants": [], "time": []}})
    cid = client.post("/api/calls", json={"transcript": [{"role": "client", "text": "ხუთი ცხრა ცხრა 31 37 10", "start": 3.5}]}).json()["id"]
    c = client.get(f"/api/calls/{cid}").json()["call"]
    assert c["callback_digits"] == "599313710"
    assert c["note"]["moments"]["number"] == [3.5]
