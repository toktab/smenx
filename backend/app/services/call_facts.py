"""The five things the website shows about a call (name, reason, day, time, number), each with a color:

  green   sure: every listen of the recording heard the same (at least two of them worked), or a person confirmed it
  yellow  a person should listen: the listens differ, or the value could not be checked
  red     not understood, or never said
  checking  the note is being written, or the recording is being listened to right now

and the people list made from them: one row per person, with the visit they asked for last.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..models import CallNote
from .call_moments import number_digits
from .call_when import resolve

ORDER = ("name", "wants", "day", "time", "number")
MIN_LISTENS = 2  # one listen alone is never "sure"
_RANK = {"green": 0, "checking": 1, "yellow": 2, "red": 3}


def local_digits(number: str | None) -> str:
    """Digits without the country code, so +995599102030 and 599102030 are one person."""
    d = re.sub(r"\D", "", number or "")
    return d[3:] if len(d) == 12 and d.startswith("995") else d


def _whole_number(d: str) -> bool:
    d = local_digits(d)
    return len(d) == 9 or (len(d) == 10 and d.startswith("0"))


def _level(value: str, check: dict | None, busy: bool) -> str:
    if check is None and busy:
        return "checking"
    if not value:
        return "red"
    if not check or check.get("error") or not check.get("listens"):
        return "yellow"
    return _sure(check.get("agree") or 0, check["listens"], check)


def _sure(agree: int, listens: int, check: dict) -> str:
    if not agree:
        return "red"  # nobody heard this value in the recording
    if check.get("searched") and check.get("corrected_from") is not None:
        return "yellow"  # the note did not have it; found only by listening to the whole call
    return "green" if agree == listens and listens >= MIN_LISTENS else "yellow"


def _part(part: str, want: str | None, level: str, check: dict | None, at: datetime | None) -> str:
    """The day and the hour are listened to together; all can be sure of the day and not of the hour."""
    if not want:
        return "red"
    heard = [x for x in (check or {}).get("heard") or [] if not x.get("error")]
    if not heard:
        return level
    same = 0
    for x in heard:
        read = [resolve(words, at) for words in (x.get("value"), x.get("heard"))]  # its answer, else all it wrote down
        if any(r["day"] or r["clock"] for r in read):
            same += next((r[part] for r in read if r[part]), None) == want
        else:
            same += bool(x.get("agrees"))
    return _sure(same, len(heard), check or {})


def _number(c: CallNote, note: dict, check: dict | None, checked: dict, busy: bool) -> dict:
    if checked.get("number"):
        return {"value": re.sub(r"\D", "", checked["number"]["value"]), "level": "green"}
    nums = c.numbers or []
    typed = next((n["verified"] for n in nums if n.get("verified")), None)
    if typed:
        return {"value": re.sub(r"\D", "", typed), "level": "green"}
    value, _ = number_digits(note.get("callback_number"))
    if not value:  # the note missed it: the number heard again from the recording
        ear = next((n["ai_check"] for n in nums if n.get("ai_check")), None)
        if ear:
            value = ear["value"]
            check = ear
    if not value:
        shown = re.sub(r"\D", "", c.caller_number or "")
        if _whole_number(shown):  # not said, but the phone network showed it
            return {"value": shown, "level": "green"}
    level = _level(value, check, busy)
    if level == "green" and not _whole_number(value):
        level = "yellow"
    return {"value": value, "level": level}


def facts(c: CallNote, busy: bool = False) -> dict:
    """busy: the note or the check by ear is running."""
    note = c.note or {}
    verify = note.get("verify") or {}
    fields, checked = verify.get("fields") or {}, verify.get("checked") or {}

    def one(field: str, key: str) -> dict:
        value = str(note.get(key) or "").strip()
        return {"value": value, "level": "green" if checked.get(field) else _level(value, fields.get(field), busy)}

    when = one("time", "wanted_time")
    at = resolve(when["value"], c.started_at)
    level = when["level"]
    if level == "checking":
        day = clock = level
    elif when["value"] and not at["day"] and not at["clock"]:  # no date in it: the day shows the caller's own words
        day, clock = level if level == "red" or checked.get("time") else "yellow", "red"
    else:
        listened = None if checked.get("time") else fields.get("time")
        day, clock = (_part(k, at[k], level, listened, c.started_at) for k in ("day", "clock"))
    return {
        "name": one("name", "client_name"),
        "wants": one("wants", "wants"),
        "day": {"value": at["day"] or "", "level": day},
        "time": {"value": at["clock"] or "", "level": clock},
        "number": _number(c, note, fields.get("number"), checked, busy),
        "when_text": when["value"],  # the caller's own words
    }


def worst(f: dict) -> str:
    return max((f[k]["level"] for k in ORDER), key=_RANK.__getitem__)


def people(calls: list[tuple[CallNote, dict]]) -> list[dict]:
    """calls: (call, its facts), newest first. One row per person: the same number and the same name.
    A call without a name belongs to the newest person with that number. The row shows the newest call that
    has a visit time (calling again to move the visit replaces the old time), else the newest call."""
    groups: dict[tuple, list[tuple[CallNote, dict]]] = {}
    nameless: list[tuple[CallNote, dict]] = []
    for c, f in calls:
        name, number = " ".join(f["name"]["value"].lower().split()), local_digits(f["number"]["value"])
        if not name and not number:
            continue  # nobody to show; the call itself is on the Calls page
        if not name:
            nameless.append((c, f))
            continue
        groups.setdefault((number, name) if number else ("", name, c.id), []).append((c, f))
    for c, f in nameless:
        number = local_digits(f["number"]["value"])
        key = next((k for k in groups if k[0] == number), (number, ""))
        groups.setdefault(key, []).append((c, f))
    out = []
    for items in groups.values():
        items.sort(key=lambda x: x[0].id, reverse=True)
        c, f = next((x for x in items if x[1]["day"]["value"]), items[0])
        out.append({
            "call_id": c.id,
            "facts": f,
            "level": worst(f),
            "calls": [x[0].id for x in items],
            "last_call_at": items[0][0].started_at.isoformat() if items[0][0].started_at else None,
        })
    return out
