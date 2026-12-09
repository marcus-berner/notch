"""Usage line on the Claude Code card (Marcus Dec 8). Session %, when the
session resets, and the week %. Drawn offscreen, no window opens."""
import json
import os
import time
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch import ui  # noqa: E402
from notch.claude import epoch, read_usage  # noqa: E402
from notch.state import NotchState, Terminal  # noqa: E402


def test_epoch_reads_iso_seconds_and_ms():
    iso = "2026-12-09T07:20:00.702362+00:00"
    want = datetime(2026, 12, 9, 7, 20, 0, 702362, tzinfo=timezone.utc).timestamp()
    assert epoch(iso) == pytest.approx(want)
    assert epoch(want) == pytest.approx(want)
    assert epoch(want * 1000) == pytest.approx(want)
    assert epoch(None) is None and epoch("junk") is None


def test_read_usage(tmp_path):
    f, now = tmp_path / "session.json", time.time()
    f.write_text(json.dumps({"pct": 67, "reset": now + 3600, "week": 58, "t": now}))
    assert read_usage(now, f) == (67, pytest.approx(now + 3600), 58)
    f.write_text(json.dumps({"pct": 67, "reset": now - 5, "week": 58, "t": now}))
    assert read_usage(now, f)[1] is None                 # a passed reset is dropped
    f.write_text(json.dumps({"pct": 67, "t": now - 7 * 3600}))
    assert read_usage(now, f) == (None, None, None)      # stale file
    assert read_usage(now, tmp_path / "none.json") == (None, None, None)


@pytest.fixture()
def win():
    app = QApplication.instance() or QApplication([])
    st = NotchState()
    reset = datetime(2026, 12, 9, 2, 20).timestamp()
    st.update(session_pct=67, usage={"reset": reset, "week": 58},
              terminals=[Terminal("a", "AI notch", "Usage line", "working")])
    w = ui.NotchWindow(st)
    yield w
    w.deleteLater()
    app.processEvents()


def test_usage_text(win):
    assert win.usage_parts() == ("Session 67%", "resets 2:20 am", "Week 58%")
    win.state.d.usage = {}
    assert win.usage_parts() == ("Session 67%", "", "")
    win.state.d.session_pct = None
    assert win.usage_parts() == ("", "", "")
    assert win.list_head() == ui.LIST_HEAD


def test_rows_move_down_for_the_line(win):
    assert win.list_head() == ui.LIST_HEAD + ui.USAGE_H
    img = QImage(ui.BUBBLE_LIST_W, 400, QImage.Format_ARGB32)
    p = QPainter(img)
    win.draw_bubble(p, "list", QRectF(0, 0, ui.BUBBLE_LIST_W, 400))
    p.end()
    usage_bottom = ui.LIST_HEAD - 6 + ui.USAGE_H
    assert win.row_rects["a"].top() + 4 >= usage_bottom   # first row starts below the line
