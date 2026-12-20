"""Capture card tests. Run from the notch folder with  python -m pytest tests"""
from datetime import date
from pathlib import Path

import pytest

from notch.capture.brain import Brain
from notch.capture.parse import parse

SAT = date(2026, 12, 5)   # a Saturday
CFG = {                   # a small made-up setup, so the tests never touch real notes
    "brain_dir": "",
    "files": {"tasks": "Tasks.md", "reminders": "Reminders.md", "daily_dir": "Daily"},
    "search_skip": ["Archive"],
    "areas": {
        "work":   {"section": "## Work",   "words": ["client", "deck", "report"]},
        "school": {"section": "## School", "words": ["exam", "paper", "midterm", "lecture"]},
        "life":   {"section": "## Life",   "words": ["gym", "flight", "bank", "doctor"]},
    },
    "default_area": "life",
    "source_tag": "source launcher",
    "log_suffix": "",
}


@pytest.fixture
def brain(tmp_path):
    (tmp_path / "Tasks.md").write_text(
        "# Tasks\n\n## Work\n- [ ] Send the client deck (work)\n\n## School\n- [ ] Study for the midterm (school)\n\n## Life\n", encoding="utf-8")
    (tmp_path / "Reminders.md").write_text("# Reminders\n\n- [ ] 2026-12-01 | old | ctx\n\n", encoding="utf-8")
    cfg = dict(CFG, brain_dir=str(tmp_path))
    return Brain(cfg)


def p(line, today=SAT):
    return parse(line, CFG["areas"], today)


def test_kinds():
    assert p("task buy milk").kind == "task"
    assert p("r call mom").kind == "reminder"
    assert p("log sent it").kind == "log"
    assert p("idea a thing").kind == "idea"
    assert p("where is the deck").kind == "now"          # no kind word is a dump now (Dec 20)
    assert p("where is the deck").dump
    assert p("now call mom").kind == "now" and not p("now call mom").dump
    assert p("free learn rust").kind == "free"


def test_weekday_never_today():
    assert p("task gym sat").due == date(2026, 12, 12)
    assert p("task gym tue").due == date(2026, 12, 8)
    assert p("task gym next tue").due == date(2026, 12, 8)


def test_dates():
    assert p("task pay rent dec 9").due == date(2026, 12, 9)
    assert p("task pay rent 9 dec").due == date(2026, 12, 9)
    assert p("task book flight jan 10").due == date(2027, 1, 10)
    assert p("task x tomorrow").due == date(2026, 12, 6)
    assert p("task x in 3 days").due == date(2026, 12, 8)
    assert p("task x next week").due == date(2026, 12, 7)


def test_time_and_text():
    plan = p("remind call the bank fri 10am")
    assert plan.due == date(2026, 12, 11)
    assert plan.time == "10 am"
    assert plan.text == "Call the bank"
    assert p("remind x at 3:30pm tue").time == "3:30 pm"


def test_reminder_defaults_to_tomorrow():
    assert p("remind water plants").due == date(2026, 12, 6)


def test_area_typed_and_guessed():
    plan = p("task school read chapter 4")
    assert (plan.area, plan.area_from, plan.text) == ("school", "typed", "Read chapter 4")
    plan = p("task finish the paper draft")
    assert (plan.area, plan.area_from) == ("school", "guessed")
    assert p("task #work fix it").area == "work"


def test_task_lands_in_its_section(brain):
    plan = p("task finish the paper tue")
    r = brain.file(plan, SAT)
    assert r.ok
    lines = brain.tasks.read_text().splitlines()
    i = lines.index("## School")
    assert lines[i + 2] == "- [ ] Finish the paper (school, due Tue Dec 8, source launcher Dec 5)"
    assert lines[i + 3] == ""          # blank line before the next heading is kept
    assert r.line_no == i + 3


def test_empty_section_and_missing_section(brain):
    brain.file(p("task renew passport"), SAT)        # no area words, goes to default life
    assert "- [ ] Renew passport (life, source launcher Dec 5)" in brain.tasks.read_text()


def test_reminder_appends(brain):
    brain.file(p("remind call the bank fri 10am"), SAT)
    last = brain.reminders.read_text().splitlines()[-1]
    assert last == "- [ ] 2026-12-11 | Call the bank at 10 am | life, added from the launcher Dec 5"


def test_log_and_idea_make_todays_note(brain):
    brain.file(p("log sent the client deck"), SAT)
    brain.file(p("idea a fixed address for the TV"), SAT)
    note = (brain.daily_dir / "2026-12-05.md").read_text().splitlines()
    assert "- Work, Sent the client deck" in note
    assert note.index("- Maybe, a fixed address for the TV") > note.index("## Thoughts")


def test_duplicate_found(brain):
    d = brain.find_duplicate(p("task send client deck"))
    assert d and "Send the client deck" in d.text
    assert brain.find_duplicate(p("task wash the car")) is None


def test_search(brain):
    hits = brain.search("midterm")
    assert hits and hits[0].path.name == "Tasks.md"
