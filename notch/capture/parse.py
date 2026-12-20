"""Turn one typed line into a plan: what kind of entry, which area, which date.

Pure functions, no files touched, so it is easy to test.

    task finish stats PS5 tue      -> task, courses, due Tue
    remind call Sam fri 10am        -> reminder, club, Fri 10 am
    log sent the sponsor memo        -> log line in today's note
    idea a fixed address for the TV  -> "Maybe, ..." in today's note
    anything else                    -> a dump, sorted by capture/sort.py (Marcus Dec 20,
                                        search dropped, Alt+Space is a pure dump)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

KINDS = {
    "task": "task", "t": "task", "todo": "task",
    "remind": "reminder", "r": "reminder", "reminder": "reminder",
    "log": "log", "l": "log",
    "idea": "idea", "i": "idea", "maybe": "idea",
    "now": "now", "free": "free", "bored": "free",
}

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_ALIASES = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTH_ALIASES = {"sept": 9, "january": 1, "february": 2, "march": 3, "april": 4,
                 "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
                 "november": 11, "december": 12}


@dataclass
class Plan:
    kind: str                     # task, reminder, log, idea, now, free, search (empty line only)
    text: str                     # the words left after dates and area are pulled out
    area: str | None = None
    area_from: str = "none"       # typed, guessed or none
    due: date | None = None
    time: str | None = None       # "10 am", "3:30 pm"
    raw: str = ""
    notes: list[str] = field(default_factory=list)
    dump: bool = False            # no kind word typed, the sorter picks the kind (Dec 20)
    sorted_by: str = ""           # rules or haiku


def fmt_day(d: date) -> str:
    """Tue Dec 8, the Brain's date style."""
    return f"{d.strftime('%a')} {d.strftime('%b')} {d.day}"


def fmt_short(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def _next_weekday(today: date, wd: int, force_next: bool = False) -> date:
    ahead = (wd - today.weekday()) % 7
    if ahead == 0 or force_next:
        ahead = ahead or 7
    return today + timedelta(days=ahead)


def _clean_time(h: int, m: int, ampm: str | None) -> str | None:
    if ampm:
        ampm = ampm.lower().replace(".", "")
        if not 1 <= h <= 12:
            return None
    else:
        if not 0 <= h <= 23:
            return None
        ampm = "am" if h < 12 else "pm"
        h = h % 12 or 12
    if m > 59:
        return None
    return f"{h} {ampm}" if m == 0 else f"{h}:{m:02d} {ampm}"


DATE_PATTERNS = [
    # in 3 days / in 2 weeks
    (r"\bin (\d{1,2}) (day|days|week|weeks)\b", "rel"),
    # dec 9 / december 9 / 9 dec
    (r"\b(" + "|".join(list(MONTHS) + list(MONTH_ALIASES)) + r")\.? (\d{1,2})(?:st|nd|rd|th)?\b", "md"),
    (r"\b(\d{1,2})(?:st|nd|rd|th)? (" + "|".join(list(MONTHS) + list(MONTH_ALIASES)) + r")\b", "dm"),
    # 12/9
    (r"\b(\d{1,2})/(\d{1,2})\b", "slash"),
    (r"\bnext week\b", "nextweek"),
    (r"\b(today|tonight|tmrw|tomorrow|tmr)\b", "word"),
    (r"\b(next )?(" + "|".join(DAY_ALIASES) + r")\b", "wd"),
]
TIME_PATTERNS = [
    r"\b(?:at )?(\d{1,2}):(\d{2}) ?(am|pm|a\.m\.|p\.m\.)?\b",
    r"\b(?:at )?(\d{1,2}) ?(am|pm|a\.m\.|p\.m\.)\b",
]


def _month(word: str) -> int:
    w = word.lower().rstrip(".")
    return MONTHS.get(w[:3]) if w[:3] in MONTHS else MONTH_ALIASES[w]


def _year_for(today: date, month: int, day: int) -> date | None:
    try:
        d = date(today.year, month, day)
    except ValueError:
        return None
    if d < today - timedelta(days=30):        # "jan 10" typed in December means next year
        d = date(today.year + 1, month, day)
    return d


def pull_date(text: str, today: date) -> tuple[date | None, str]:
    low = text.lower()
    for pat, kind in DATE_PATTERNS:
        m = re.search(pat, low)
        if not m:
            continue
        d = None
        if kind == "rel":
            n = int(m.group(1))
            d = today + timedelta(days=n * (7 if m.group(2).startswith("week") else 1))
        elif kind == "md":
            d = _year_for(today, _month(m.group(1)), int(m.group(2)))
        elif kind == "dm":
            d = _year_for(today, _month(m.group(2)), int(m.group(1)))
        elif kind == "slash":
            a, b = int(m.group(1)), int(m.group(2))
            if 1 <= a <= 12:
                d = _year_for(today, a, b)
        elif kind == "nextweek":
            d = _next_weekday(today, 0, force_next=True)
        elif kind == "word":
            w = m.group(1)
            d = today if w in ("today", "tonight") else today + timedelta(days=1)
        elif kind == "wd":
            # "fri" and "next fri" both mean the coming Friday, never today
            d = _next_weekday(today, DAY_ALIASES[m.group(2)], force_next=True)
        if d:
            text = text[:m.start()] + text[m.end():]
            # drop a dangling "on" / "by" / "due" left before the date
            text = re.sub(r"\b(on|by|due|for)\s*$", "", text.rstrip(), flags=re.I)
            return d, text
    return None, text


def pull_time(text: str) -> tuple[str | None, str]:
    for pat in TIME_PATTERNS:
        m = re.search(pat, text, flags=re.I)
        if not m:
            continue
        g = m.groups()
        if len(g) == 3:
            t = _clean_time(int(g[0]), int(g[1]), g[2])
        else:
            t = _clean_time(int(g[0]), 0, g[1])
        if t:
            return t, text[:m.start()] + text[m.end():]
    return None, text


def pull_area(text: str, areas: dict) -> tuple[str | None, str, str]:
    """Area typed as a word (work) or #work wins. Else guess from keywords."""
    for name in areas:
        m = re.search(rf"(?:^|\s)#?{re.escape(name)}(?=\s|$|[,.])", text, flags=re.I)
        if m and (m.group(0).strip().startswith("#") or _is_tag_position(text, m)):
            return name, (text[:m.start()] + text[m.end():]), "typed"
    low = " " + text.lower() + " "
    best, score = None, 0
    for name, spec in areas.items():
        s = sum(1 for w in spec.get("words", []) if re.search(rf"\b{re.escape(w)}\b", low))
        if s > score:
            best, score = name, s
    if best:
        return best, text, "guessed"
    return None, text, "none"


def _is_tag_position(text: str, m: re.Match) -> bool:
    """A bare area word counts as the area tag only at the very start or end of the line,
    so "fix the ai prompt" keeps its words but "ai fix the prompt" is tagged."""
    before = text[:m.start()].strip()
    after = text[m.end():].strip(" ,.")
    return before == "" or after == ""


def tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ,.-")
    return text[:1].upper() + text[1:] if text else text


def parse(line: str, areas: dict, today: date | None = None) -> Plan:
    today = today or date.today()
    raw = line.strip()
    if not raw:
        return Plan("search", "", raw=raw)
    first, _, rest = raw.partition(" ")
    kind = KINDS.get(first.lower())
    if not kind:
        from .sort import rules
        return rules(raw, areas, today)
    plan = Plan(kind, rest, raw=raw)
    if kind in ("task", "reminder"):
        plan.time, rest = pull_time(rest)
        plan.due, rest = pull_date(rest, today)
    plan.area, rest, plan.area_from = pull_area(rest, areas)
    plan.text = tidy(rest)
    if kind == "reminder" and not plan.due:
        plan.due = today + timedelta(days=1)
        plan.notes.append("no date typed, set to tomorrow")
    return plan
