"""Markers for the moments a caller says a phone number (number_moments.py)."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from number_moments import NumberMoments, Word, heard_digits  # noqa: E402

T0 = 1000.0  # the recording started here (wall clock)


def words(*items):
    """('ხუთი', 3.0, 3.4[, conf]) with times from the recording start -> Word with wall times."""
    return [Word(t, T0 + s, T0 + e, c[0] if c else 0.95) for t, s, e, *c in items]


def test_full_number_is_one_marker_with_exact_times():
    nm = NumberMoments()
    nm.ai_said("თქვენი ტელეფონის ნომერი მითხარით, თუ შეიძლება.")
    nm.add_words(words(("ჩემი", 10.0, 10.3), ("ნომერია", 10.3, 10.8), ("ხუთი", 11.0, 11.3), ("ცხრა", 11.4, 11.7),
                       ("ცხრა", 11.8, 12.1), ("ოცდაჩვიდმეტი", 12.3, 13.0), ("ათი", 13.1, 13.4), ("თორმეტი.", 13.5, 14.0)))
    [m] = nm.moments(T0)
    assert m["heard"] == "599 37 10 12"
    assert (m["start"], m["end"]) == (11.0, 14.0)
    assert m["status"] == "ok" and m["digits"] == 9 and m["expected"] == 9
    assert m["timing"] == "words" and m["confidence"] == 0.95 and not m["low_confidence"]


def test_number_said_in_two_breaths_is_one_marker():
    nm = NumberMoments()
    nm.add_words(words(("ხუთი", 5.0, 5.3), ("ხუთი", 5.4, 5.7), ("ხუთი", 5.8, 6.1)))
    nm.add_words(words(("ოცდაჩვიდმეტი", 8.0, 8.7), ("და", 8.8, 8.9), ("ათი", 9.0, 9.3), ("თორმეტი", 9.4, 9.9)))
    [m] = nm.moments(T0)
    assert m["heard"].replace(" ", "") == "555371012"
    assert (m["start"], m["end"]) == (5.0, 9.9) and m["status"] == "ok"


def test_half_number_is_kept_as_incomplete():
    nm = NumberMoments()
    nm.add_words(words(("ხუთი", 5.0, 5.3), ("ცხრა", 5.4, 5.7), ("ცხრა", 5.8, 6.1), ("ოცდაათი", 6.2, 6.8, 0.4)))
    [m] = nm.moments(T0)
    assert m["status"] == "incomplete" and m["digits"] == 5 and m["expected"] == 9
    assert m["low_confidence"] is True and m["confidence"] == 0.4  # the least sure word counts


def test_long_pause_splits_two_numbers():
    nm = NumberMoments()
    nm.add_words(words(("ხუთი", 1.0, 1.3), ("ცხრა", 1.4, 1.7), ("ცხრა", 1.8, 2.1)))
    nm.add_words(words(("ხუთი", 9.0, 9.3), ("ხუთი", 9.4, 9.7), ("ხუთი", 9.8, 10.0)))
    assert len(nm.moments(T0)) == 2


def test_prices_and_times_are_not_phone_numbers():
    nm = NumberMoments()
    nm.add_words(words(("ხვალ", 1.0, 1.3), ("სამ", 1.4, 1.6), ("საათზე", 1.6, 2.0), ("ასი", 2.5, 2.8), ("ლარი", 2.8, 3.1)))
    nm.add_words(words(("თვრამეტი", 4.0, 4.5), ("ოცდაათზე", 4.6, 5.2)))
    assert nm.moments(T0) == []


def test_answer_to_a_number_question_is_marked_even_if_not_understood():
    nm = NumberMoments()
    nm.ai_said("რა ნომერზე დაგირეკოთ?")
    nm.add_words(words(("ხუფი", 3.0, 3.3, 0.3), ("ცხვარი", 3.4, 3.9, 0.2), ("ოდა", 4.0, 4.3, 0.4)))
    [m] = nm.moments(T0)
    assert m["status"] == "unclear" and m["heard"] == "" and m["key"].startswith("u")
    assert (m["start"], m["end"]) == (3.0, 4.3) and m["low_confidence"]


def test_yes_to_caller_id_question_is_not_a_marker():
    nm = NumberMoments()
    nm.ai_said("ამ ნომერზე დაგირეკოთ?")
    nm.add_words(words(("კი,", 2.0, 2.2), ("ამ", 2.3, 2.4), ("ნომერზე", 2.4, 2.9)))
    assert nm.moments(T0) == []


def test_keys_stay_the_same_while_the_call_goes_on():
    nm = NumberMoments()
    nm.add_words(words(("ხუთი", 5.0, 5.3), ("ცხრა", 5.4, 5.7), ("ცხრა", 5.8, 6.1)))
    k1 = nm.moments(T0)[0]["key"]
    nm.add_words(words(("ოცდაჩვიდმეტი", 7.0, 7.6), ("ათი", 7.7, 8.0), ("თორმეტი", 8.1, 8.5)))
    [m] = nm.moments(T0)
    assert m["key"] == k1 and m["status"] == "ok"


def _event(text, words=None, start=0.0, end=0.0, conf=0.9):
    return SimpleNamespace(alternatives=[SimpleNamespace(text=text, words=words, start_time=start, end_time=end, confidence=conf)])


class _TS(str):
    def __new__(cls, text, start, end, conf):
        s = super().__new__(cls, text)
        s.start_time, s.end_time, s.confidence = start, end, conf
        return s


def test_livekit_event_with_word_times():
    nm = NumberMoments()
    anchor = T0 - 2.0  # the STT timeline began 2 s before the recording
    ev = _event("ხუთი ცხრა ცხრა", [_TS("ხუთი", 5.0, 5.3, 0.9), _TS("ცხრა", 5.4, 5.7, 0.8), _TS("ცხრა", 5.8, 6.1, 0.7)], 5.0, 6.1)
    nm.add_event(ev, anchor, arrived=T0 + 4.5)
    [m] = nm.moments(T0)
    assert (m["start"], m["end"]) == (3.0, 4.1) and m["timing"] == "words" and m["confidence"] == 0.7


def test_livekit_event_without_word_times_uses_the_segment():
    nm = NumberMoments()
    nm.add_event(_event("ხუთი ცხრა ცხრა", None, 5.0, 6.5), T0, arrived=T0 + 7.0)
    [m] = nm.moments(T0)
    assert m["timing"] == "segment" and m["start"] == 5.0 and m["end"] == 6.5


def test_livekit_event_without_any_times_is_estimated():
    nm = NumberMoments()
    nm.add_event(_event("ხუთი ცხრა ცხრა", None), None, arrived=T0 + 10.0)
    [m] = nm.moments(T0)
    assert m["timing"] == "estimate" and 8.0 <= m["start"] < m["end"] <= 9.8


def test_heard_digits_keeps_groups():
    assert heard_digits("ხუთი ცხრა ცხრა ოცდაჩვიდმეტი ათი თორმეტი") == "599 37 10 12"
    assert heard_digits("ხუთას ოთხმოცდაცხრამეტი") == "599"
