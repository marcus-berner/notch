"""Next event on the Today card (Dec 8). Reads a plain markdown calendar file,
the one named by "calendar_file" in capture_config.json. Unset means the row
is hidden, so nothing here is tied to one person's notes.

Lines it understands (anything else is skipped, never an error):

    Later, Thu Dec 10 10 to 10:30 am, Weekly sync with Sam
    - Sat Dec 12 6 to 8 pm, Stats final, Room 116. Tue Dec 15 9 am, History final
    Tue Dec 8, 10 to 10:30 am Team practice call, 10:30 to 11 am Practice run
    2026-12-10 14:00 Dentist
    Thu Dec 10, Project check-in, time not set          (all day, no time)

A date opens a sentence (an optional "Later," or "around" in front is fine),
a time right after it makes a timed event, more "time title" pieces in the
same sentence are more events that day, and a sentence that opens with a time
belongs to the last date on that line. A year is optional, the nearest one
to today is used. Times need am or pm, or a 24 hour time like 14:30.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("notch")

MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DAY = r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+"
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?"
# optional "Later," style label, optional "around" or "on", optional weekday, then the date
_LEAD = r"^(?:[a-z]+,\s+)?(?:(?:around|on|by)\s+)?"
DATE_RE = re.compile(_LEAD + r"(?:" + _DAY + r")?" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?", re.I)
ISO_RE = re.compile(_LEAD + r"(\d{4})-(\d{2})-(\d{2})\b", re.I)
_T = r"(\d{1,2})(?::(\d{2}))?\s*(am\b|pm\b|a\.m\.|p\.m\.)?"
TIME_RE = re.compile(r"^(?:(?:at|from|after|starting)\s+)?" + _T
                     + r"(?:\s*(?:to|until|-|\u2013|\u2014)\s*" + _T + r")?(?![\d:])", re.I)
RANGE_RE = re.compile(r"^(?:to|through|until|-|\u2013)\s+(?:" + _DAY + r")?(?:" + _MON + r"\s+)?\d{1,2}\b(?:,?\s+\d{4}\b)?", re.I)
ZONE_RE = re.compile(r"^(?:[A-Z][a-z]+ time|[A-Z]{2,4}|UTC[+-]?\d*)$")
SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


@dataclass(frozen=True)
class Event:
    start: datetime          # midnight for an all day event
    title: str
    all_day: bool = False
    end: datetime | None = None


def _hour(h, mins, ampm):
    h, mins = int(h), int(mins or 0)
    if mins > 59:
        return None
    if ampm:
        if not 1 <= h <= 12:
            return None
        pm = ampm.lower().startswith("p")
        h = (h % 12) + (12 if pm else 0)
    elif h > 23:
        return None
    return h, mins


def parse_time(s):
    """(start, end, rest) for a time at the start of s, or None. end may be None."""
    m = TIME_RE.match(s)
    if not m:
        return None
    h1, m1, a1, h2, m2, a2 = m.groups()
    if not (a1 or a2):
        # no am or pm, only a 24 hour clock with minutes counts ("14:30"), never "8 to 10 min"
        if m1 is None or (h2 is not None and m2 is None):
            return None
    if h2 is not None and not (a2 or m2 is not None or a1):
        return None
    start_ampm = a1 or a2
    s1 = _hour(h1, m1, start_ampm)
    if s1 is None:
        return None
    e1 = _hour(h2, m2, a2 or a1) if h2 is not None else None
    if h2 is not None and e1 is None:
        return None
    if e1 is not None and not a1 and a2 and s1 > e1:
        s1 = _hour(h1, m1, "am" if a2.lower().startswith("p") else "pm")   # "11 to 1 pm" starts at 11 am
    return s1, e1, s[m.end():]


def _year(month, day, today, year=None):
    if year:
        return date(int(year), month, day)
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = date(y, month, day)
        except ValueError:
            continue
        if best is None or abs((d - today).days) < abs((best - today).days):
            best = d
    return best


def _title(s, rest_segments=()):
    """Short title from the text after the date or time."""
    s = s.strip().lstrip(",:;-\u2013\u2014 ").strip()
    s = RANGE_RE.sub("", s).lstrip(",:;- ").strip()
    parts = [s] + list(rest_segments)
    for part in parts:
        t = re.split(r"\s+\(|,|;|\.\s|\.$", part.strip(), maxsplit=1)[0]
        t = t.replace("[[", "").replace("]]", "").replace("**", "").strip(" .:-")
        if t and not ZONE_RE.match(t):
            if len(t) > 60:                          # whole words, the card trims the rest
                t = t[:60].rsplit(" ", 1)[0]
            return t[:1].upper() + t[1:]
    return ""


def _date_at(s, today):
    """(date, rest of the sentence) when s opens with a date, else None."""
    m = DATE_RE.match(s)
    if m:
        mon, day, year = m.groups()
        try:
            d = _year(MONTHS[mon.lower()[:3]], int(day), today, year)
        except (ValueError, KeyError):
            return None
        return (d, s[m.end():]) if d else None
    m = ISO_RE.match(s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), s[m.end():]
        except ValueError:
            return None
    return None


def _at(d, hm):
    return datetime(d.year, d.month, d.day, hm[0], hm[1])


def _timed(d, piece, after, out):
    """A "time title" piece makes an event on day d. True when it held a time."""
    t = parse_time(piece.strip())
    if not t:
        return False
    s1, e1, rest = t
    title = _title(rest, after)
    if title:
        start = _at(d, s1)
        end = _at(d, e1) if e1 else None
        if end and end <= start:
            end += timedelta(days=1)
        out.append(Event(start, title, False, end))
    return True


def parse(text, today=None):
    """Every event found in the calendar text, sorted by start. Never raises."""
    today = today or date.today()
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ">", "|")):
            continue
        line = re.sub(r"^[-*+]\s+(?:\[[ xX]\]\s+)?", "", line).replace("**", "")
        cur = None                                   # last date seen on this line
        for sent in SENT_RE.split(line):
            try:
                found = _date_at(sent, today)
                if found:
                    cur, rest = found
                    rest = RANGE_RE.sub("", rest.strip()).strip()
                    pieces = rest.split(",")
                    lead = next((x.strip() for x in pieces if x.strip()), "")
                    if not parse_time(lead):         # no time right after the date, all day
                        title = _title(rest, pieces[1:])
                        if title:
                            out.append(Event(datetime(cur.year, cur.month, cur.day), title, True))
                elif cur is not None:
                    pieces = sent.split(",")
                else:
                    continue
                for i, piece in enumerate(pieces):   # every "time title" piece, same day
                    _timed(cur, piece, pieces[i + 1:], out)
            except Exception:
                continue
    seen, uniq = set(), []
    for e in sorted(out, key=lambda e: (e.start, e.title)):
        k = (e.start, e.title.lower())
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return uniq

def next_event(events, now=None):
    """The event on now or next. Timed events first: one going on now, else the
    next to start. All day events only count when no timed one is ahead."""
    now = now or datetime.now()
    live = [e for e in events if not e.all_day and e.start <= now and e.end and now < e.end]
    if live:
        return live[0]
    ahead = [e for e in events if not e.all_day and e.start > now]
    if ahead:
        return min(ahead, key=lambda e: e.start)
    days = [e for e in events if e.all_day and e.start.date() >= now.date()]
    return min(days, key=lambda e: e.start) if days else None


def clock(dt):
    """10 am, 10:30 am."""
    h = dt.hour % 12 or 12
    return f"{h}{'' if dt.minute == 0 else f':{dt.minute:02d}'} {'am' if dt.hour < 12 else 'pm'}"


def countdown(ev, now=None):
    """in 2h 10m, in 45m, in 3d 4h, now, or today and tomorrow for all day events."""
    now = now or datetime.now()
    if ev.all_day:
        days = (ev.start.date() - now.date()).days
        return "today" if days <= 0 else "tomorrow" if days == 1 else f"in {days}d"
    if ev.start <= now:
        return "now"
    mins = int((ev.start - now).total_seconds() // 60) + (1 if (ev.start - now).total_seconds() % 60 else 0)
    if mins < 60:
        return f"in {mins}m"
    h, m = divmod(mins, 60)
    if h < 24:
        return f"in {h}h" + (f" {m}m" if m else "")
    d, h = divmod(h, 24)
    return f"in {d}d" + (f" {h}h" if h else "")


def when(ev, now=None):
    """Second line on the card, like Thu 10 am, in 1d 2h."""
    now = now or datetime.now()
    cd = countdown(ev, now)
    if ev.all_day:
        day = "" if ev.start.date() == now.date() else f"{ev.start:%a %b} {ev.start.day}, "
        return (day + cd) if day else "Today, all day"
    day = "" if ev.start.date() == now.date() else f"{ev.start:%a} "
    if cd == "now":
        return "Now" + (f", until {clock(ev.end)}" if ev.end else "")
    return f"{day}{clock(ev.start)}, {cd}"


def read_file(path, today=None):
    try:
        return parse(Path(path).read_text(encoding="utf-8", errors="replace"), today)
    except OSError:
        return []


class Agenda(QObject):
    """Reads the calendar file in the background and sends the next event."""
    changed = Signal(object)          # Event or None
    EVERY = 30

    def __init__(self, path):
        super().__init__()
        self.path = Path(path) if path else None
        self.events, self.sig = [], None
        if self.path:
            threading.Thread(target=self._loop, daemon=True, name="agenda").start()

    def _loop(self):
        while True:
            try:
                st = self.path.stat()
                sig = (st.st_mtime, st.st_size, date.today())
                if sig != self.sig:
                    self.sig = sig
                    self.events = read_file(self.path)
                    log.info("calendar read, %d events", len(self.events))
                self.changed.emit(next_event(self.events))
            except FileNotFoundError:
                self.changed.emit(None)
            except Exception:
                log.exception("calendar")
            time.sleep(self.EVERY)
