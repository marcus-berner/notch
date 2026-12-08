"""week_report against made-up day files in a temp folder."""
import importlib.util
import json
from datetime import date
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "week_report", Path(__file__).resolve().parents[1] / "scripts" / "week_report.py")
wr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wr)


def put(tmp, d, areas, apps=None):
    (tmp / f"{d}.json").write_text(json.dumps({"areas": areas, "apps": apps or {}}), "utf-8")


def test_empty_week(tmp_path, monkeypatch):
    monkeypatch.setattr(wr, "DIR", tmp_path)
    assert "No tracked time" in wr.report(date(2026, 11, 30), today=date(2026, 12, 5))


def test_week_with_last_week(tmp_path, monkeypatch):
    monkeypatch.setattr(wr, "DIR", tmp_path)
    monkeypatch.setattr(wr, "NAMES", {"work": "Work", "school": "School", "club": "Club",
                                      "comms": "Email and chat", "break": "Breaks", "other": "Other"})
    put(tmp_path, "2026-11-23", {"school": 7200, "work": 3600})              # last Monday
    put(tmp_path, "2026-11-30", {"work": 10800, "comms": 1800}, {"code.exe": 10800})
    put(tmp_path, "2026-12-02", {"club": 5400, "break": 900}, {"chrome.exe": 6300})
    put(tmp_path, "2026-12-04", {"side": 999999})                            # after "today", ignored
    out = wr.report(date(2026, 12, 1), today=date(2026, 12, 3))
    assert out.startswith("Week of Nov 30 to Dec 6 so far")
    assert "Tracked 5.2h" in out and "up 2.2h on the same days last week" in out
    assert "- Work 3h" in out and "up 2h" in out
    assert "Dropped off since last week, School" in out
    assert "- Mon 3.5h, mostly Work, busiest" in out
    assert "Side" not in out
    assert "Other" not in out                       # nothing under a minute shows
    assert out.index("- code 3h") < out.index("- chrome 1.8h")


def test_hours():
    assert wr.hours(45 * 60) == "45m"
    assert wr.hours(3600) == "1h"
    assert wr.hours(5400) == "1.5h"
    assert wr.hours(12 * 3600) == "12h"
