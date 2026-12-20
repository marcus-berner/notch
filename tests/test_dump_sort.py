"""Alt+Space dump, the sorter, and the Short term and When free tabs (Marcus Dec 20)."""
import os
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NOTCH_SORTER"] = "off"          # never run claude.exe in tests

import pytest  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch.capture import sort  # noqa: E402
from notch.capture.brain import Brain  # noqa: E402
from notch.reminders import collect, parse_free, parse_short, since  # noqa: E402

SUN = date(2026, 12, 20)
AREAS = {
    "work": {"section": "## Work", "words": ["client", "deck"]},
    "life": {"section": "## Life", "words": ["gym", "bank"]},
}
CFG = {"brain_dir": "", "files": {"tasks": "Tasks.md", "reminders": "Reminders.md", "daily_dir": "Daily"},
       "areas": AREAS, "default_area": "life", "source_tag": "source Marcus notch", "log_suffix": ""}


@pytest.fixture
def brain(tmp_path):
    (tmp_path / "Tasks.md").write_text("# Tasks\n\n## Work\n\n## Life\n", encoding="utf-8")
    (tmp_path / "Reminders.md").write_text("# Reminders\n", encoding="utf-8")
    (tmp_path / "Short term.md").write_text("# Short term\n\n", encoding="utf-8")
    (tmp_path / "When free.md").write_text("# When free\n\n", encoding="utf-8")
    return Brain(dict(CFG, brain_dir=str(tmp_path)))


# ---- word rules, the fallback and the live guess ----
@pytest.mark.parametrize("line,kind", [
    ("send the client deck", "now"),
    ("call the bank fri", "reminder"),
    ("remind me to renew the passport", "reminder"),
    ("learn rust when bored", "free"),
    ("someday redo the gym plan", "free"),
    ("what if the notch read my texts", "idea"),
    ("sent the deck to the client", "log"),
])
def test_rules(line, kind):
    p = sort.rules(line, AREAS, SUN)
    assert p.kind == kind and p.dump and p.sorted_by == "rules"


def test_rules_reminder_keeps_date_and_drops_it_from_text():
    p = sort.rules("call the bank fri", AREAS, SUN)
    assert p.due == date(2026, 12, 25) and p.text == "Call the bank" and p.area == "life"


def test_rules_reminder_without_date_is_tomorrow():
    assert sort.rules("remind me to stretch", AREAS, SUN).due == date(2026, 12, 21)


# ---- reading Haiku's answer ----
def test_haiku_answer_used():
    ans = 'Sure {"kind": "task", "area": "work", "text": "Build the client deck", "date": "2027-01-04"}'
    p = sort.sort("build client deck jan 4", AREAS, SUN, ask=lambda _: ans)
    assert (p.kind, p.area, p.text, p.due, p.sorted_by) == ("task", "work", "Build the client deck",
                                                             date(2027, 1, 4), "haiku")


@pytest.mark.parametrize("ans", ["", "no idea", '{"kind": "banana", "text": "x"}', '{"kind": "now", "text": ""}'])
def test_bad_haiku_answer_falls_back(ans):
    p = sort.sort("learn rust when bored", AREAS, SUN, ask=lambda _: ans)
    assert p.sorted_by == "rules" and p.kind == "free"


def test_haiku_unknown_area_uses_rule_guess_and_now_drops_dates():
    ans = '{"kind": "now", "area": "space", "text": "Hit the gym", "date": "2026-12-20"}'
    p = sort.sort("hit the gym", AREAS, SUN, ask=lambda _: ans)
    assert p.area == "life" and p.due is None


def test_haiku_reminder_without_date_gets_tomorrow():
    p = sort.sort("x", AREAS, SUN, ask=lambda _: '{"kind": "reminder", "area": "life", "text": "Stretch", "date": null}')
    assert p.due == date(2026, 12, 21)


def test_prompt_lists_areas_and_today():
    t = sort.prompt("x", AREAS, SUN)
    assert "2026-12-20" in t and "- work: client, deck" in t


# ---- filing ----
def test_files_short_term_and_when_free(brain):
    p = sort.rules("send the client deck", AREAS, SUN)
    r = brain.file(p, SUN)
    assert r.ok and r.line == "- [ ] 2026-12-20 | Send the client deck | work"
    assert r.line in brain.short_term.read_text("utf-8")
    p = sort.rules("learn rust when bored", AREAS, SUN)
    r = brain.file(p, SUN)
    assert r.ok and r.line.startswith("- [ ] Learn rust when bored (life, source Marcus notch Dec 20)")
    assert r.line in brain.when_free.read_text("utf-8")


def test_controller_sort_and_file(brain, monkeypatch):
    from notch.capture.controller import Capture
    cap = Capture.__new__(Capture)
    cap.brain, cap.log, cap.last = brain, lambda *_: None, None
    told = []
    cap.sorted_cb = told.append
    ans = '{"kind": "free", "area": "work", "text": "Explore deck tools", "date": null}'
    res = cap.sort_and_file("explore deck tools", None, SUN, ask=lambda _: ans)
    assert res.ok and told == ["When free, Explore deck tools"] and cap.last[1] == res.line
    res = cap.sort_and_file("explore deck tools", "life", SUN, ask=lambda _: ans)   # Tab area wins
    assert "(life," in res.line


# ---- reading the two lists for the card ----
SHORT = """# Short term
- [ ] 2026-12-18 | Old one | club
- [ ] 2026-12-20 | New one | ai
- [ ] 2026-12-19 | Yesterday one | work
- [x] 2026-12-19 | Done one | work
"""
FREE = """# When free
## AI
- [ ] Try Codex for Astra (ai, Marcus Dec 20)
- [x] Done thing (ai)
"""


def test_since():
    assert since(SUN, SUN) == "" and since(date(2026, 12, 19), SUN) == "from yesterday"
    assert since(date(2026, 12, 18), SUN) == "from Dec 18"


def test_parse_short_rolls_over_oldest_first():
    items = parse_short(SHORT, SUN)
    assert [i["what"] for i in items] == ["Old one", "Yesterday one", "New one"]
    assert [i["since"] for i in items] == ["from Dec 18", "from yesterday", ""]
    assert items[0]["area"] == "club" and items[0]["file"] == "now"


def test_parse_free():
    items = parse_free(FREE)
    assert len(items) == 1 and items[0]["what"] == "Try Codex for Astra" and items[0]["area"] == "ai"


def test_collect_counts_short_term():
    r = collect("", "", SUN, short_text=SHORT, free_text=FREE)
    assert len(r["now"]) == 3 and len(r["free"]) == 1 and r["count"] == 3


# ---- the Tasks card, Short term on top, reminders under it, no When free ----
def test_tasks_card():
    from notch import ui
    from notch.state import NotchState
    app = QApplication.instance() or QApplication([])
    st = NotchState()
    rem = "- [ ] 2026-12-20 | Call the bank | life\n"
    st.update(reminders=collect(rem, "", SUN, short_text=SHORT, free_text=FREE))
    w = ui.NotchWindow(st)
    h, rows = w.rem_layout()
    whats = [r[1]["what"] for r in rows if r[0] == "row"]
    assert whats == ["Old one", "Yesterday one", "New one", "Call the bank"]
    assert [r[1] for r in rows if r[0] == "cap"] == ["Reminders"]
    img = QImage(600, 560, QImage.Format_ARGB32)
    p = QPainter(img)
    w.draw_rem(p, QRectF(0, 0, 500, 540))
    p.end()
    assert not any(k.startswith("rtab") for k in w.buttons)
    w.deleteLater()
    app.processEvents()


def test_tick_short_term_line(tmp_path):
    from notch.reminders import swap_line, ticked
    f = tmp_path / "Short term.md"
    f.write_text(SHORT, encoding="utf-8")
    item = parse_short(SHORT, SUN)[0]
    swap_line(f, item["line"], ticked(item["line"]))
    assert "- [x] 2026-12-18 | Old one | club" in f.read_text("utf-8")
