"""Collects a phone number the caller dictates (and, only with NUMBER_READBACK=1, reads it back and waits for a yes).

Default (NUMBER_READBACK=0): the number is never said back to the caller. Once it is complete, or the caller stops,
it is noted as heard and the AI goes on with the next question; after the call SmenX listens to that moment of the
recording again (three times) and shows on the website how sure it is (backend/app/services/call_verify.py).

People say a number in pieces: "ხუთი ხუთი ხუთი ... (pause) ... ოცდაჩვიდმეტი ათი". The voice pipeline ends the
caller's turn at each pause, so the AI used to answer half a number. NumberCapture holds such a turn back
(no answer yet), joins it with what comes next, and lets the AI speak only when the number is complete,
or when the caller stays quiet (then the AI says what it caught and asks only for the rest).

Once a number is complete, the read-back is a fixed short line ("555 37 37 10, სწორად გავიგე?") spoken without
asking the answering AI: it is always short, always the exact digits, and costs no AI request. Then:
  - "კი / დიახ / ჰო"            -> confirmed, the answering AI goes on
  - "არა"                       -> "ბოდიში, სად შევცდი?"  (the caller says only the wrong part)
  - a part of the number        -> merged into the number we have ("37 37 10" replaces the end), read back again
  - a whole new number          -> read back again
  - still wrong after MAX_TRIES -> the AI says it is noted and goes on; staff check the recording
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from georgian_numbers import PHONE_MARK, _formatted, expected_digits, phone_note, read_spoken_numbers, spoken_groups

_ASKS_NUMBER = re.compile(r"ნომ[ეე]რ|ტელეფონ")
_ENDS_IN_NUMBER = re.compile(r"(?:\d|[ა-ჰ]+)[\s.,!?…-]*$")
_WORDS = re.compile(r"[ა-ჰᲐ-Ჿ]+")

MAX_TRIES = int(os.environ.get("NUMBER_MAX_TRIES", "3") or 3)  # read-backs before the AI stops asking

# the short lines the agent says itself (no AI request); {n} is the number in digits
CONFIRM = os.environ.get("NUMBER_CONFIRM_TEXT") or "{n}, სწორად გავიგე?"
WHERE_WRONG = os.environ.get("NUMBER_WRONG_TEXT") or "ბოდიში, სად შევცდი?"
ASK_REST = "{n}... დანარჩენი?"
ASK_AGAIN = "ბოდიში, ნომერი ვერ გავიგე. ნელა გამიმეორეთ, თუ შეიძლება."
ASK_WHOLE = "ბოდიში, მთლიანი ნომერი გამიმეორეთ, თუ შეიძლება."

_YES = {"კი", "დიახ", "ჰო", "ხო", "ჰოო", "ხოო", "სწორია", "სწორი", "სწორად", "ზუსტად", "ეგაა", "ეგარის",
        "ნამდვილად", "აბსოლუტურად", "კარგი", "ჰოდა"}
_NO = {"არა", "არაა", "არასწორია", "არასწორი", "არასწორად", "ვერა", "არც"}
# words that only introduce a number: they don't make a line "more than a number"
_INTRO = {"ჩემი", "ჩემია", "ნომერი", "ნომერია", "ნომრი", "ტელეფონის", "ტელეფონი", "მობილურის", "მობილური",
          "არის", "არი", "და", "აი", "ეს", "ეგ", "ჩაწერეთ", "ჩაიწერეთ", "ჩამიწერეთ", "მომწერეთ", "დამირეკეთ",
          "ამ", "ამაზე", "ნომერზე", "კი", "დიახ", "ჰო", "არა", "ბოდიში", "ანუ", "ესეიგი", "სახელი", "მქვია",
          "მე", "მიწერია", "თუ", "შეიძლება", "გთხოვთ", "მეორე", "მერე", "ბოლო", "ბოლოს", "იქნება", "ციფრები"}
_MAX_OTHER_WORDS = 4  # more than this besides the number: the answering AI replies (it may be a question)


def reply_kind(text: str) -> str | None:
    """'yes', 'no' or None for the caller's answer to 'did I get it right?'."""
    words = [w.lower() for w in _WORDS.findall(text)]
    if not words:
        return None
    joined = " ".join(words)
    if any(w in _NO for w in words) or re.search(r"(?:^| )არ (?:არის|არი|მაქვს|ვარ)(?: |$)", joined):
        return "no"
    if any(w in _YES for w in words[:3]) or re.search(r"(?:^| )ეგ არი(?:ს)?(?: |$)", joined):
        return "yes"
    return None


def _digits(n: str) -> str:
    return n.replace(" ", "")


def merge_fix(previous: str, fragment_groups: list[str], said: str) -> str | None:
    """The caller fixed only a part of the number we read back. Returns the fixed number, or None if unclear.
    '555 31 37 10' + ['37', '37', '10'] -> '555 37 37 10'   (the caller repeats from the wrong group to the end)
    '555 31 37 10' + ['31', '37'] with 'კი არა' / 'არა' -> swaps the group we had (31) for the new one (37)"""
    prev = previous.split()
    frag = [g for g in fragment_groups if g]
    if not frag or not prev:
        return None
    # a group swap: "37, არა 31" / "არა 31, 37" / "31 კი არა, 37" -> the wrong group and the right one
    if len(frag) == 2 and len(frag[0]) == len(frag[1]) and frag[0] != frag[1]:
        # the one we read back is the wrong one ("32 არა, 38" and "38, არა 32" alike, 20 Dec web test);
        # where "არა" stands decides only when both or neither are in the number
        have = [g for g in frag if g in prev]
        wrong = have[0] if len(have) == 1 else _wrong_group(said, frag)
        if wrong is not None and prev.count(wrong) == 1:
            new = frag[1] if wrong == frag[0] else frag[0]
            return " ".join(new if g == wrong else g for g in prev)
    # the end of the number again: same group sizes as our last groups
    sizes = [len(g) for g in frag]
    if 2 <= len(frag) < len(prev) and [len(g) for g in prev[-len(frag):]] == sizes:
        fixed = prev[:-len(frag)] + frag
        if fixed != prev:
            return " ".join(fixed)
    # one group of a size that appears only once in the number
    if len(frag) == 1:
        same = [i for i, g in enumerate(prev) if len(g) == len(frag[0])]
        if len(same) == 1 and prev[same[0]] != frag[0]:
            prev[same[0]] = frag[0]
            return " ".join(prev)
    return None


def _wrong_group(said: str, frag: list[str]) -> str | None:
    """Which of two groups the caller says is wrong, from where "არა" stands."""
    low = said.lower()
    m = re.search(r"(?:^|[^ა-ჰ])(კი )?არა(?:[^ა-ჰ]|$)", low)
    if not m:
        return None
    before, after = spoken_groups(low[:m.start()]), spoken_groups(low[m.end():])
    if m.group(1) and len(before) == 1:  # "31 კი არა, 37": the one before is wrong
        return before[0]
    if len(before) == 1 and len(after) == 1:  # "37, არა 31"
        return after[0]
    if not before and len(after) == 2:  # "არა 31, 37"
        return after[0]
    return None


@dataclass
class Turn:
    hold: bool  # True: don't answer yet, wait for more digits
    for_ai: str = ""  # what the answering AI gets (clean digits + a note)
    said: str = ""  # everything the caller said for this turn (held pieces included)
    say: str = ""  # a fixed line the agent says itself, without asking the AI (read-back, "where was I wrong?")
    numbers: list[str] = field(default_factory=list)


def _non_number_words(text: str) -> int:
    """Words in the line that are not number words, fillers or "my number is"."""
    from georgian_numbers import _FILLERS, _tokens
    return sum(1 for w in _WORDS.findall(text) if _tokens(w) is None and w.lower() not in _FILLERS and w.lower() not in _INTRO)


class NumberCapture:
    def __init__(self, max_holds: int = 3, max_tries: int | None = None, readback: bool | None = None) -> None:
        # read here, not at import: agent.py loads .env after importing this module
        if max_tries is None:
            max_tries = int(os.environ.get("NUMBER_MAX_TRIES", "3") or 3)
        if readback is None:
            readback = os.environ.get("NUMBER_READBACK", "0").strip().lower() in ("1", "true", "yes")
        self.readback = readback  # False: never say the number back, note it and go on
        self.held = ""  # caller's words not answered yet
        self.holds = 0
        self.max_holds = max_holds
        self.max_tries = max_tries
        self.number_talk = False  # the AI just asked for a number, or the caller started saying one
        self.pending = ""  # the number we read back, waiting for the caller's yes
        self.partial = ""  # the first part of a number, when the caller stopped halfway
        self.tries = 0  # read-backs / asks for the current number
        self.confirmed = ""  # the number the caller said yes to
        self.unconfirmed = ""  # the last number heard when we gave up asking

    def ai_said(self, text: str) -> None:
        self.number_talk = bool(_ASKS_NUMBER.search(text or "")) or bool(self.pending or self.partial)

    def _partial(self, said: str) -> str | None:
        """The digits so far, when the line ends in an unfinished phone number."""
        if not _ENDS_IN_NUMBER.search(said):
            return None
        clean, numbers = read_spoken_numbers(said, min_digits=3)
        if not numbers or not clean.rstrip(" .,!?…-").endswith(numbers[-1]):
            return None
        digits = _digits(numbers[-1])
        if self.partial:
            digits = _digits(self.partial) + digits
        want = expected_digits(digits)
        return numbers[-1] if want and len(digits) < want else None

    def turn(self, text: str) -> Turn:
        """The caller finished a turn (paused)."""
        said = f"{self.held.rstrip(' .,!?…')}, {text.strip()}" if self.held else text.strip()
        context = self.number_talk or bool(self.held) or bool(_ASKS_NUMBER.search(said)) or bool(self.pending)
        if context and self.holds < self.max_holds and self._partial(said):
            self.held, self.holds = said, self.holds + 1
            return Turn(hold=True, said=said)
        return self._answer(said)

    def silence(self) -> Turn | None:
        """The caller stopped talking with a number still unfinished: answer with what we have."""
        if not self.held:
            return None
        return self._answer(self.held)

    # ---- deciding what to say -------------------------------------------------------------
    def _read_back(self, number: str, said: str) -> Turn:
        number = _formatted(number.split())  # pieces joined from several turns: '599 38 0 8 22' -> '599 38 08 22'
        self.pending, self.partial = number, ""
        self.tries += 1
        return Turn(hold=False, said=said, say=CONFIRM.format(n=PHONE_MARK + number), numbers=[number])

    def _give_up(self, clean: str, said: str, last: str) -> Turn:
        self.unconfirmed, self.pending, self.partial, self.tries = last, "", "", 0
        self.number_talk = False
        note = (f"[System note, not said by the caller: the phone number could not be confirmed after {self.max_tries} "
                f"tries (last heard: {last or 'nothing clear'}). Do NOT ask for it again. In a few words say it is "
                f"noted and a staff member will check it, then go on with the next step.]")
        return Turn(hold=False, for_ai=f"{clean} {note}".strip(), said=said)

    def _other_words(self, clean: str, numbers: list[str]) -> int:
        rest = clean
        for n in numbers:
            rest = rest.replace(n, " ")
        return sum(1 for w in _WORDS.findall(rest) if w.lower() not in _INTRO)

    def _answer(self, said: str) -> Turn:
        self.held, self.holds = "", 0
        clean, numbers = read_spoken_numbers(said, min_digits=7)
        short: list[str] = []
        if not numbers and (self.number_talk or self.pending or self.partial):  # a short piece of a number
            c2, short = read_spoken_numbers(said, min_digits=3)
            if short:
                clean = c2
        full = [n for n in numbers if len(_digits(n)) == expected_digits(_digits(n))]

        # 0. no read-back: whatever number we got is noted as heard, and the AI goes on (checked after the call)
        if not self.readback and (full or numbers or short):
            return self._noted(clean, said, (full or numbers or short)[-1])

        # 1. we read a number back and wait for "is it right?"
        if self.pending and not full:
            groups = spoken_groups(said)
            if groups:
                fixed = merge_fix(self.pending, groups, said)
                if fixed and len(_digits(fixed)) == expected_digits(_digits(fixed)):
                    return self._retry(fixed, clean, said)
            kind = reply_kind(said)
            if kind == "yes":
                return self._confirm(clean, said)
            if kind == "no" or groups:
                if self.tries >= self.max_tries:
                    return self._give_up(clean, said, self.pending)
                if not groups:
                    return Turn(hold=False, said=said, say=WHERE_WRONG)
                if numbers or short:  # a longer piece that did not fit: maybe a new start
                    piece = (numbers or short)[-1]
                    if expected_digits(_digits(piece)) and len(_digits(piece)) < expected_digits(_digits(piece)):
                        self.pending, self.partial = "", piece
                        self.tries += 1
                        return Turn(hold=False, said=said, say=ASK_REST.format(n=PHONE_MARK + piece), numbers=[piece])
                self.tries += 1
                return Turn(hold=False, said=said, say=ASK_WHOLE)
            note = (f"[System note, not said by the caller: you read back the phone number {self.pending} and are "
                    f"still waiting for a yes. Answer the caller briefly, then ask again in a few words if "
                    f"{self.pending} is right.]")
            return Turn(hold=False, for_ai=f"{clean} {note}", said=said)

        # 2. the second half of a number the caller stopped in the middle of
        if self.partial and not full:
            piece = " ".join(numbers or short or spoken_groups(said))
            joined = f"{self.partial} {piece}".strip()
            if piece and len(_digits(joined)) == expected_digits(_digits(joined)):
                return self._retry(joined, clean, said)
            # still not all of it ("0" after "599 38..."): keep what we have and ask only for the rest again,
            # instead of letting the answering AI guess the missing digits
            want = expected_digits(_digits(joined))
            if piece and want and len(_digits(joined)) < want and not _non_number_words(said):
                if self.tries >= self.max_tries:
                    return self._give_up(clean, said, joined)
                self.partial, self.pending = joined, ""
                self.tries += 1
                return Turn(hold=False, said=said, say=ASK_REST.format(n=PHONE_MARK + joined), numbers=[joined])

        if not numbers and short:
            numbers = [n for n in short if expected_digits(_digits(n))]
        if not numbers:
            return Turn(hold=False, for_ai=clean if short else said, said=said)

        number = (full or numbers)[-1]
        if self.pending and _digits(number) == _digits(self.pending) and reply_kind(said) != "no":
            return self._confirm(clean, said)  # the caller said the same number again: that is a yes
        want = expected_digits(_digits(number))
        have = len(_digits(number))
        if want and have == want:
            if self._other_words(clean, numbers) > _MAX_OTHER_WORDS:  # there is more to answer than the number
                return self._via_ai(clean, said, numbers)
            return self._retry(number, clean, said)
        if self.tries >= self.max_tries:
            return self._give_up(clean, said, number)
        self.tries += 1
        if want and have < want:  # stopped halfway: say what we caught, ask only for the rest
            self.partial, self.pending = number, ""
            return Turn(hold=False, said=said, say=ASK_REST.format(n=PHONE_MARK + number), numbers=[number])
        self.partial = ""
        return Turn(hold=False, said=said, say=ASK_AGAIN, numbers=[number])  # too many digits: heard wrong

    def _noted(self, clean: str, said: str, number: str) -> Turn:
        number = _formatted(number.split())
        self.unconfirmed, self.pending, self.partial, self.tries, self.number_talk = number, "", "", 0, False
        note = ("[System note, not said by the caller: the caller gave their phone number. It is saved and will be "
                "checked from the recording after the call. Do NOT say the number back, do not ask to confirm or "
                "repeat it. In a few words go on with the next question.]")
        return Turn(hold=False, for_ai=f"{clean} {note}".strip(), said=said, numbers=[number])

    def _confirm(self, clean: str, said: str) -> Turn:
        n, self.confirmed = self.pending, self.pending
        self.pending, self.partial, self.tries, self.number_talk = "", "", 0, False
        note = (f"[System note, not said by the caller: the caller confirmed the phone number {n}. "
                f"Do not repeat it again; go on with the next step.]")
        return Turn(hold=False, for_ai=f"{clean} {note}", said=said, numbers=[n])

    def _retry(self, number: str, clean: str, said: str) -> Turn:
        if self.tries >= self.max_tries:
            return self._give_up(clean, said, number)
        return self._read_back(number, said)

    def _via_ai(self, clean: str, said: str, numbers: list[str]) -> Turn:
        """The caller said a number and more (a question...): the answering AI replies and reads it back."""
        self.pending, self.partial = numbers[-1], ""
        self.tries += 1
        for_ai = " ".join([clean, *(phone_note(n) for n in numbers)])
        return Turn(hold=False, for_ai=for_ai, said=said, numbers=numbers)
