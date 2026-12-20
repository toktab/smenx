"""Turn digits into Georgian words before the text goes to the voice (TTS).

ElevenLabs reads "599 12 34 56" or "15:30" badly in Georgian, so the agent
changes them into words first:
    "+995 599 12 34 56" -> "პლუს ცხრაას ოთხმოცდათხუთმეტი, ხუთი ცხრა ცხრა, თორმეტი, ..."
    "15:30"             -> "თხუთმეტი საათი და ოცდაათი წუთი"
    "12.50₾"            -> "თორმეტი ლარი და ორმოცდაათი თეთრი"
    "17.12.2026"        -> "ჩვიდმეტი დეკემბერი, ორი ათას ოცდაექვსი"
The text shown on the website keeps the digits; only the voice gets the words.
"""
from __future__ import annotations

import re
from typing import AsyncIterable

UNITS = [
    "ნული", "ერთი", "ორი", "სამი", "ოთხი", "ხუთი", "ექვსი", "შვიდი", "რვა", "ცხრა",
    "ათი", "თერთმეტი", "თორმეტი", "ცამეტი", "თოთხმეტი", "თხუთმეტი", "თექვსმეტი",
    "ჩვიდმეტი", "თვრამეტი", "ცხრამეტი",
]
TWENTIES = {1: "ოც", 2: "ორმოც", 3: "სამოც", 4: "ოთხმოც"}  # Georgian counts in twenties
MONTHS = [
    "იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი", "ივლისი",
    "აგვისტო", "სექტემბერი", "ოქტომბერი", "ნოემბერი", "დეკემბერი",
]


def _stem(word: str) -> str:
    """'ორი' -> 'ორ', 'რვა' -> 'რვა' (used before ასი, ათასი and endings)."""
    return word[:-1] if word.endswith("ი") else word


def _below_100(n: int) -> str:
    if n < 20:
        return UNITS[n]
    q, r = divmod(n, 20)
    return TWENTIES[q] + ("ი" if r == 0 else "და" + UNITS[r])


def _below_1000(n: int) -> str:
    if n < 100:
        return _below_100(n)
    h, r = divmod(n, 100)
    stem = "ას" if h == 1 else _stem(UNITS[h]) + "ას"
    return stem + "ი" if r == 0 else stem + " " + _below_100(r)


def number_words(n: int) -> str:
    """Any whole number as Georgian words: 2026 -> 'ორი ათას ოცდაექვსი'."""
    if n < 0:
        return "მინუს " + number_words(-n)
    if n < 1000:
        return _below_1000(n)
    for size, name in ((10**9, "მილიარდ"), (10**6, "მილიონ"), (1000, "ათას")):
        if n >= size:
            big, rest = divmod(n, size)
            head = name if (big == 1 and size == 1000) else number_words(big) + " " + name
            return head + "ი" if rest == 0 else head + " " + number_words(rest)
    return str(n)


def ordinal_words(n: int) -> str:
    """1 -> 'პირველი', 2 -> 'მეორე', 21 -> 'ოცდამეერთე'."""
    if n == 1:
        return "პირველი"
    if 20 < n < 100 and n % 20:
        q, r = divmod(n, 20)
        return TWENTIES[q] + "და" + ("მეერთე" if r == 1 else ordinal_words(r))
    w = number_words(n)
    if " " in w:
        return w  # long ordinals are rare on the phone: the plain number is fine
    return "მე" + (w[:-1] if w[-1] in "ია" else w) + "ე"


def _attach(words: str, suffix: str | None) -> str:
    """Glue a Georgian ending written after a hyphen: ('ათი', 'ზე') -> 'ათზე'."""
    if not suffix:
        return words
    head, _, last = words.rpartition(" ")
    if suffix in ("ზე", "ში", "ის", "ს", "ით", "ად", "ზედ") and last.endswith("ი"):
        last = last[:-1] + suffix
    elif suffix == "მდე":
        last = (last[:-1] if last.endswith("ი") else last) + "ამდე"
    else:
        last = last + suffix
    return (head + " " if head else "") + last


SUFFIX = r"(?:-([ა-ჰ]+))?"


def _digit_group(g: str) -> str:
    """One spoken group of a phone number. Leading zeros are said one by one."""
    out = []
    while g.startswith("0") and len(g) > 1:
        out.append("ნული")
        g = g[1:]
    out.append(number_words(int(g)))
    return " ".join(out)


def _auto_groups(d: str) -> list[str]:
    """Split a long run of digits into the groups people say: 599123456 -> 599 12 34 56."""
    sizes = {9: [3, 2, 2, 2], 10: [3, 3, 2, 2]}.get(len(d))
    if sizes is None:  # otherwise pairs, with one group of three first when the count is odd
        sizes = [3] + [2] * ((len(d) - 3) // 2) if len(d) % 2 else [2] * (len(d) // 2)
    out, i = [], 0
    for s in sizes:
        out.append(d[i:i + s])
        i += s
    return out


def phone_words(raw: str) -> str:
    plus = raw.lstrip().startswith("+")
    parts = re.findall(r"\d+", raw)
    groups: list[str] = []
    for k, p in enumerate(parts):
        if k == 0 and plus and p.startswith("995") and len(p) > 3:
            groups.append("995")
            p = p[3:]
        if len(p) <= 3:
            groups.append(p)
        else:
            groups.extend(_auto_groups(p))
    if len(parts) == 1 and not plus and parts[0].startswith("995") and len(parts[0]) == 12:
        groups = ["995"] + _auto_groups(parts[0][3:])
    first = 1 if groups and groups[0] == "995" and (plus or len(groups) > 1) else 0
    words = []
    for k, g in enumerate(groups):
        if k == first and len(g) <= 3:
            words.append(" ".join(UNITS[int(c)] for c in g))  # 599 -> ხუთი ცხრა ცხრა, always digit by digit
        else:
            words.append(_digit_group(g))  # the rest in the groups written: 96 -> ოთხმოცდათექვსმეტი
    return ("პლუს " if plus else "") + ", ".join(words)


def _money(whole: str, cents: str | None, unit: str, small: str) -> str:
    out = number_words(int(whole)) + " " + unit
    if cents:
        c = int(cents.ljust(2, "0"))
        if c:
            out += " და " + number_words(c) + " " + small
    return out


CURRENCY = {"₾": ("ლარი", "თეთრი"), "GEL": ("ლარი", "თეთრი"), "ლარ": ("ლარი", "თეთრი"),
            "$": ("დოლარი", "ცენტი"), "USD": ("დოლარი", "ცენტი"),
            "€": ("ევრო", "ცენტი"), "EUR": ("ევრო", "ცენტი")}

_PRICE_AFTER = re.compile(r"(?<![\d.,])(\d+)(?:[.,](\d{1,2}))?\s?(₾|GEL\b|USD\b|EUR\b|\$|€|ლარ(?:ი)?(?![ა-ჰ]))")
_PRICE_BEFORE = re.compile(r"(₾|\$|€)\s?(\d+)(?:[.,](\d{1,2}))?(?![\d])")
_DATE = re.compile(r"(?<![\d.])(\d{1,2})[./](\d{1,2})[./](\d{4}|\d{2})(?![\d.]\d)" + SUFFIX)
_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3])[:.]([0-5]\d)(?![\d:])" + SUFFIX)
_PHONE = re.compile(r"(?<![\w+])(\+?\(?\d[\d \-()]{5,}\d)(?!\d)")
_THOUSANDS = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+)(?![\d,]\d)")
_PERCENT = re.compile(r"(\d+)(?:[.,](\d+))?\s?%")
_ORDINAL = re.compile(r"(?<![\d])(\d+)-(?:ლი|ე|ი)(?![ა-ჰ])")
_DECIMAL = re.compile(r"(?<![\d.,])(\d+)[.,](\d+)(?![\d])")
_INT = re.compile(r"(\d+)" + SUFFIX)


# The agent's own read-back puts this invisible mark before a phone number, so the voice says it phone-style
# even when it is only a part ("599 12... დანარჩენი?" -> ხუთი ცხრა ცხრა, თორმეტი), never as ხუთას ოთხმოცდაცხრამეტი.
PHONE_MARK = "\u2063"
_MARKED = re.compile(PHONE_MARK + r"(\+?\d[\d ]*\d|\d)")


def _phone_sub(m: re.Match) -> str:
    raw = m.group(1)
    if len(re.sub(r"\D", "", raw)) < 7:
        return raw  # not a phone number: handled by the rules below
    return phone_words(raw)


def georgian_numbers(text: str) -> str:
    """Replace every number in the text with Georgian words."""
    if not re.search(r"\d", text):
        return text.replace(PHONE_MARK, "")
    text = _MARKED.sub(lambda m: phone_words(m.group(1)), text).replace(PHONE_MARK, "")
    text = _PRICE_AFTER.sub(lambda m: _money(m.group(1), m.group(2), *CURRENCY[m.group(3).rstrip("ი")]), text)
    text = _PRICE_BEFORE.sub(lambda m: _money(m.group(2), m.group(3), *CURRENCY[m.group(1)]), text)

    def date(m: re.Match) -> str:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)
        year = int(y) + (2000 if len(y) == 2 else 0)
        return _attach(f"{number_words(d)} {MONTHS[mo - 1]}, {number_words(year)}", m.group(4))

    text = _DATE.sub(date, text)

    def time_(m: re.Match) -> str:
        h, mi = int(m.group(1)), int(m.group(2))
        said = number_words(h) + " საათი" + ("" if mi == 0 else " და " + number_words(mi) + " წუთი")
        return _attach(said, m.group(3))

    text = _TIME.sub(time_, text)
    text = _PHONE.sub(_phone_sub, text)
    text = _THOUSANDS.sub(lambda m: number_words(int(m.group(1).replace(",", ""))), text)
    text = _PERCENT.sub(lambda m: number_words(int(m.group(1)))
                        + (" მთელი " + _decimal_part(m.group(2)) if m.group(2) else "") + " პროცენტი", text)
    text = _ORDINAL.sub(lambda m: ordinal_words(int(m.group(1))), text)
    text = _DECIMAL.sub(lambda m: number_words(int(m.group(1))) + " მთელი " + _decimal_part(m.group(2)), text)
    text = _INT.sub(lambda m: _attach(_int_words(m.group(1)), m.group(2)), text)
    return text


def _decimal_part(d: str) -> str:
    return _digit_group(d) if len(d) <= 3 else " ".join(UNITS[int(c)] for c in d)


def _int_words(d: str) -> str:
    if len(d) > 1 and d.startswith("0"):
        return _digit_group(d)  # 0599... or codes: say the zero
    if len(d) > 12:
        return " ".join(UNITS[int(c)] for c in d)  # long codes: digit by digit
    return number_words(int(d))


# text still being typed by the AI that may be part of a number: hold it back a moment
_TAIL = re.compile("\u2063?" r"[+(₾$€]?\d[\d \-().:,/₾$€%]*\S*\s*$")
_MAX_HOLD = 160


async def speak_numbers_georgian(text: AsyncIterable[str]) -> AsyncIterable[str]:
    """LiveKit tts_text_transforms step: words come in pieces, so wait until a
    number is complete (the next word has started) before converting it."""
    buf = ""
    async for piece in text:
        buf += piece
        m = _TAIL.search(buf)
        cut = m.start() if m else len(buf)
        if len(buf) - cut > _MAX_HOLD:
            cut = len(buf)
        if cut > 0:
            out = georgian_numbers(buf[:cut])
            buf = buf[cut:]
            if out:
                yield out
    if buf:
        yield georgian_numbers(buf)


# ---- the other way: what the caller said -> digits ----------------------------------------
# Deepgram writes a dictated number half in words, half in digits, and glues repeated words:
#   "ხუთი ცხრა 96, 1096"  or  "ხუთი ცხრაცხრა, ცხრა, 08 22"
# read_spoken_numbers() turns such a run into clean digit groups, keeping the groups the caller used,
# so the answering AI sees "599 96 10 96" instead of guessing, and can tell when digits are missing.

_WORD_VALUE: dict[str, int] = {w: i for i, w in enumerate(UNITS)}
_WORD_VALUE.update({"ნულ": 0, "ნოლი": 0, "ნოლ": 0, "ოცი": 20, "ორმოცი": 40, "სამოცი": 60, "ოთხმოცი": 80})
_HUNDRED_STEMS = {("" if h == 1 else _stem(UNITS[h])) + "ას": h * 100 for h in range(1, 10)}
_TENS_STEMS = {"ოც": 20, "ორმოც": 40, "სამოც": 60, "ოთხმოც": 80}
_GE_WORD = re.compile(r"\d+|[ა-ჰᲐ-Ჿ]+")
_RUN_GAP = re.compile(r"^[\s,.…\-–]*$")  # Deepgram ends each piece with "."


def _word(w: str) -> tuple[int, str] | None:
    """One Georgian number word -> (value, kind). kind: 'n' a whole number, 'h' hundreds that can
    take more ('ხუთას'), 't' tens waiting for a unit ('ოცდა'), 'k' thousand that can take more."""
    w = w.lower()
    if w in _WORD_VALUE:
        return _WORD_VALUE[w], "n"
    if w in ("ათასი", "ათას"):
        return 1000, "n" if w == "ათასი" else "k"
    for stem, v in _HUNDRED_STEMS.items():
        if w == stem:
            return v, "h"
        if w == stem + "ი":
            return v, "n"
    for stem, v in _TENS_STEMS.items():
        if w == stem + "და":
            return v, "t"
        if w.startswith(stem + "და") and w[len(stem) + 2:] in _WORD_VALUE and _WORD_VALUE[w[len(stem) + 2:]] > 0:
            return v + _WORD_VALUE[w[len(stem) + 2:]], "n"
    return None


def _split_glued(w: str) -> list[tuple[int, str]] | None:
    """'ცხრაცხრა' -> [(9,'n'), (9,'n')]: two or more unit words written together."""
    w = w.lower()
    out: list[tuple[int, str]] = []
    while w:
        for unit in sorted([*UNITS, "ნოლი"], key=len, reverse=True):
            if w.startswith(unit):
                out.append((_WORD_VALUE[unit], "n"))
                w = w[len(unit):]
                break
        else:
            return None
    return out if len(out) >= 2 else None


def _stretched(word: str) -> list[str]:
    """Ways a number word comes out when said slowly or misheard: "ცხრაა" (a vowel held), "ნოლა" ("ნოლ" + a
    trailing "ა"), "ოთხა" ("ოთხი" with the last vowel swapped)."""
    w = word.lower()
    out = []
    flat = re.sub(r"(.)\1+", r"\1", w)
    if flat != w:
        out.append(flat)
    for x in (w, flat):
        if len(x) > 3 and x[-1] in "აეოუი":
            out += [x[:-1], x[:-1] + "ი"]
    return out


def _tokens(word: str) -> list[tuple[int, str]] | None:
    if word.isdigit():
        return [(-1, word)]  # digits as written
    one = _word(word)
    if one:
        return [one]
    glued = _split_glued(word)
    if glued:
        return glued
    for other in _stretched(word):
        one = _word(other)
        if one and one[1] == "n":
            return [one]
    return None


def _drop_echoes(tokens: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Deepgram sometimes writes one spoken digit twice, as a word and as a numeral: 'ხუთი 5'."""
    out: list[tuple[int, str]] = []
    for v, k in tokens:
        if out and v == -1 and out[-1][1] == "n" and k == str(out[-1][0]):
            out[-1] = (v, k)  # keep one of the two
            continue
        out.append((v, k))
    return out


def _groups(tokens: list[tuple[int, str]]) -> list[str]:
    """Number words and digits -> the groups the caller said: ხუთას ოთხმოცდაცხრამეტი -> '599'."""
    groups: list[str] = []
    cur, kind = None, ""  # the group being built, and whether it can still take more

    def close() -> None:
        nonlocal cur, kind
        if cur is not None:
            groups.append(str(cur))
        cur, kind = None, ""

    for v, k in tokens:
        if v == -1:  # digits
            close()
            groups.append(k)
            continue
        if cur is not None and (
            (kind == "t" and k == "n" and v < 20)
            or (kind == "h" and k in ("n", "t") and v < 100)
            or (kind == "k" and k in ("n", "t", "h") and v < 1000)
        ):
            cur += v
            kind = k if k in ("t", "h") else ""
            if not kind:
                close()
            continue
        close()
        cur, kind = v, k
        if k == "n":
            close()
    close()
    return groups


def _formatted(groups: list[str]) -> str:
    """Leading single digits are joined into the first three: ['5','9','9','96'] -> '599 96'.
    A whole phone number said in parts always starts with its 3-digit code: '59', '9', '32' -> '599 32'
    (the rest keeps the caller's groups)."""
    head, i = "", 0
    while i < len(groups) and len(groups[i]) == 1 and len(head) < 3:
        head += groups[i]
        i += 1
    out = ([head] if head else []) + groups[i:]
    digits = "".join(out)
    if len(out) < 2 or len(digits) != expected_digits(digits) or digits.startswith("995"):  # whole, said in parts
        return " ".join(out)
    if len(out[0]) != 3:  # cut where the caller paused, but after the first 3 digits
        cuts, pos = [], 0
        for g in out[:-1]:
            pos += len(g)
            cuts.append(pos)
        cuts = [3] + [c for c in cuts if c > 3]
        out = [digits[a:b] for a, b in zip([0] + cuts, cuts + [len(digits)])]
    return " ".join(out)


def expected_digits(digits: str) -> int | None:
    """How many digits a Georgian phone number has: 5XX XX XX XX = 9, 032 2XX XX XX = 10, +995... = 12."""
    if digits.startswith("995") and len(digits) > 9:
        return 12
    if digits.startswith("5"):
        return 9
    if digits.startswith("0"):
        return 10
    return None


# Words a caller says while dictating a number. "ნუ" right before a digit is often "ნული" (zero) cut short by
# speech recognition ("ნუ რვა" = "ნული რვა" = 08): it counts as 0 when that makes the number the right length.
_FILLERS = {"ნუ", "აი", "ამ", "ეე", "ეეე", "ემ", "მმ", "მმმ", "ანუ", "ჰმ", "აა", "ააა", "ესე", "ეგრე"}
_FILLER = (-2, "")


def _best_groups(tokens: list[tuple[int, str]], words: list[str]) -> tuple[list[str], str]:
    skip = _groups([t for t in tokens if t != _FILLER])
    digits = "".join(skip)
    if _FILLER not in tokens:
        return skip, digits
    zero_tokens, fill_words = [], iter(w for w in words if w in _FILLERS)
    for t in tokens:
        if t == _FILLER:
            zero_tokens.append((0, "n") if next(fill_words, "") == "ნუ" else None)
        else:
            zero_tokens.append(t)
    zero = _groups([t for t in zero_tokens if t is not None])
    want = expected_digits("".join(zero))
    if want and len("".join(zero)) == want and len(digits) != want:
        return zero, "".join(zero)
    return skip, digits


def read_spoken_numbers(text: str, min_digits: int = 7) -> tuple[str, list[str]]:
    """The caller's line with every dictated phone number as clean digits, and those numbers.
    'ნომერი არის ხუთი ცხრა 96, 1096.' -> ('ნომერი არის 59 96 1096.', ['59 96 1096'])"""
    found = [(m, _tokens(m.group(0))) for m in _GE_WORD.finditer(text)]
    runs: list[list[tuple[re.Match, list]]] = []
    for m, toks in found:
        if toks is None:
            # a filler in the middle of a number ("599, 38, ნუ, 08") does not end it
            if m.group(0).lower() in _FILLERS and runs and runs[-1] and _RUN_GAP.match(text[runs[-1][-1][0].end():m.start()]):
                runs[-1].append((m, [_FILLER]))
                continue
            runs.append([])
            continue
        if runs and runs[-1] and _RUN_GAP.match(text[runs[-1][-1][0].end():m.start()]):
            runs[-1].append((m, toks))
        else:
            runs.append([(m, toks)])
    out, last, numbers = [], 0, []
    for run in runs:
        while run and run[-1][1] == [_FILLER]:
            run = run[:-1]
        if not run:
            continue
        tokens = [t for _, toks in run for t in toks]
        groups, digits = _best_groups(tokens, [m.group(0).lower() for m, _ in run])
        want = expected_digits(digits)
        if want and len(digits) != want:  # 'ხუთი 5, 5, 5 37 37 10': is one digit written twice?
            fewer = _groups(_drop_echoes([t for t in tokens if t != _FILLER]))
            if len("".join(fewer)) == want:
                groups, digits = fewer, "".join(fewer)
        if len(digits) < min_digits or (len(groups) < 2 and not run[0][0].group(0).isdigit()):
            continue
        said = _formatted(groups)
        out.append(text[last:run[0][0].start()])
        out.append(said)
        last = run[-1][0].end()
        numbers.append(said)
    out.append(text[last:])
    return "".join(out), numbers


def spoken_groups(text: str) -> list[str]:
    """Every number group in the line, said in words or digits, leading zeros kept:
    'ოცდაჩვიდმეტი, არა ოცდათერთმეტი' -> ['37', '31']. Used when the caller fixes a part of a number."""
    toks = [t for m in _GE_WORD.finditer(text) for t in (_tokens(m.group(0)) or [])]
    return _groups(toks)


def number_signature(text: str) -> list[int]:
    """Every number in the line, said in words or digits (used to make sure a word fix keeps them)."""
    toks = [t for m in _GE_WORD.finditer(text) for t in (_tokens(m.group(0)) or [])]
    return [int(g) for g in _groups(toks)]


def phone_note(number: str) -> str:
    """A note for the answering AI about a number the caller dictated."""
    digits = number.replace(" ", "")
    want = expected_digits(digits)
    if want and len(digits) < want:
        return (f"[System note, not said by the caller: so far the phone number was heard as {number}, {len(digits)} "
                f"of {want} digits. Do not guess. Briefly say the part you caught ({number}) and ask only for the "
                f"rest, for example 'გავიგე ... , დანარჩენი მითხარით, თუ შეიძლება'.]")
    if want and len(digits) > want:
        return (f"[System note, not said by the caller: the phone number was heard as {number}, {len(digits)} digits, "
                f"but a Georgian number has {want}, so something was heard twice or wrong. Do not guess: say what you "
                f"heard ({number}) and ask the caller to say the number once more, slowly.]")
    return (f"[System note, not said by the caller: phone number heard as {number} ({len(digits)} digits). "
            f"When you read it back, write exactly these digits in these groups: {number}]")
