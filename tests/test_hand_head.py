"""Handoffs card head, drawn offscreen (no window opens).
Hovering an area circle shows "Start <area>". That label must never touch
Open all / Close all or the NEW CHAT caption (Marcus Dec 8, it sat on top
of Open all when he hovered Club)."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QFontDatabase, QFontMetricsF, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch import ui  # noqa: E402
from notch.state import NotchState  # noqa: E402


class Spy:
    """Passes every call to the real painter, notes each drawText box."""

    def __init__(self, p):
        self.p, self.texts = p, []

    def __getattr__(self, name):
        return getattr(self.p, name)

    def drawText(self, *a):
        if len(a) == 3 and isinstance(a[0], QRectF) and a[2]:
            r, flags, text = a
            w = QFontMetricsF(self.p.font()).horizontalAdvance(text)
            if flags & Qt.AlignRight:
                left = r.right() - w
            elif flags & Qt.AlignHCenter:
                left = r.center().x() - w / 2
            else:
                left = r.left()
            self.texts.append((text, left, left + w))
        return self.p.drawText(*a)


@pytest.fixture(scope="module")
def win():
    app = QApplication.instance() or QApplication([])
    for f in (Path(__file__).resolve().parent.parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))      # the real fonts, as app.py loads them
    st = NotchState()
    st.update(handoffs=[{"id": f"b{i}", "area": a, "title": "t", "text": "x"}
                        for i, a in enumerate(ui.AREA_ORDER)])
    w = ui.NotchWindow(st)
    yield w
    w.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("hand_all", [False, True])
def test_start_label_clear_of_open_all(win, hand_all, monkeypatch):
    win.hand_all, win.open_area = hand_all, None
    W = win.hand_w() if hasattr(win, "hand_w") else (ui.HAND_W_WIDE if hand_all else ui.OPEN_W)
    r = QRectF(0, 0, W, 400)
    img0 = QImage(int(W), 400, QImage.Format_ARGB32)
    p0 = QPainter(img0)
    win.draw_hand(p0, r)                     # fills buttons
    p0.end()
    for a in ui.AREA_ORDER:
        c = win.buttons[f"start:{a}"].center()
        monkeypatch.setattr(win, "mapFromGlobal", lambda _p, c=c: QPointF(c))
        img = QImage(int(W), 400, QImage.Format_ARGB32)
        p = QPainter(img)
        spy = Spy(p)
        win.draw_hand(spy, r)
        p.end()
        boxes = {t: (lo, hi) for t, lo, hi in spy.texts}
        label = f"Start {ui.AREA_NAME[a]}"
        btn = "Close all" if hand_all else "Open all"
        assert label in boxes and btn in boxes, (a, list(boxes))
        assert boxes[label][1] + 4 <= boxes[btn][0], (a, boxes[label], boxes[btn])
        assert boxes[label][0] >= boxes["NEW CHAT"][1] + 4, (a, boxes[label], boxes["NEW CHAT"])
