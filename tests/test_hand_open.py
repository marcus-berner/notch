"""Handoffs card, click a blurb to open it, Start and Copy (Marcus Dec 18)."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QFontDatabase, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch import ui  # noqa: E402
from notch.state import NotchState  # noqa: E402

AREA = ui.AREA_ORDER[0]    # first configured area, so the public copy with example areas passes too
TEXT = "/start ai. Notch handoff open, from a test.\nDone, nothing\nOpen\n1. " + "word " * 120


@pytest.fixture()
def win():
    app = QApplication.instance() or QApplication([])
    for f in (Path(__file__).resolve().parent.parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    st = NotchState()
    st.update(handoffs=[{"id": f"b{i}", "area": AREA, "title": f"t{i}", "text": TEXT} for i in range(4)])
    w = ui.NotchWindow(st)
    w.face, w.hover, w.open_area = "hand", "pill", AREA     # card open on Handoffs
    yield w
    w.deleteLater()
    app.processEvents()


def draw(w):
    W, (h, _) = w.hand_w(), w.hand_layout()
    img = QImage(int(W), int(h), QImage.Format_ARGB32)
    p = QPainter(img)
    w.draw_hand(p, QRectF(0, 0, W, h))
    p.end()
    return img, h


def test_row_opens_and_shows_buttons(win):
    draw(win)
    assert "hopen:b3" in win.buttons and "copy:b3" in win.buttons
    _, h0 = draw(win)
    win.press("hopen:b3")
    img, h1 = draw(win)
    assert win.hand_open == "b3" and h1 > h0
    assert "hstart:b3" in win.buttons and "copy:b3" in win.buttons
    assert h1 <= ui.WIN_H, "opened card must fit the window"
    img.save(str(Path(os.environ.get("TMPDIR", ".")) / "hand_open.png")) if os.environ.get("SAVE_PNG") else None


def test_start_emits_and_closes(win):
    got = []
    win.handoff.connect(lambda what, hid: got.append((what, hid)))
    win.press("hopen:b2")
    draw(win)
    win.press("hstart:b2")
    assert got == [("start", "b2")] and win.hand_open is None
    assert win.undo_info[1].startswith("Started")


def test_open_body_drops_start_line(win):
    body = win.hand_open_text({"text": TEXT})
    assert not body.startswith("/start") and body.startswith("Notch handoff open")


def test_wheel_scrolls_open_text_not_page(win):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    win.pill.mode = "hand"
    win.press("hopen:b3")
    draw(win)
    assert win.hand_scroll_max > 0
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, -120),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    win.wheelEvent(ev)
    assert win.face == "hand" and win.hand_scroll_to > 0
    for _ in range(60):                       # the glide reaches the target
        win.hand_scroll_step()
    assert abs(win.hand_scroll - win.hand_scroll_to) < 0.5
