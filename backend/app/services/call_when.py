"""The day and the hour a caller asked for, as a real date and clock time.

The call note keeps the caller's own words ("ორშაბათს პირველ საათზე"). To sort people by who comes first, the
website needs 2026-12-28 13:00. This is plain rules, no AI: the same words always give the same date, and a time
corrected by ear or by a person is read again at once. A wrong date is worse than none, so anything with two
meanings ("ნებისმიერ დღეს", "ორშაბათის შემდეგ", "2 ან 3 საათზე") stays None and the website shows the caller's words.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

TBILISI = timezone(timedelta(hours=4))  # Georgia has no summer time

_WEEKDAYS = [  # Monday first, like date.weekday()
    ("ორშაბათ", "monday"), ("სამშაბათ", "tuesday"), ("ოთხშაბათ", "wednesday"), ("ხუთშაბათ", "thursday"),
    ("პარასკევ", "friday"), ("შაბათ", "saturday"), ("კვირადღ", "sunday"),
]
_ON = {"", "ს", "ი", "ის", "სვე", "საც", "ზე", "ისთვის", "ე", "ეს"}  # "on Monday"; not ორშაბათამდე / ორშაბათიდან
_MONTHS = [re.compile(rf"(?:{ka})(?:ი|ს|ის|ში|სთვის|ისთვის)?|{en}") for ka, en in (
    ("იანვარ|იანვრ", "january"), ("თებერვალ|თებერვლ", "february"), ("მარტ", "march"), ("აპრილ", "april"),
    ("მაის", "may"), ("ივნის", "june"), ("ივლის", "july"), ("აგვისტო", "august"), ("სექტემბერ|სექტემბრ", "september"),
    ("ოქტომბერ|ოქტომბრ", "october"), ("ნოემბერ|ნოემბრ", "november"), ("დეკემბერ|დეკემბრ", "december"),
)]
_NUMBERS = {
    "პირველ": 1, "ერთ": 1, "ორ": 2, "სამ": 3, "ოთხ": 4, "ხუთ": 5, "ექვს": 6, "შვიდ": 7, "რვ": 8, "ცხრ": 9, "ათ": 10,
    "თერთმეტ": 11, "თორმეტ": 12, "ცამეტ": 13, "თოთხმეტ": 14, "თხუთმეტ": 15, "თექვსმეტ": 16, "ჩვიდმეტ": 17,
    "თვრამეტ": 18, "ცხრამეტ": 19, "ოც": 20, "ოცდაერთ": 21, "ოცდაორ": 22, "ოცდასამ": 23, "ოცდაოთხ": 24, "ოცდახუთ": 25,
    "ოცდაექვს": 26, "ოცდაშვიდ": 27, "ოცდარვ": 28, "ოცდაცხრ": 29, "ოცდაათ": 30, "ოცდათერთმეტ": 31, "ორმოც": 40,
    "ორმოცდახუთ": 45, "ორმოცდაათ": 50,
}
_WORD = re.compile("(" + "|".join(_NUMBERS) + ")(ა|ი|ის|ს|ზე|აზე)?")
_TOKEN = re.compile(r"\d+|[ა-ჰ]+|[a-z]+")
_TYPED = re.compile(r"(\d{4}-\d{2}-\d{2})?\s*((?:[01]\d|2[0-3]):[0-5]\d)?")  # from the website's date and time boxes
_AFTER = ("შემდეგ", "მერე")
_OCLOCK = {"საათი", "საათზე", "საათს", "საათ", "საათსა", "საათისთვის"}  # not საათამდე, საათიდან, საათის (შემდეგ)
_ENGLISH_LIMITS = {"after", "before", "until", "till", "from", "between", "by"}
MAX_AHEAD = timedelta(days=330)  # "25 December" said on 26 December is a misheard date, not next year's


def _number(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok) if len(tok) <= 2 else None
    m = _WORD.fullmatch(tok)
    return _NUMBERS[m[1]] if m else None


def _weekday(tok: str) -> tuple[int, str] | None:
    """(Monday = 0, the ending after the stem)."""
    for i, (ka, en) in enumerate(_WEEKDAYS):
        if tok == en:
            return i, ""
        if tok.startswith(ka):
            return i, tok[len(ka):]
    return (6, tok[len("კვირა"):]) if tok in ("კვირა", "კვირას") else None


def _date(d: int, m: int, y: int | None, today: date) -> date | None:
    """A date without a year is the next one to come."""
    try:
        if y:
            return date(y + 2000 if y < 100 else y, m, d)
        got = date(today.year, m, d)
        got = got if got >= today else date(today.year + 1, m, d)
        return got if got - today <= MAX_AHEAD else None
    except ValueError:
        return None


def _next_monthday(d: int, today: date) -> date | None:
    """"28 რიცხვში": the next 28th."""
    for k in range(3):
        y, m = divmod(today.year * 12 + today.month - 1 + k, 12)
        try:
            got = date(y, m + 1, d)
        except ValueError:
            continue
        if got >= today:
            return got
    return None


def _written_date(text: str, today: date) -> tuple[date | None, str] | None:
    """A date with a month or a day number, and the text without it (its numbers are not an hour)."""
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        return _date(int(m[3]), int(m[2]), int(m[1]), today), text.replace(m[0], " ")
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}|\d{2}))?\b(?!\s*-?\s*(?:საათ|ზე))", text)
    if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31:
        return _date(int(m[1]), int(m[2]), int(m[3]) if m[3] else None, today), text.replace(m[0], " ")
    toks = _TOKEN.findall(text)
    if any(t.startswith("რიცხვებ") for t in toks):  # "in the first days of January"
        return None, text
    month = next(((i, k) for i, t in enumerate(toks) for k, p in enumerate(_MONTHS) if p.fullmatch(t)), None)
    nth = next((i for i, t in enumerate(toks) if i and t.startswith("რიცხვ")), None)
    if month is None and nth is None:
        return None
    near = [month[0] - 1, month[0] + 1] if month else []  # "28 დეკემბერს", "december 28"
    if nth is not None:
        near.append(nth - 1)
    for i in near:
        n = _number(toks[i]) if 0 <= i < len(toks) else None
        if n and 1 <= n <= 31:
            rest = [t for k, t in enumerate(toks) if k != i and (month is None or k != month[0])]
            clock = re.findall(r"\d{1,2}[:.]\d{2}", text)
            got = _date(n, month[1] + 1, None, today) if month else _next_monthday(n, today)
            return got, " ".join([*clock, *rest])
    return None, text  # "in January": no day


def _find_day(text: str, today: date) -> tuple[date | None, str]:
    written = _written_date(text, today)
    if written:
        return written
    toks = _TOKEN.findall(text)
    pairs = list(zip(toks, toks[1:]))
    next_week = any((a.startswith(("მომავალ", "შემდეგ")) and b.startswith("კვირ")) or (a, b) == ("next", "week") for a, b in pairs)
    days: set[date] = set()
    for i, tok in enumerate(toks):
        prev, nxt = toks[i - 1] if i else "", toks[i + 1] if i + 1 < len(toks) else ""
        wd = _weekday(tok)
        if tok == "დღეს":
            if (_weekday(prev) or (0, "-"))[1] == "" or prev.startswith(("ხვალინდელ", "დღევანდელ", "ზეგინდელ")):
                continue  # "შაბათ დღეს" is "on Saturday"
            if prev and not (prev.isdigit() or prev.endswith("ზე") or _weekday(prev) or prev in ("და", "ან", "კი", "დილით", "საღამოს")):
                return None, text  # "ნებისმიერ დღეს", "სხვა დღეს": any day, another day
            days.add(today)
        elif tok in ("დღესვე", "ამაღამ", "today", "tonight") or tok.startswith("დღევანდელ"):
            days.add(today)
        elif tok in ("ხვალ", "ხვალვე", "ხვალისთვის", "tomorrow") or tok.startswith("ხვალინდელ"):
            days.add(today + timedelta(days=1))
        elif tok in ("ზეგ", "ზეგისთვის") or tok.startswith("ზეგინდელ"):
            days.add(today + timedelta(days=2))
        elif tok == "მაზეგ":
            days.add(today + timedelta(days=3))
        elif tok.startswith("ხვალ") or (tok in ("კვირის", "დღის", "თვის") and nxt in _AFTER):
            return None, text  # from / until / after tomorrow, after a week
        elif tok in ("დღეში", "კვირაში") and _number(prev):
            if i > 1 and _number(toks[i - 2]):  # "3-4 დღეში"
                return None, text
            days.add(today + timedelta(days=(_number(prev) or 0) * (7 if tok == "კვირაში" else 1)))
        elif wd and not (next_week and tok in ("კვირა", "კვირას")):
            index, ending = wd
            if ending not in _ON or (ending == "ის" and nxt in _AFTER):
                return None, text
            delta = (index - today.weekday()) % 7 or 7
            if next_week:
                delta = 7 - today.weekday() + index
            elif (prev.startswith(("მომავალ", "შემდეგ")) or prev == "next") and delta < 7 - today.weekday():
                return None, text  # "next Friday" said on a Monday: this week's or the one after?
            days.add(today + timedelta(days=delta))
    if days == {today, today + timedelta(days=7)}:
        days = {today}  # "today, Monday" said on a Monday
    return (days.pop() if len(days) == 1 else None), text  # "Monday or Tuesday": a person decides


def _find_clock(text: str) -> tuple[int, int] | None:
    if "აკლ" in text or "შორის" in text:  # "სამს აკლია ათი", "between 2 and 3": left to a person
        return None
    toks = _TOKEN.findall(text)
    hour, minute = None, 0
    limit = r"(?!\s*-?\s*(?:მდე|დან|ის\s|საათამდე|საათიდან|საათის\s))"
    written = {(int(h), int(m)) for h, m in re.findall(rf"\b(\d{{1,2}})[:.](\d{{2}})\b{limit}", text)}
    written |= {(int(h), int(m)) for h, m in re.findall(r"\b(\d{1,2}) (\d{2})\b(?=\s*-?\s*(?:ზე|საათზე))", text)}
    if len(written) > 1 or re.search(r"\d[:.]\d{2}\s*[-–—]\s*\d", text):  # two times, or from-to
        return None
    if written:
        hour, minute = written.pop()
        if hour > 23 or minute > 59:
            return None
    elif re.search(r"\d[:.]\d{2}", text):  # "15:00-მდე": until, not at
        return None
    for i, tok in enumerate(toks if hour is None else []):
        n = _number(tok)
        if n is None or not 1 <= n <= 24:
            continue
        prev = toks[i - 1] if i else ""
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if nxt == "ის" and i + 2 < len(toks):  # "2-ის ნახევარზე"
            nxt = toks[i + 2]
        half_to = nxt.startswith("ნახევ")  # "ორის ნახევარი" is 1:30
        if not (half_to or nxt in _OCLOCK or nxt.startswith("საათნახევ") or nxt in ("ზე", "am", "pm", "o") or prev == "at"
                or (not tok.isdigit() and tok.endswith("ზე")) or (tok.isdigit() and not nxt)):
            continue
        if _number(prev) or (prev in ("ან", "or") and i > 1 and _number(toks[i - 2])):  # "2-3 საათზე", "2 ან 3 საათზე"
            return None
        hour = n
        if half_to:
            hour, minute = (n - 1) or 12, 30
        elif nxt.startswith("საათნახევ"):  # "სამ საათნახევარზე"
            minute = 30
        elif nxt in _OCLOCK:
            for j in range(i + 2, min(i + 5, len(toks))):
                k = _number(toks[j])
                if toks[j].startswith("ნახევ"):
                    minute = 30
                elif k is not None and k < 60 and j + 1 < len(toks) and toks[j + 1].startswith("წუთ"):
                    minute = k
        break
    if hour is None:
        return None
    morning = "დილ" in text or "am" in toks or "morning" in toks
    evening = "საღამ" in text or "ღამე" in text or "ღამის" in text or "pm" in toks or "evening" in toks
    if hour == 24:
        hour = 0
    elif evening and 1 <= hour < 12:
        hour += 12
    elif not morning and 1 <= hour <= 7:  # nobody books 3 in the night
        hour += 12
    return hour, minute


def resolve(text: str | None, started_at: datetime | None) -> dict[str, str | None]:
    """{"day": "2026-12-28" | None, "clock": "13:00" | None}. started_at: when the call was (UTC, as in the database)."""
    low = " ".join((text or "").lower().split())
    typed = _TYPED.fullmatch(low)
    if typed:  # exactly as chosen by a person
        try:
            return {"day": date.fromisoformat(typed[1]).isoformat() if typed[1] else None, "clock": typed[2]}
        except ValueError:
            return {"day": None, "clock": typed[2]}
    toks = _TOKEN.findall(low)
    if started_at is None or _ENGLISH_LIMITS & set(toks):
        return {"day": None, "clock": None}
    local = started_at.replace(tzinfo=started_at.tzinfo or timezone.utc).astimezone(TBILISI)
    for i, tok in enumerate(toks):  # "ორ საათში": two hours from the call
        n = _number(toks[i - 1]) if i and tok == "საათში" else None
        if n and not (i > 1 and _number(toks[i - 2])):
            at = local + timedelta(hours=n)
            return {"day": at.date().isoformat(), "clock": at.strftime("%H:%M")}
    day, rest = _find_day(low, local.date())
    clock = _find_clock(rest)
    return {"day": day.isoformat() if day else None, "clock": f"{clock[0]:02d}:{clock[1]:02d}" if clock else None}
