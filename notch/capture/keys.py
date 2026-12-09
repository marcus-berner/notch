"""Catches typing for the capture card.

The notch window never takes focus (it must not steal clicks from apps), so a
1x1 near invisible window takes the keyboard while the card is open and hands
every key to the Capture controller. Clicking anywhere else closes the card.
"""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from .controller import Capture

FLASH_MS = 1500


class KeyCatcher(QWidget):
    changed = Signal()          # redraw the card
    done = Signal()             # card closed

    def __init__(self, cap: Capture, inbox=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.cap = cap
        self.inbox = inbox
        self.toast = ("", 0.0)        # short line on the inbox card, like "Task added, Work"
        self.setWindowOpacity(0.01)
        self.setFixedSize(1, 1)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.flash_timer = QTimer(self, singleShot=True, interval=FLASH_MS, timeout=self.close_card)

    # ---------- open and close ----------
    def toggle(self, where=None):
        if self.cap.active and not self.cap.flash:
            self.close_card()
        else:
            self.open_card(where)

    def open_card(self, where=None):
        self.flash_timer.stop()
        self.cap.open()
        if where is not None:
            self.move(where)
        self.show()
        self.raise_()
        self.activateWindow()
        self._force_front()
        self.setFocus()
        self.changed.emit()

    def _force_front(self):
        """Windows only lets the app that got the last input take the front.
        The shortcut press counts, the thread input join covers the rest."""
        try:
            u, k = ctypes.windll.user32, ctypes.windll.kernel32
            hwnd = int(self.winId())
            fg = u.GetForegroundWindow()
            a = u.GetWindowThreadProcessId(fg, None)
            b = k.GetCurrentThreadId()
            if a and a != b:
                u.AttachThreadInput(a, b, True)
                u.SetForegroundWindow(hwnd)
                u.SetFocus(hwnd)
                u.AttachThreadInput(a, b, False)
            else:
                u.SetForegroundWindow(hwnd)
        except Exception:
            pass

    def close_card(self):
        self.flash_timer.stop()
        self.cap.close()
        self.cap.flash = ""
        self.hide()
        self.changed.emit()
        self.done.emit()

    def event(self, e):
        if e.type() == QEvent.WindowDeactivate and self.cap.active and not self.cap.flash:
            QTimer.singleShot(0, self.close_card)
        return super().event(e)

    def inputMethodEvent(self, e):       # emoji panel and accent keys
        if e.commitString():
            self.cap.insert(e.commitString())
            self.changed.emit()

    # ---------- inbox swipe keys ----------
    def say(self, text):
        import time
        self.toast = (text, time.monotonic())

    def inbox_key(self, k, ch):
        import os
        ib, c = self.inbox, self.cap
        it = ib.current()
        if k == Qt.Key_Backspace:                         # back to the capture line
            c.mode = "capture"
            c.reset()
            c.active = True
            return
        if ib.loading:
            return
        if (k in (Qt.Key_Left,) or ch in ("a", "e")) and it:
            ib.last_dir = 1
            ib.archive()
            self.say("Archived")
        elif (k in (Qt.Key_Right, Qt.Key_Space) or ch == "k") and it:
            ib.last_dir = -1
            ib.keep()
        elif ch == "t" and it:
            first = (it["who"] or "them").split()[0].strip('"')
            res = c.task_line(f"Reply to {first} about {it['subject']}", it["addr"])
            if res.ok:
                ib.last_dir = 1
                ib.archive()
                ib.undo_stack[-1] = ("task", it, ib.i - 1, res.path, res.line)
                self.say(res.message.replace("Filed to", "Task added,"))
            else:
                self.say(res.message)
        elif k in (Qt.Key_Return, Qt.Key_Enter) or ch == "o":
            if it and it.get("url"):
                os.startfile(it["url"])
                self.close_card()
        elif ch == "z" or (k == Qt.Key_Z):
            ib.last_dir = -1
            act = ib.undo()
            if act and act[0] == "task" and len(act) > 4:
                c.remove_line(act[3], act[4])
            self.say("Undone" if act else "Nothing to undo")
        elif ch == "r":
            ib.load()

    # ---------- keys ----------
    def keyPressEvent(self, e):
        c = self.cap
        if c.flash:
            return
        k, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        if k == Qt.Key_Escape:
            self.close_card()
            return
        if c.mode == "inbox":
            self.inbox_key(k, e.text().lower())
            self.changed.emit()
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            r = c.submit(force=bool(mods & Qt.ShiftModifier))
            if r == "close":
                self.close_card()
                return
            if r == "flash":
                self.flash_timer.start()
            if r == "inbox" and self.inbox is not None:
                c.mode = "inbox"
                self.inbox.load()
        elif c.is_later() and k in (Qt.Key_Left, Qt.Key_Right) and not (ctrl or shift):
            c.later_move(-1 if k == Qt.Key_Left else 1)               # quick times (Dec 6)
        elif c.is_later() and k in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Tab, Qt.Key_Backtab):
            c.later_chat_move(-1 if k in (Qt.Key_Up, Qt.Key_Backtab) else 1)
        elif k == Qt.Key_Tab or k == Qt.Key_Backtab:
            c.cycle_area()
        elif k == Qt.Key_Backspace:
            c.backspace(word=ctrl)
        elif k == Qt.Key_Delete:
            c.delete(word=ctrl)
        elif k == Qt.Key_Left:            # Shift selects, Ctrl jumps a word (Dec 8)
            c.move(-1, select=shift, word=ctrl)
        elif k == Qt.Key_Right:
            c.move(1, select=shift, word=ctrl)
        elif k == Qt.Key_Home:
            c.move(0, home=True, select=shift)
        elif k == Qt.Key_End:
            c.move(0, end=True, select=shift)
        elif k == Qt.Key_Down:
            c.select_row(1)
        elif k == Qt.Key_Up:
            c.select_row(-1)
        elif ctrl and k == Qt.Key_V:
            c.insert(QGuiApplication.clipboard().text())
        elif ctrl and k == Qt.Key_A:          # select all (Dec 8, was jump to end)
            c.select_all()
        elif ctrl and k == Qt.Key_C:
            if c.selected_text():
                QGuiApplication.clipboard().setText(c.selected_text())
        elif ctrl and k == Qt.Key_X:
            t = c.cut()
            if t:
                QGuiApplication.clipboard().setText(t)
        elif ctrl and k == Qt.Key_U:          # clear the line
            c.reset()
            c.active = True
        elif e.text() and e.text().isprintable() and not ctrl:
            c.insert(e.text())
        else:
            return
        self.changed.emit()
