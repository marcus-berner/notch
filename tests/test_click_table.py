"""Every card button has a row in the click table (Dec 18 cleanup)."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QFontDatabase, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch import ui  # noqa: E402
from notch.state import NotchState  # noqa: E402

SONG = {"play", "prev", "next", "like", "shuffle", "repeat", "share", "vol", "spotify", "lock"}


def keys_of(name):
    head, colon, _ = name.partition(":")
    return head + colon


def test_drawn_buttons_are_in_the_table():
    app = QApplication.instance() or QApplication([])
    for f in (Path(__file__).resolve().parent.parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    a = ui.AREA_ORDER[0]
    st = NotchState()
    st.update(handoffs=[{"id": "b1", "area": a, "title": "t", "text": "/start x. y\nbody"}],
              reminders={"today": [{"line": 1, "what": "w", "ctx": "c", "date": "2026-12-18",
                                    "kind": "task", "area": a}], "count": 1, "today_iso": "2026-12-18"})
    w = ui.NotchWindow(st)
    w.open_area, w.hand_open, w.rem_open = a, "b1", 1
    w.rem_tab = "rem"
    seen = set()
    for draw in (w.draw_hand, w.draw_rem, w.draw_today, w.draw_set, w.draw_later, w.draw_shelf):
        img = QImage(600, 560, QImage.Format_ARGB32)
        p = QPainter(img)
        draw(p, QRectF(0, 0, 500, 540))
        p.end()
        seen |= set(w.buttons)
    missing = {k for k in seen if keys_of(k) not in ui.CLICKS and k not in SONG and not k.startswith("shelf:")}
    assert not missing, f"buttons with no click table row {missing}"
    assert {"hopen:b1", "hstart:b1", "ropen:0", "rtick:0"} <= seen
    w.deleteLater()
    app.processEvents()
