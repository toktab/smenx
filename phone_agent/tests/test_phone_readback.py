"""The caller dictates a phone number; the AI must read it back right.
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_phone_readback.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from georgian_numbers import (georgian_numbers, number_signature, phone_note,  # noqa: E402
                              read_spoken_numbers)


def test_real_call_missing_digit():
    """18 Dec 2026 console test: Deepgram dropped a 'ცხრა' and glued two groups into 1096.
    The AI must not read back a broken 8-digit number; it is told to ask again."""
    text, nums = read_spoken_numbers("ჩემი ტელეფონის ნომერი არის ხუთი ცხრა 96, 1096.")
    assert text == "ჩემი ტელეფონის ნომერი არის 59 96 1096."
    assert nums == ["59 96 1096"]
    note = phone_note(nums[0])
    assert "8 of 9 digits" in note and "Do not guess" in note and "ask only for the rest" in note


def test_words_and_digits_mixed():
    cases = {
        "ხუთი ცხრა ცხრა, ოთხმოცდათექვსმეტი, ათი, ოთხმოცდათექვსმეტი": "599 96 10 96",
        "ხუთი ცხრა ცხრა 96 10 96": "599 96 10 96",
        "ხუთი ცხრაცხრა, ოთხმოცდათექვსმეტი, 10 96": "599 96 10 96",  # glued words
        "ხუთას ოთხმოცდაცხრამეტი სამას ოცდაცამეტი ოცდა ცამეტი ოცდაცამეტი ნული": "599 333 33 33 0",
        "ხუთას ოთხმოცდაცხრამეტი, სამას ოცდაცამეტი, სამას ოცდაცამეტი": "599 333 333",
        "Ხუთი ცხრა ცხრა თორმეტი ოცდათოთხმეტი ორმოცდათექვსმეტი": "599 12 34 56",  # capital first letter
        "599 12 34 56": "599 12 34 56",
        "599123456": "599123456",
        "ნული სამი ორი ორი თერთმეტი ოცდაორი ოცდაცამეტი": "032 2 11 22 33",
    }
    for said, want in cases.items():
        assert read_spoken_numbers(said)[1] == [want], (said, read_spoken_numbers(said))
        if len(want.replace(" ", "")) == 9 or want.startswith("0"):
            assert "Do not guess" not in phone_note(want), want


def test_other_numbers_left_alone():
    for text in ["ორი დღე და ხუთი საათი", "ფასი ორი ათას ხუთასი ლარი", "15:30-ზე მოვალ", "ხვალ 3 საათზე",
                 "გამარჯობა, კბილი მტკივა"]:
        assert read_spoken_numbers(text) == (text, []), text


def test_readback_follows_callers_groups():
    """The AI writes the digits in the caller's groups; the voice says the first three one by one."""
    for said, spoken in {
        "ხუთი ცხრა ცხრა, ოთხმოცდათექვსმეტი, ათი, ოთხმოცდათექვსმეტი":
            "ხუთი ცხრა ცხრა, ოთხმოცდათექვსმეტი, ათი, ოთხმოცდათექვსმეტი",
        "ხუთას ოთხმოცდაცხრამეტი, სამას ოცდაცამეტი, სამას ოცდაცამეტი": "ხუთი ცხრა ცხრა, სამას ოცდაცამეტი, სამას ოცდაცამეტი",
        "ხუთი ცხრა ცხრა, ნული ოთხმოცდათექვსმეტი, ათი, ოთხმოცდათექვსმეტი":
            "ხუთი ცხრა ცხრა, ნული, ოთხმოცდათექვსმეტი, ათი, ოთხმოცდათექვსმეტი",
    }.items():
        digits = read_spoken_numbers(said)[1][0]
        assert georgian_numbers(f"გთხოვთ დამიდასტუროთ: {digits}?") == f"გთხოვთ დამიდასტუროთ: {spoken}?", digits


def test_word_fix_cannot_touch_numbers():
    assert number_signature("ნომერი ხუთი ცხრა ცხრა 96") == [5, 9, 9, 96]
    assert number_signature("ნომერი ხუთი ცხრა ცხრა 96") != number_signature("ნომერი ხუთი ცხრა 96")
    assert number_signature("ყელი მტკივა") == number_signature("კბილი მტკივა") == []


def test_real_lines_18_dec():
    """Lines Deepgram really wrote in the 18 Dec 2026 console test (number 555 37 37 10)."""
    cases = {
        # one spoken 'ხუთი' written twice, as a word and as a numeral
        "Ჩემი სახელი არის თორნიკე, ჩემი ტელეფონის ნომერი არის ხუთი 5, 5, 5 37 37 10.": "555 37 37 10",
        # 'ნოლი' is how many people say zero
        "ხუთი ხუთი ხუთი სამი შვიდი სამი შვიდი ერთი ნოლი.": "555 3 7 3 7 1 0",
        "Ხუთი ხუთი ხუთი სამი შვიდი სამი შვიდი ერთი ნული.": "555 3 7 3 7 1 0",
        # numbers split into pieces by Deepgram's full stops
        "ხუთი ხუთი ხუთი. ოცდაჩვიდმეტი ოცდაჩვიდმეტი. ათი.": "555 37 37 10",
        # misheard (ოცდათერთმეტი for ოცდაჩვიდმეტი) but complete: read back so the caller can correct it
        "Ხუთი ხუთი ხუთი ოცდათერთმეტი 37, ათი": "555 31 37 10",
    }
    for said, want in cases.items():
        assert read_spoken_numbers(said)[1] == [want], (said, read_spoken_numbers(said))
        assert "Do not guess" not in phone_note(want)


def test_echo_kept_when_it_is_a_real_digit():
    """'ხუთი 5' is only joined when that makes a whole number; otherwise it stays as heard."""
    assert read_spoken_numbers("ხუთი 5 5 37 37 1")[1] == ["555 37 37 1"]
    assert read_spoken_numbers("ხუთი 5, 5 37 37 10")[1] == ["555 37 37 10"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
