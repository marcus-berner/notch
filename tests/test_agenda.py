"""Next calendar event (Dec 8). Made-up calendar lines in the same shapes as a
real markdown calendar, never the real file."""
from datetime import date, datetime

from notch import agenda as A

TODAY = date(2026, 12, 8)
CAL = """# Calendar

Links [[Now]]

## Today onward
Past days are in [[Calendar Archive 2026]] (moved Dec 7 2026). Move a day there once it has passed.
Later, Tue Dec 8, 10 to 10:30 am Team 1 practice call, 10:30 to 11 am Practice run with Sam (their time, Teams Dec 7), 8 to 10 min talk
Later, Wed Dec 9, Window offered 9 am to 3:30 pm Toronto. Course evaluations close (email Nov 25). 6:30 to 10:30 pm, End of term social hosted by us, 88 Main St
Later, Thu Dec 10, Midpoint with the client team, 15 min total, time not set (confirm)
Later, Sat Dec 12 6 to 8 pm, Stats final, WB 116. Tue Dec 15 9 am to 12 pm, Econ final, SF 2202
Later, Mon Dec 21 9:30 to 10:15 am Vancouver time, coffee with Pat, 609 Granville St
Later, Tue Jan 12 2027 after 9 am ET, Exam results release, prep before
Later, Thu Jan 21 to Sat Jan 23 2027, Hockey tournament, Kingston
Later, late Feb 2027, online judge training, date comes by email
- 2026-12-11 14:00 Dentist
- Free work blocks, Mon 1 to 3 pm, Tue before 9:30 am, Sun
- Outreach hour, every Thu 11 am to 12 pm, protected. Starts Thu Dec 10, skipped Dec 3
"""


def found():
    return {(e.start, e.title, e.all_day) for e in A.parse(CAL, TODAY)}


def test_timed_events_and_extra_pieces():
    ev = found()
    assert (datetime(2026, 12, 8, 10, 0), "Team 1 practice call", False) in ev
    assert (datetime(2026, 12, 8, 10, 30), "Practice run with Sam", False) in ev
    assert (datetime(2026, 12, 12, 18, 0), "Stats final", False) in ev
    assert (datetime(2026, 12, 15, 9, 0), "Econ final", False) in ev
    assert (datetime(2026, 12, 11, 14, 0), "Dentist", False) in ev


def test_time_sentence_uses_the_line_date():
    assert (datetime(2026, 12, 9, 18, 30), "End of term social hosted by us", False) in found()


def test_all_day_years_ranges_and_zones():
    ev = found()
    assert (datetime(2026, 12, 10), "Midpoint with the client team", True) in ev
    assert (datetime(2027, 1, 21), "Hockey tournament", True) in ev          # range end skipped
    assert (datetime(2026, 12, 21, 9, 30), "Coffee with Pat", False) in ev   # "Vancouver time" skipped
    assert (datetime(2027, 1, 12, 9, 0), "Exam results release", False) in ev


def test_junk_is_skipped():
    titles = {t for _, t, _ in found()}
    assert not any("min talk" in t or "judge training" in t or "work blocks" in t for t in titles)
    assert not any(t.startswith("Past days") or "Outreach" in t for t in titles)
    assert A.parse("", TODAY) == [] and A.parse(None, TODAY) == []
    assert A.parse("Later, Feb 30, nope\nrandom 25 to 30 things\n12:99 pm bad", TODAY) == []


def test_end_times():
    e = next(e for e in A.parse(CAL, TODAY) if e.title == "Team 1 practice call")
    assert e.end == datetime(2026, 12, 8, 10, 30)


def test_parse_time_rules():
    assert A.parse_time("11 to 1 pm lunch")[:2] == ((11, 0), (13, 0))
    assert A.parse_time("6:30 to 10:30 pm x")[:2] == ((18, 30), (22, 30))
    assert A.parse_time("12 pm noon")[0] == (12, 0)
    assert A.parse_time("12 am")[0] == (0, 0)
    assert A.parse_time("14:30 Gym")[0] == (14, 30)
    assert A.parse_time("8 to 10 min talk") is None
    assert A.parse_time("2027 plans") is None
    assert A.parse_time("9 amazing") is None


def test_year_is_the_nearest():
    ev = A.parse("Later, Jan 5, New year thing\nLater, Nov 30, Last week", TODAY)
    assert [e.start.date() for e in ev] == [date(2026, 11, 30), date(2027, 1, 5)]


def test_next_event_prefers_timed_and_live():
    ev = A.parse(CAL, TODAY)
    n = A.next_event(ev, datetime(2026, 12, 8, 9, 0))
    assert n.title == "Team 1 practice call"
    n = A.next_event(ev, datetime(2026, 12, 8, 10, 40))            # going on now
    assert n.title == "Practice run with Sam" and A.countdown(n, datetime(2026, 12, 8, 10, 40)) == "now"
    n = A.next_event(ev, datetime(2026, 12, 8, 12, 0))
    assert n.title == "End of term social hosted by us"
    only_all_day = A.parse("Later, Thu Dec 10, Midpoint", TODAY)
    assert A.next_event(only_all_day, datetime(2026, 12, 8, 12, 0)).title == "Midpoint"
    assert A.next_event([], datetime(2026, 12, 8)) is None


def test_countdown_and_when_text():
    e = A.Event(datetime(2026, 12, 8, 12, 10), "Club midpoint")
    now = datetime(2026, 12, 8, 10, 0)
    assert A.countdown(e, now) == "in 2h 10m"
    assert A.countdown(e, datetime(2026, 12, 8, 11, 25)) == "in 45m"
    assert A.countdown(e, datetime(2026, 12, 8, 10, 10)) == "in 2h"
    assert A.countdown(e, datetime(2026, 12, 6, 8, 10)) == "in 2d 4h"
    assert A.when(e, now) == "12:10 pm, in 2h 10m"
    assert A.when(e, datetime(2026, 12, 7, 12, 10)) == "Tue 12:10 pm, in 1d"
    day = A.Event(datetime(2026, 12, 10), "Midpoint", True)
    assert A.countdown(day, now) == "in 2d" and A.when(day, now) == "Thu Dec 10, in 2d"
    assert A.when(A.Event(datetime(2026, 12, 8), "X", True), now) == "Today, all day"
    assert "\u2014" not in A.when(e, now)


def test_read_file_missing(tmp_path):
    assert A.read_file(tmp_path / "none.md") == []
    p = tmp_path / "cal.md"
    p.write_text("Later, Fri Dec 11 3 pm, Coffee\n", "utf-8")
    assert [e.title for e in A.read_file(p, TODAY)] == ["Coffee"]


def test_config_key_unset_hides(tmp_path, monkeypatch):
    import json
    from notch import areas
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"areas": {}}), "utf-8")
    monkeypatch.setenv("NOTCH_CAPTURE_CONFIG", str(cfg))
    assert areas.config_dir("calendar_file") is None
    cfg.write_text(json.dumps({"calendar_file": str(tmp_path / "cal.md")}), "utf-8")
    assert areas.config_dir("calendar_file") == tmp_path / "cal.md"
