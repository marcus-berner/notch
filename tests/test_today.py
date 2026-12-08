"""Today card folders from the config, hidden when unset (Dec 8)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from datetime import date  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from notch import today as T  # noqa: E402
from notch.state import NotchState  # noqa: E402
from notch.ui import NotchWindow  # noqa: E402


def test_unset_folders_hide(monkeypatch):
    monkeypatch.setattr(T, "JOURNAL", None)
    monkeypatch.setattr(T, "WORK", None)
    assert T.Today.journal() is None
    assert T.recent_files() == []


def test_set_folders_work(monkeypatch, tmp_path):
    monkeypatch.setattr(T, "JOURNAL", tmp_path)
    (tmp_path / f"{date.today().isoformat()}.md").write_text("# AM\n", "utf-8")
    assert T.Today.journal() == {"am": True, "pm": False}
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(T, "WORK", work)
    (work / "plan.docx").write_text("x", "utf-8")
    assert [n for n, _ in T.recent_files()] == ["plan.docx"]


def test_card_shrinks_without_journal_and_night_rows():
    QApplication.instance() or QApplication([])
    st = NotchState()
    w = NotchWindow(st)
    st.update(today={"countdowns": [("Trip", 3)], "journal": {"am": False, "pm": False},
                     "night_on": True, "files": [], "night_row": True})
    full = w.today_h()
    st.update(today={"countdowns": [("Trip", 3)], "journal": None, "night_on": None,
                     "files": [], "night_row": False})
    assert w.today_h() == full - 72
