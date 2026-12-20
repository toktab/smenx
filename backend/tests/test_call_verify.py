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
