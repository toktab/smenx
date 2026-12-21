"""Echo guard: the AI's own voice heard back is dropped while it talks; the caller's own words still get through."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from echo_guard import EchoGuard, similar  # noqa: E402


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def speaking(line: str) -> tuple[EchoGuard, Clock]:
    c = Clock()
    g = EchoGuard(tail_s=1.5, min_words=2, clock=c)
    g.new_line()
    g.ai_text(line)
    g.ai_state(True)
    return g, c


AI = "გმადლობთ, რომ დარეკეთ. რით შემიძლია დაგეხმაროთ დღეს?"


def test_echo_while_ai_talks_is_dropped_even_garbled():
    g, _ = speaking(AI)
    assert g.clean("რომ დარეკეთ რით შემიძლია") == ""
    assert g.clean("შემიძლი დაგეხმარო დღე") == ""  # endings lost in the echo


def test_caller_talking_over_the_ai_still_gets_through():
    g, _ = speaking(AI)
    assert g.clean("მოიცადეთ ერთი წუთით") is None  # nothing matches: unchanged
    assert g.clean("დარეკეთ მოიცადეთ ერთი წუთით") == "მოიცადეთ ერთი წუთით"  # echo word taken out


def test_one_real_word_mixed_with_echo_is_not_enough_to_interrupt():
    g, _ = speaking(AI)
    assert g.clean("რით შემიძლია არა") == ""


def test_nothing_is_filtered_when_the_ai_is_quiet():
    g, c = speaking(AI)
    g.ai_state(False)
    c.t += 5
    assert g.clean("რით შემიძლია დაგეხმაროთ") is None


def test_echo_arriving_just_after_the_ai_stops_is_dropped():
    g, c = speaking(AI)
    g.user_speaking()  # the echo started while the AI talked
    c.t += 0.5
    g.ai_state(False)
    c.t += 0.8
    assert g.clean("დაგეხმაროთ დღეს") == ""


def test_an_answer_started_after_the_ai_stopped_is_kept_even_with_its_words():
    g, c = speaking("ხვალ თუ ზეგ გნებავთ?")
    g.ai_state(False)
    c.t += 0.6
    g.user_speaking()
    assert g.clean("ხვალ") is None


def test_similar_words():
    assert similar("დაგეხმაროთ", "დაგეხმარო")
    assert not similar("ხო", "ხომ")
    assert not similar("ხუთი", "ცხრა")


def test_filter_event_keeps_word_times_of_real_words():
    from dataclasses import dataclass, field

    @dataclass
    class Alt:
        text: str
        words: list | None = None

    @dataclass
    class Ev:
        type: str = "final_transcript"
        alternatives: list = field(default_factory=list)

    g, _ = speaking(AI)
    ev = Ev(alternatives=[Alt("დარეკეთ მოიცადეთ ერთი", ["დარეკეთ", "მოიცადეთ", "ერთი"])])
    out = g.filter_event(ev)
    assert out.alternatives[0].text == "მოიცადეთ ერთი" and out.alternatives[0].words == ["მოიცადეთ", "ერთი"]
    assert g.filter_event(Ev(alternatives=[Alt("რით შემიძლია")])) is None
    same = Ev(alternatives=[Alt("მოიცადეთ ერთი")])
    assert g.filter_event(same) is same
