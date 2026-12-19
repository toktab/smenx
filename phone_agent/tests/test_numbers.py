"""Run from the phone_agent folder: venv/Scripts/python.exe tests/test_numbers.py"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from georgian_numbers import georgian_numbers, number_words, speak_numbers_georgian  # noqa: E402

MOBILE = "ხუთი ცხრა ცხრა, თორმეტი, ოცდათოთხმეტი, ორმოცდათექვსმეტი"


def test_number_words():
    cases = {0: "ნული", 7: "შვიდი", 17: "ჩვიდმეტი", 20: "ოცი", 21: "ოცდაერთი", 30: "ოცდაათი",
             40: "ორმოცი", 55: "ორმოცდათხუთმეტი", 99: "ოთხმოცდაცხრამეტი", 100: "ასი",
             101: "ას ერთი", 250: "ორას ორმოცდაათი", 800: "რვაასი", 1000: "ათასი",
             1500: "ათას ხუთასი", 2026: "ორი ათას ოცდაექვსი", 1_000_000: "ერთი მილიონი"}
    for n, words in cases.items():
        assert number_words(n) == words, n


def test_phone_numbers():
    for raw in ["599123456", "599 12 34 56", "599-12-34-56", "599 123 456"]:
        out = georgian_numbers(raw)
        assert not any(c.isdigit() for c in out), raw
        assert out.startswith("ხუთი ცხრა ცხრა"), raw
    assert georgian_numbers("599 12 34 56") == MOBILE
    assert georgian_numbers("+995 599 12 34 56") == "პლუს ცხრაას ოთხმოცდათხუთმეტი, " + MOBILE
    assert georgian_numbers("+995599123456") == "პლუს ცხრაას ოთხმოცდათხუთმეტი, " + MOBILE
    assert georgian_numbers("706 12 34 56").startswith("შვიდი ნული ექვსი, თორმეტი")
    assert georgian_numbers("032 2 11 22 33") == "ნული სამი ორი, ორი, თერთმეტი, ოცდაორი, ოცდაცამეტი"
    assert georgian_numbers("ჩემი ნომერია 599 12 34 56, დამირეკეთ.") == \
        "ჩემი ნომერია " + MOBILE + ", დამირეკეთ."


def test_times_dates_prices():
    assert georgian_numbers("15:30") == "თხუთმეტი საათი და ოცდაათი წუთი"
    assert georgian_numbers("10:00-დან") == "ათი საათიდან"
    assert georgian_numbers("17.12.2026") == "ჩვიდმეტი დეკემბერი, ორი ათას ოცდაექვსი"
    assert georgian_numbers("ფასი 50₾") == "ფასი ორმოცდაათი ლარი"
    assert georgian_numbers("12.50 ლარი") == "თორმეტი ლარი და ორმოცდაათი თეთრი"
    assert georgian_numbers("25%") == "ოცდახუთი პროცენტი"
    assert georgian_numbers("10-ზე") == "ათზე"
    assert georgian_numbers("1-ლი და 2-ე") == "პირველი და მეორე"
    assert georgian_numbers("ტექსტი რიცხვის გარეშე") == "ტექსტი რიცხვის გარეშე"


def test_streaming_pieces():
    """The AI sends text in small pieces; a number split between pieces must still be read whole."""
    async def run(pieces):
        async def gen():
            for p in pieces:
                yield p
        return "".join([x async for x in speak_numbers_georgian(gen())])

    text = "თქვენი ნომერია 599 12 34 56, სწორია? შეხვედრა 15:30-ზე, ფასი 12.50₾."
    for size in (1, 2, 3, 5, 8, 1000):
        pieces = [text[i:i + size] for i in range(0, len(text), size)]
        assert asyncio.run(run(pieces)) == georgian_numbers(text), size


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
