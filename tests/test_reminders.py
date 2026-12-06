"""Reminders card logic, on copies of the files in a temp folder."""
from datetime import date

import pytest

from notch.reminders import (LineChanged, collect, due_date, parse_reminders, parse_tasks,
                             snoozed, swap_line, tail_group, ticked)

TODAY = date(2026, 12, 6)
REM = """# Reminders

Format is date, what to do, context.

- [x] 2026-11-10 | Old done one | ctx
- [ ] 2026-12-04 | Past due open | ctx
- [x] 2026-12-06 | Ticked by the recap today | ctx
- [ ] 2026-12-06 | Open today | ctx
- [ ] 2026-12-07 | Tomorrow one | ctx
- [ ] 2026-12-13 | Seven days out | ctx
- [ ] 2026-12-14 | Too far | ctx
- [ ] 2026-12-08 | No context at the end
- [ ] not a date | skip | ctx
"""
TASKS = """# Tasks

## RCIG
- [ ] Send the invite, draft in Ready for Review (rcig, due Sun Dec 6, moved by Marcus Dec 5, prep for: social Dec 9)
- [ ] Past one (career, due Fri Dec 4, batched with Cameron (EY) and Gio)
- [ ] Later one (cfa, due Thu Dec 17)
- [ ] No date (rcig, soon)
- [x] Done one (rcig, due Sun Dec 6)
- [ ] Bring back the Prep Guide (02 Workshop Nov 3/Old/v1.docx) once done (pega)
"""


def test_reminders_split():
    r = parse_reminders(REM, TODAY)
    assert [i["what"] for i in r["today"]] == ["Ticked by the recap today", "Open today"]
    assert r["today"][0]["done"] and not r["today"][1]["done"]
    assert [i["what"] for i in r["past"]] == ["Past due open"]
    assert [i["what"] for i in r["coming"]] == ["Tomorrow one", "No context at the end", "Seven days out"]


def test_hidden_today_line_drops():
    hide = {"- [x] 2026-12-06 | Ticked by the recap today | ctx"}
    assert [i["what"] for i in parse_reminders(REM, TODAY, hide)["today"]] == ["Open today"]


def test_tasks_due_today_or_earlier():
    t = parse_tasks(TASKS, TODAY)
    assert [i["what"] for i in t] == ["Past one", "Send the invite, draft in Ready for Review"]
    assert t[1]["area"] == "rcig" and t[0]["date"] == "2026-12-04"


def test_badge_count():
    c = collect(REM, TASKS, TODAY)
    assert c["count"] == 1 + 1 + 2          # open today, past due, two tasks


def test_tail_group_and_due():
    assert tail_group("a (b (c) d)") == ("a", "b (c) d")
    assert tail_group("no group") == ("no group", "")
    assert due_date("rcig, due Sun Dec 6", TODAY) == date(2026, 12, 6)
    assert due_date("x, due Jan 3", TODAY) == date(2027, 1, 3)       # nearest year
    assert due_date("x, due Thu Nov 26 morning", TODAY) == date(2026, 11, 26)
    assert due_date("rcig, December", TODAY) is None


def test_tick_and_snooze_text():
    assert ticked("- [ ] 2026-12-06 | a | b") == "- [x] 2026-12-06 | a | b"
    assert snoozed("- [x] 2026-12-06 | a | b", TODAY) == "- [ ] 2026-12-07 | a | b"
    assert snoozed("- [ ] 2026-12-01 | a | b", TODAY) == "- [ ] 2026-12-07 | a | b"


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_swap_line_touches_one_line_only(tmp_path, nl):
    f = tmp_path / "Reminders.md"
    f.write_bytes(REM.replace("\n", nl).encode("utf-8"))
    before = f.read_bytes()
    old = "- [ ] 2026-12-06 | Open today | ctx"
    swap_line(f, old, ticked(old))
    after = f.read_bytes()
    assert after == before.replace(old.encode(), ticked(old).encode(), 1)
    assert len(after) == len(before)
    assert not list(tmp_path.glob("*.notch-tmp"))


def test_swap_line_refuses_changed_line(tmp_path):
    f = tmp_path / "Tasks.md"
    f.write_text(TASKS, "utf-8")
    with pytest.raises(LineChanged):
        swap_line(f, "- [ ] a line someone else edited", "x")
    assert f.read_text("utf-8") == TASKS


def test_actions_on_copies(tmp_path, monkeypatch):
    """Tick, hide, snooze and undo through the real Reminders object, on copies."""
    import notch.reminders as R
    monkeypatch.setattr(R, "EVERY", 3600)
    rf, tf, hf = tmp_path / "Reminders.md", tmp_path / "Tasks.md", tmp_path / "hidden.json"
    rf.write_text(REM, "utf-8")
    tf.write_text(TASKS, "utf-8")
    r = R.Reminders(rf, tf, hf)
    msgs = []
    r.done.connect(msgs.append)
    task_line = "- [ ] Past one (career, due Fri Dec 4, batched with Cameron (EY) and Gio)"
    task = {"kind": "task", "line": task_line, "what": "Past one", "file": "tasks", "done": False}
    r._act("tick", task)
    assert task_line.replace("[ ]", "[x]", 1) in tf.read_text("utf-8")
    assert tf.read_text("utf-8").count("[x]") == 2
    r._act("undo", {})
    assert tf.read_text("utf-8") == TASKS                     # back byte for byte
    rem_line = "- [ ] 2026-12-04 | Past due open | ctx"
    r._act("snooze", {"kind": "rem", "line": rem_line, "what": "Past due open", "file": "reminders", "done": False})
    snoozed_line = [l for l in rf.read_text("utf-8").splitlines() if "Past due open" in l][0]
    assert snoozed_line.startswith("- [ ] ") and "| Past due open | ctx" in snoozed_line
    r._act("undo", {})
    assert rf.read_text("utf-8") == REM
    recap = "- [x] 2026-12-06 | Ticked by the recap today | ctx"
    r._act("tick", {"kind": "rem", "line": recap, "what": "Ticked by the recap today", "file": "reminders", "done": True})
    assert rf.read_text("utf-8") == REM                       # only hidden, the file is untouched
    assert recap in hf.read_text("utf-8")
    r._act("tick", {"kind": "task", "line": "- [ ] gone", "what": "gone", "file": "tasks", "done": False})
    assert msgs == ["Done, Past one", "Undone", "Tomorrow, Past due open", "Undone",
                    "Done, Ticked by the recap today", ""]


def test_task_tomorrow():
    from notch.reminders import snoozed_task
    line = "- [ ] Send the invite (rcig, due Sun Dec 6, moved by Marcus Dec 5, prep for: social Dec 9)"
    assert snoozed_task(line, TODAY) == line.replace("due Sun Dec 6", "due Mon Dec 7")
    nested = "- [ ] Past one (career, due Fri Dec 4, batched with Cameron (EY) and Gio)"
    assert "due Mon Dec 7, batched" in snoozed_task(nested, TODAY)
    assert snoozed_task("- [ ] no date (rcig)", TODAY) == "- [ ] no date (rcig)"


def test_task_tomorrow_on_copy(tmp_path):
    import notch.reminders as R
    rf, tf = tmp_path / "Reminders.md", tmp_path / "Tasks.md"
    rf.write_text(REM, "utf-8")
    tf.write_text(TASKS, "utf-8")
    r = R.Reminders(rf, tf, tmp_path / "h.json")
    msgs = []
    r.done.connect(msgs.append)
    line = "- [ ] Past one (career, due Fri Dec 4, batched with Cameron (EY) and Gio)"
    r._act("snooze", {"kind": "task", "line": line, "what": "Past one", "file": "tasks", "done": False})
    new = [l for l in tf.read_text("utf-8").splitlines() if l.startswith("- [ ] Past one")][0]
    assert "due Fri Dec 4" not in new and new.endswith("batched with Cameron (EY) and Gio)")
    r._act("undo", {})
    assert tf.read_text("utf-8") == TASKS
    assert msgs[0] == "Tomorrow, Past one" and msgs[1] == "Undone"
