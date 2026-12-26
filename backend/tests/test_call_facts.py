"""The color of each value, and the people list."""
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.models import CallNote
from app.services import call_verify
from app.services.call_facts import facts, people, worst

SAT = datetime(2026, 12, 26, 10, 45)


def _ear(agree, listens, **more):
    return {"agree": agree, "listens": listens, "percent": round(100 * agree / listens) if listens else None, **more}


def _call(cid=1, name="ნინო", number="599102030", wants="კონსულტაცია", when="ორშაბათს 13:00", fields=None, checked=None, **kw):
    if fields is None:
        fields = {k: _ear(3, 3) for k in ("name", "number", "wants", "time")}
    note = {"client_name": name, "callback_number": number, "wants": wants, "wanted_time": when,
            "verify": {"status": "done", "fields": fields, "checked": checked or {}}}
    return CallNote(**{"id": cid, "status": "done", "started_at": SAT, "note": note, "numbers": [], **kw})


def _levels(c, busy=False):
    f = facts(c, busy)
    return {k: f[k]["level"] for k in ("name", "wants", "day", "time", "number")}


def test_all_listens_agree_is_green():
    c = _call()
    assert set(_levels(c).values()) == {"green"} and worst(facts(c)) == "green"
    f = facts(c)
    assert f["day"]["value"] == "2026-12-28" and f["time"]["value"] == "13:00"


def test_yellow_when_listens_differ_or_could_not_check():
    got = _levels(_call(fields={"name": _ear(2, 3), "wants": _ear(1, 1), "time": {"error": "busy"}}))
    assert got == {"name": "yellow", "wants": "yellow", "day": "yellow", "time": "yellow", "number": "yellow"}


def test_red_when_missing_or_nobody_heard_it():
    got = _levels(_call(name="", when="ორშაბათს", fields={"name": _ear(0, 3), "wants": _ear(0, 3), "time": _ear(3, 3), "number": _ear(3, 3)}))
    assert got == {"name": "red", "wants": "red", "day": "green", "time": "red", "number": "green"}


def test_words_that_are_no_date_are_yellow_with_the_words():
    f = facts(_call(when="როცა გექნებათ დრო"))
    assert f["day"] == {"value": "", "level": "yellow"} and f["when_text"] == "როცა გექნებათ დრო"
    f = facts(_call(when="როცა გექნებათ დრო", checked={"time": {"value": "როცა გექნებათ დრო"}}))
    assert f["day"]["level"] == "green" and f["time"]["level"] == "red"
    assert facts(_call(when="როცა გექნებათ დრო", fields={"time": _ear(0, 3)}))["day"]["level"] == "red"


def test_the_day_can_be_sure_and_the_hour_not():
    heard = [{"value": "ორშაბათს პირველზე", "agrees": True}, {"value": "ორშაბათი 1 საათი", "agrees": True}, {"value": "ორშაბათი", "agrees": False}]
    got = _levels(_call(when="ორშაბათს პირველ საათზე", fields={"time": _ear(2, 3, heard=heard)}))
    assert got["day"] == "green" and got["time"] == "yellow"
    heard[0] = {"value": "პირველზე", "heard": "ორშაბათს. პირველზე მოვალ.", "agrees": False}  # the day is in its words
    assert _levels(_call(when="ორშაბათს პირველ საათზე", fields={"time": _ear(1, 3, heard=heard)}))["day"] == "green"
    heard = [{"value": "ორშაბათს 14:00", "agrees": False}, {"by": "x", "error": "busy"}, {"value": "სამშაბათს 14:00", "agrees": False}]
    got = _levels(_call(when="ორშაბათს პირველ საათზე", fields={"time": _ear(0, 2, heard=heard)}))
    assert got["day"] == "yellow" and got["time"] == "red"
    got = _levels(_call(when="ორშაბათს პირველ საათზე", fields={"time": _ear(0, 2, heard=heard)}, checked={"time": {"value": "x"}}))
    assert got["day"] == got["time"] == "green"  # a person confirmed it


def test_a_value_found_only_by_searching_the_call_is_yellow():
    found = _ear(2, 2, searched=True, corrected_from="")
    assert _levels(_call(fields={"name": found}))["name"] == "yellow"
    assert _levels(_call(fields={"name": _ear(2, 2, searched=True)}))["name"] == "green"  # the note had it, no moment
    assert _levels(_call(fields={"number": _ear(3, 3, corrected_from="")}))["number"] == "green"  # its moment was known


def test_short_number_is_never_green():
    assert _levels(_call(number="59938082"))["number"] == "yellow"


def test_a_person_confirming_makes_it_green():
    assert _levels(_call(fields={}, checked={"name": {"value": "ნინო"}}))["name"] == "green"


def test_checking_until_a_field_is_done():
    got = _levels(_call(fields={"name": _ear(3, 3)}), busy=True)
    assert got["name"] == "green" and got["number"] == got["day"] == "checking"


def test_caller_id_and_ear_number_fill_in():
    assert facts(_call(number="", fields={}, caller_number="+995599123456"))["number"] == {"value": "995599123456", "level": "green"}
    assert facts(_call(number="", fields={}, caller_number="Web test"))["number"] == {"value": "", "level": "red"}
    c = _call(number="", fields={}, numbers=[{"key": "a", "ai_check": {"value": "599102030", "agree": 3, "listens": 3}}])
    assert facts(c)["number"] == {"value": "599102030", "level": "green"}


def test_people_are_joined_by_number_and_name():
    calls = [
        _call(6, name="", number="599102030", when=""),  # no name: the same number's person
        _call(5, when="", number="+995 599 10 20 30"),
        _call(4, when="სამშაბათს 12:00"),
        _call(3),
        _call(2, name="გიორგი"),  # another person on the same phone
        _call(1, name="", number="", when=""),  # nobody
    ]
    got = people([(c, facts(c)) for c in calls])
    assert [(p["call_id"], p["calls"]) for p in got] == [(4, [6, 5, 4, 3]), (2, [2])]
    assert got[0]["facts"]["day"]["value"] == "2026-12-29"  # the newest time asked for


def test_same_name_without_number_stays_apart():
    calls = [_call(2, number=""), _call(1, number="")]
    assert len(people([(c, facts(c)) for c in calls])) == 2


def test_missing_values_are_listened_for_everywhere():
    turns = [{"role": "ai", "start": 0.0}, {"role": "client", "start": 3.0, "end": 5.0}, {"role": "client", "start": 9.0, "ignored": True},
             {"role": "client", "start": 20.0, "end": 130.0}, {"role": "client", "start": 140.0, "end": 150.0}]
    got = call_verify.fields_to_check({"client_name": "ნინო", "moments": {"name": [3.1]}}, [], turns)
    assert got == {"name": ("ნინო", [3.1]), "number": ("", []), "wants": ("", []), "time": ("", [])}
    assert call_verify.fields_to_check({}, [], turns) == {}  # the note failed: nowhere to write them
    assert call_verify.fields_to_check({"client_name": "ნინო"}, [], [{"role": "client", "text": "x"}]) == {}  # no times known
    assert [a for a, _ in call_verify.everything_said(turns)] == [2.6, 8.6, 19.6, 139.6]  # the left-out line too


def _verified(monkeypatch, db, heard):
    """Runs the real check of a saved call; heard: what each Gemini model hears, per field asked for."""
    import asyncio
    from app.routers import calls
    from app.services import ai_llm

    asked = []
    monkeypatch.setattr(ai_llm, "list_models", lambda: [{"id": "gemini-a-flash", "provider": "gemini"}, {"id": "gemini-b-flash", "provider": "gemini"}])
    monkeypatch.setattr(call_verify, "cut_clip", lambda audio, spans: b"wav")
    monkeypatch.setattr(call_verify, "scribe_text", lambda wav: asked.append("scribe") or "")

    def listen(model, system, prompt, schema, wav, timeout=None):
        asked.append(model)
        return {"heard": "...", **{f: heard.get(f, ("", ""))["-b-" in model] for f in schema["required"] if f != "heard"}}

    monkeypatch.setattr(ai_llm, "gemini_listen_json", listen)
    audio = calls.get_settings().storage_path / "call-9.ogg"
    audio.parent.mkdir(parents=True, exist_ok=True)
    audio.write_bytes(b"x")
    turns = [{"role": "client", "text": "გამარჯობა", "start": 1.0, "end": 3.0}]
    db.add(CallNote(id=9, status="done", started_at=SAT, transcript=turns, audio_path="call-9.ogg", caller_number="Web test",
                    note={"summary": "", "wants": "", "key_points": []}))
    db.commit()
    asyncio.run(calls._verify(9))
    return TestClient(app).get("/api/calls/9").json()["call"], asked


def test_a_missing_value_two_models_hear_is_written_but_yellow(monkeypatch, db):
    c, asked = _verified(monkeypatch, db, {"name": ("ნინო", "ნინო."), "number": ("599102030", "599 10 20 30"), "time": ("ხვალ", "ზეგ")})
    assert c["note"]["client_name"] == "ნინო" and c["facts"]["name"] == {"value": "ნინო", "level": "yellow"}
    assert c["facts"]["number"] == {"value": "599102030", "level": "yellow"}
    assert c["facts"]["day"] == {"value": "", "level": "red"} and c["facts"]["wants"]["level"] == "red"  # they did not agree / nothing
    assert "spans" not in c["note"]["verify"]["fields"]["name"]  # no moment to play
    assert sorted(asked) == ["gemini-a-flash", "gemini-b-flash"]  # one question each, and no second transcription


def test_the_same_time_in_other_words_counts_as_the_same(monkeypatch, db):
    c, _ = _verified(monkeypatch, db, {"time": ("ორშაბათს პირველზე", "ორშაბათს 13:00")})
    assert c["facts"]["day"] == {"value": "2026-12-28", "level": "yellow"} and c["facts"]["time"] == {"value": "13:00", "level": "yellow"}
    assert c["facts"]["name"]["level"] == "red"


def test_a_failed_search_is_not_an_answer(monkeypatch, db):
    from app.services import ai_llm

    def busy(*a, **k):
        raise ai_llm.AIError("provider_error", "Gemini is unavailable (503).")

    _verified(monkeypatch, db, {})
    monkeypatch.setattr(ai_llm, "gemini_listen_json", busy)
    r = call_verify.search_fields({"name": "ნინო", "wants": ""}, b"wav", ["gemini-a-flash", "gemini-b-flash"], [])
    assert r["name"]["value"] == "ნინო" and r["name"]["percent"] is None and r["wants"]["listens"] == 0
    assert _levels(_call(fields={"name": r["name"]}))["name"] == "yellow"  # not checked: a person should listen


def test_people_api_and_typing_a_missing_value(db):
    db.add(_call(7, name=""))
    db.add(CallNote(id=8, status="failed", started_at=SAT, caller_number="+995599000000"))
    db.commit()
    tc = TestClient(app)
    items = tc.get("/api/people").json()["items"]
    assert {p["call_id"] for p in items} == {7, 8}
    c = tc.patch("/api/calls/7/fields/name", json={"value": "ნინო"}).json()["call"]
    assert c["facts"]["name"] == {"value": "ნინო", "level": "green"}
    c = tc.patch("/api/calls/7/fields/name", json={"value": None}).json()["call"]
    assert c["facts"]["name"]["value"] == ""
    c = tc.patch("/api/calls/8/fields/time", json={"value": "2026-12-30 09:15"}).json()["call"]
    assert c["facts"]["day"] == {"value": "2026-12-30", "level": "green"} and c["facts"]["time"]["value"] == "09:15"
