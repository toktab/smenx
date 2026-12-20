"""A number said in pieces, read back short, confirmed or fixed.
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_number_capture.py"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from georgian_numbers import PHONE_MARK, georgian_numbers, speak_numbers_georgian  # noqa: E402
os.environ["NUMBER_READBACK"] = "1"  # most checks here are for the read-back mode (NUMBER_READBACK=1)
from number_capture import NumberCapture, merge_fix, reply_kind  # noqa: E402


def asked() -> NumberCapture:
    c = NumberCapture()
    c.ai_said("გთხოვთ, მითხრათ თქვენი ტელეფონის ნომერი.")
    return c


def spoken(line: str) -> str:
    """What the voice really says for one of the agent's own lines."""
    return georgian_numbers(line)


def test_number_in_three_breaths():
    c = asked()
    assert c.turn("ხუთი ხუთი ხუთი.").hold
    assert c.turn("ოცდაჩვიდმეტი, ოცდაჩვიდმეტი").hold
    t = c.turn("ათი.")
    assert not t.hold and t.for_ai == ""  # no AI request: the agent reads it back itself
    assert t.say == PHONE_MARK + "555 37 37 10, სწორად გავიგე?"
    assert spoken(t.say) == "ხუთი ხუთი ხუთი, ოცდაჩვიდმეტი, ოცდაჩვიდმეტი, ათი, სწორად გავიგე?"
    assert t.said == "ხუთი ხუთი ხუთი, ოცდაჩვიდმეტი, ოცდაჩვიდმეტი, ათი."


def test_yes_goes_on_to_the_ai():
    c = asked()
    c.turn("ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი")
    for yes in ["კი", "დიახ", "ჰო, სწორია", "კი, ეგ არი", "ზუსტად"]:
        d = asked()
        d.turn("ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი")
        t = d.turn(yes)
        assert not t.say and "confirmed the phone number 599 12 34 56" in t.for_ai, yes
        assert d.confirmed == "599 12 34 56" and not d.pending


def test_caller_stops_halfway_then_says_the_rest():
    c = asked()
    assert c.turn("ჩემი ნომერია ხუთი ხუთი ხუთი ოცდაჩვიდმეტი").hold
    t = c.silence()
    assert t is not None and not t.hold
    assert t.say == PHONE_MARK + "555 37... დანარჩენი?"
    assert spoken(t.say) == "ხუთი ხუთი ხუთი, ოცდაჩვიდმეტი... დანარჩენი?"  # never ხუთას ორმოცდათხუთმეტი
    assert c.silence() is None  # nothing held any more
    t = c.turn("ოცდაჩვიდმეტი ათი")
    assert t.say == PHONE_MARK + "555 37 37 10, სწორად გავიგე?"


def test_whole_number_at_once_with_name():
    c = asked()
    t = c.turn("Ჩემი სახელი არის თორნიკე, ჩემი ტელეფონის ნომერი არის ხუთი 5, 5, 5 37 37 10.")
    assert not t.hold and t.say.startswith(PHONE_MARK + "555 37 37 10,")


def test_number_with_a_question_goes_to_the_ai():
    c = asked()
    t = c.turn("ნომერი 599 12 34 56, და კიდევ მინდა ვიკითხო, შაბათს თუ მუშაობთ საერთოდ?")
    assert not t.say and "599 12 34 56" in t.for_ai and "When you read it back" in t.for_ai
    assert c.pending == "599 12 34 56"
    assert "confirmed" in c.turn("კი").for_ai


def test_real_call_19_dec_needed_3_tries():
    """The user's console call: 555 37 37 10. Deepgram first heard 31 instead of 37."""
    c = asked()
    t = c.turn("Ხუთი ხუთი ხუთი ოცდათერთმეტი 37, ათი")
    assert t.say == PHONE_MARK + "555 31 37 10, სწორად გავიგე?"
    t = c.turn("არა")
    assert t.say == "ბოდიში, სად შევცდი?"
    t = c.turn("ოცდაჩვიდმეტი, ოცდაჩვიდმეტი, ათი")  # the caller repeats from the wrong group: natural
    assert t.say == PHONE_MARK + "555 37 37 10, სწორად გავიგე?", t
    assert "confirmed the phone number 555 37 37 10" in c.turn("კი, ეგ არი").for_ai


def test_fix_one_group():
    c = asked()
    c.turn("ხუთი ხუთი ხუთი ოცდათერთმეტი ოცდაჩვიდმეტი ათი")
    t = c.turn("ოცდაჩვიდმეტი, არა ოცდათერთმეტი")  # "37, not 31"
    assert t.say == PHONE_MARK + "555 37 37 10, სწორად გავიგე?", t
    d = asked()
    d.turn("ხუთი ხუთი ხუთი ოცდათერთმეტი ოცდაჩვიდმეტი ათი")
    assert d.turn("ოცდათერთმეტი კი არა, ოცდაჩვიდმეტი").say.startswith(PHONE_MARK + "555 37 37 10")


def test_same_number_again_counts_as_yes():
    c = asked()
    c.turn("ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი")
    t = c.turn("ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი")
    assert "confirmed" in t.for_ai


def test_new_whole_number_after_no():
    c = asked()
    c.turn("ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი")
    t = c.turn("არა, ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდაშვიდი")
    assert t.say == PHONE_MARK + "599 12 34 47, სწორად გავიგე?"


def test_too_many_digits_asks_again_short():
    c = asked()
    t = c.turn("ჩემი ნომერი არის ხუთი 5, 5, 5, 5 37 37 10 10")
    assert t.say == "ბოდიში, ნომერი ვერ გავიგე. ნელა გამიმეორეთ, თუ შეიძლება."


def test_gives_up_after_three_tries():
    c = asked()
    c.turn("ხუთი ხუთი ხუთი ოცდათერთმეტი ოცდაჩვიდმეტი ათი")  # 1
    assert c.turn("არა").say  # where was I wrong?
    c.turn("ხუთი ხუთი ხუთი ოცდათერთმეტი ოცდაჩვიდმეტი თერთმეტი")  # 2
    c.turn("არა")
    c.turn("ხუთი ხუთი ხუთი ოცდათერთმეტი ოცდაჩვიდმეტი ცამეტი")  # 3
    t = c.turn("არა")
    assert not t.say and "Do NOT ask for it again" in t.for_ai and "555 31 37 13" in t.for_ai
    assert c.unconfirmed == "555 31 37 13" and not c.pending


def test_does_not_hold_ordinary_talk():
    c = NumberCapture()
    for text in ["ხვალ ხუთ საათზე შეიძლება?", "ფასი რა არის, ხუთასი?", "დიახ", "კი, ეგ არი",
                 "ორშაბათს თორმეტ საათზე"]:
        t = c.turn(text)
        assert not t.hold and not t.say and t.for_ai == text, text


def test_gives_up_holding_after_a_few_pieces():
    c = asked()
    holds = [c.turn("ხუთი ხუთი ხუთი").hold] + [c.turn("ერთი").hold for _ in range(4)]
    assert holds[:3] == [True, True, True] and holds[3] is False


def test_reply_kind():
    for s in ["კი", "დიახ", "ჰო", "ხო", "სწორია", "ზუსტად", "კი, ეგ არი", "ეგ არის", "კარგი"]:
        assert reply_kind(s) == "yes", s
    for s in ["არა", "არა, ეგ არ არის", "არასწორია", "ეგ არ არის", "არა არა"]:
        assert reply_kind(s) == "no", s
    for s in ["შაბათს მუშაობთ?", "", "ოცდაჩვიდმეტი"]:
        assert reply_kind(s) is None, s


def test_merge_fix():
    assert merge_fix("555 31 37 10", ["37", "37", "10"], "") == "555 37 37 10"
    assert merge_fix("555 31 37 10", ["37", "31"], "37, არა 31") == "555 37 37 10"
    assert merge_fix("555 31 37 10", ["31", "37"], "31 კი არა, 37") == "555 37 37 10"
    assert merge_fix("555 31 37 10", ["31", "37"], "არა ოცდათერთმეტი, ოცდაჩვიდმეტი") == "555 37 37 10"
    assert merge_fix("599 333 333", ["334"], "") is None  # two groups of 3 after 599: unclear
    assert merge_fix("032 2 11 22 33", ["2", "11", "22", "44"], "") == "032 2 11 22 44"
    assert merge_fix("555 31 37 10", ["37"], "") is None  # which 2-digit group? ask for the whole number


def test_voice_gets_marked_number_in_pieces():
    async def run() -> str:
        async def pieces():
            for p in [PHONE_MARK + "599", " 12", "... დანარჩენი?"]:
                yield p
        return "".join([x async for x in speak_numbers_georgian(pieces())])
    assert asyncio.run(run()) == "ხუთი ცხრა ცხრა, თორმეტი... დანარჩენი?"



def test_call_20_dec_fillers_and_lone_zero():
    """Web test call of 20 Dec: "ნუ რვა" was "ნული რვა" (08), and a lone "ნული" after "599 38... დანარჩენი?"
    went to the AI, which made up the rest of the number."""
    from georgian_numbers import read_spoken_numbers
    assert read_spoken_numbers("Ხუთი ცხრა ცხრა, ოცდათვრამეტი, ნუ რვა, 22.")[1] == ["599 38 0 8 22"]
    assert read_spoken_numbers("ხუთი ცხრა ცხრა, ოცდათვრამეტი, ამ, ნული რვა, ოცდაორი")[1] == ["599 38 0 8 22"]
    assert read_spoken_numbers("კი ნუ ხვალ მოვალ")[1] == []
    nc = NumberCapture(max_holds=0)
    nc.ai_said("ტელეფონის ნომერი?")
    t = nc.turn("ხუთი ცხრა ცხრა, ოცდათვრამეტი.")
    assert t.numbers == ["599 38"] and t.say
    nc.ai_said(t.say)
    t = nc.turn("Ნული")
    assert t.numbers == ["599 38 0"] and "დანარჩენი" in t.say and not t.for_ai
    nc.ai_said(t.say)
    t = nc.turn("რვა ოცდაორი")
    assert t.numbers == ["599 38 0 8 22"] and "სწორად გავიგე" in t.say
    # 20 Dec, second call: "59, 9, 32" is read back as 599 32, and "32 არა, 38" fixes the 32
    from number_capture import merge_fix
    from georgian_numbers import spoken_groups
    assert read_spoken_numbers("59, 9, 32, 08 22.")[1] == ["599 32 08 22"]
    for fix in ("Ოცდათორმეტი არა, ოცდათვრამეტი.", "ოცდათვრამეტი, არა ოცდათორმეტი"):
        assert merge_fix("599 32 08 22", spoken_groups(fix), fix) == "599 38 08 22", fix
    nc = NumberCapture(max_holds=0)
    nc.ai_said("ტელეფონის ნომერი?")
    nc.ai_said(nc.turn("ხუთი ცხრა ცხრა, ოცდათვრამეტი.").say)
    assert nc.turn("ბოდიში ხვალ რომელ საათზე?").for_ai  # a question still goes to the AI



def test_no_readback_default():
    """Default (NUMBER_READBACK=0): the number is never said back; it is noted and the AI goes on."""
    nc = NumberCapture(readback=False)
    nc.ai_said("რა ნომერზე დაგიკავშირდეთ?")
    t = nc.turn("ხუთი ცხრა ცხრა, ოცდათვრამეტი, ნული რვა, ოცდაორი")
    assert not t.say and "Do NOT say the number back" in t.for_ai and t.numbers == ["599 38 0 8 22"]
    assert not nc.pending and not nc.number_talk
    # half a number: held while the caller goes on, then noted as it is when they stop, never asked again
    nc = NumberCapture(readback=False)
    nc.ai_said("რა ნომერზე დაგიკავშირდეთ?")
    assert nc.turn("ხუთი ცხრა ცხრა, ოცდათვრამეტი").hold
    t = nc.silence()
    assert not t.say and t.numbers == ["599 38"] and "Do NOT" in t.for_ai
    # not understood at all: no "ვერ გავიგე", the AI goes on
    nc = NumberCapture(readback=False)
    nc.ai_said("რა ნომერზე დაგიკავშირდეთ?")
    t = nc.turn("ხუთი ცხრა ცხრა სამი ერთი რვა ნული რვა ორი ორი ხუთი")
    assert not t.say and t.for_ai
    # a line without a number goes to the AI as said
    t = NumberCapture(readback=False).turn("ორშაბათს მოვალ")
    assert t.for_ai == "ორშაბათს მოვალ" and not t.numbers


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
