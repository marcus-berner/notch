"""Chat size on each terminal row of the hover list (Marcus Dec 7).
Drawn offscreen, no window opens."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notch.state import NotchState, Terminal  # noqa: E402
from notch.ui import BUBBLE_LIST_W, NotchWindow  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
import notch_hook  # noqa: E402


def test_hook_reads_last_main_reply(tmp_path):
    rows = [
        {"type": "assistant", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 100,
                                                     "cache_creation_input_tokens": 20}}},
        {"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 999}}},
        {"type": "user", "message": {"content": "hi"}},
    ]
    f = tmp_path / "chat.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows), "utf-8")
    assert notch_hook.chat_tokens(f) == 125
    assert notch_hook.chat_tokens(tmp_path / "missing.jsonl") is None


@pytest.fixture(scope="module")
def win():
    app = QApplication.instance() or QApplication([])
    st = NotchState()
    st.update(terminals=[
        Terminal("a", "ai usage", "Showing chat size on the notch rows " * 3, "working", True, 81_519),
        Terminal("b", "club", "Sponsor deck", "done", True, 152_000),
        Terminal("c", "work", "RAID log", "idle", True, 0),
    ])
    w = NotchWindow(st)
    yield w
    w.deleteLater()
    app.processEvents()


def test_list_draws_with_sizes(win):
    img = QImage(BUBBLE_LIST_W + 40, 400, QImage.Format_ARGB32)
    p = QPainter(img)
    try:
        win.draw_bubble(p, "list", QRectF(0, 0, BUBBLE_LIST_W, 380))
    finally:
        p.end()
    assert set(win.row_rects) == {"a", "b", "c"}
    # compact button on the red row only, inside its row (Dec 7)
    assert set(win.compact_rects) == {"b"}
    assert win.row_rects["b"].contains(win.compact_rects["b"])
