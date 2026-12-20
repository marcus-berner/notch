"""Reminders card layout, drawn offscreen (no window opens).
Every row must stay on the card when clicked open (Marcus Dec 6, an opened
Coming up row used to vanish)."""
import os
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch.reminders import collect  # noqa: E402
from notch.state import NotchState  # noqa: E402
from notch.ui import WIN_H, NotchWindow  # noqa: E402

TODAY = date(2026, 12, 6)
LONG = "with a long note that runs on " * 12
REM = "\n".join([
    "- [x] 2026-12-06 | Heads up, submit the form tomorrow | " + LONG,
    "- [ ] 2026-12-04 | Past due one | ctx",
    "- [ ] 2026-12-07 | Coming one, " + LONG + " | " + LONG,
    "- [ ] 2026-12-08 | Coming two | ctx",
    "- [ ] 2026-12-09 | Coming three | ctx",
])
TASKS = "\n".join(f"- [ ] Task {n} {LONG} (club, due Fri Dec 4, {LONG})" for n in range(6))


@pytest.fixture(scope="module")
def win():
    app = QApplication.instance() or QApplication([])
    st = NotchState()
    st.update(reminders=collect(REM, TASKS, TODAY))
    w = NotchWindow(st)
    w.rem_tab = "rem"          # the card opens on Short term since Dec 20
    yield w
    w.deleteLater()
    app.processEvents()


def test_every_opened_row_stays_and_fits(win):
    data = win.state.d.reminders
    for k in ("today", "past", "tasks", "coming"):
        for it in data[k]:
            win.rem_open = it["line"]
            h, rows = win.rem_layout()
            assert any(r[0] == "row" and r[1]["line"] == it["line"] for r in rows), (k, it["what"][:30])
            assert h <= WIN_H - 10, (k, h)


def test_closed_card_lists_all_groups(win):
    win.rem_open = None
    kinds = [r[1] for r in win.rem_layout()[1] if r[0] == "cap"]
    assert any(c.startswith("Tasks") for c in kinds) and any(c.startswith("Coming up") for c in kinds)
