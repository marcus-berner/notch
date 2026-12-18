"""Today card, countdowns, agenda and the closed pill extras. Split out of ui.py Dec 18, the window class inherits it."""
import ctypes
from ctypes import wintypes
import json
import logging
import math
import os
import random
import time
from pathlib import Path

from PySide6.QtCore import QFileInfo, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QDrag, QFont, QFontMetricsF, QLinearGradient,
                           QBrush, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QWidget

from .. import areas as area_cfg
from .. import glass
from .. import look
from ..look import *  # noqa: F401,F403

log = logging.getLogger("notch")


class TodayCard:
    def today_h(self):
        t = self.state.d.today or {}
        files = len(t.get("files", [])[:3])
        rows = -(-len(t.get("countdowns", [])) // 3) or 1
        extra = (36 if t.get("journal", {}) is not None else 0) + (36 if t.get("night_row", True) else 0)
        extra += AGENDA_ROW if self.state.d.agenda is not None else 0     # next event row (Dec 8)
        return OPEN_PAD + 28 + rows * CD_ROW + 6 + extra + (22 + files * 24 if files else 0) + FOOT + 12

    def draw_today(self, p, r):
        """Today card. Countdown, journal, night jobs, speak to the Brain, recent
        files (Marcus Dec 5)."""
        from datetime import date
        self.buttons, self.slider = {}, None
        t = self.state.d.today or {}
        x, y, W, P = r.x(), r.y(), OPEN_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter, "Today")
        td = date.today()
        p.setPen(MUTED)
        p.setFont(font(12))
        p.drawText(QRectF(x + W - P - 120, y + P - 4, 120, 22), Qt.AlignVCenter | Qt.AlignRight,
                   f"{td:%a %b} {td.day}")
        cy = y + P + 28
        # next calendar event and its countdown, only with calendar_file set (Dec 8)
        ev = self.state.d.agenda
        if ev is not None:
            self.draw_agenda(p, ev, QRectF(x + P - 6, cy - 4, W - P * 2 + 12, AGENDA_ROW - 6), m)
            cy += AGENDA_ROW
        # countdowns, every big moment ahead, 3 across like Apple widgets (Marcus Dec 5)
        cds = t.get("countdowns") or []
        colw = (W - P * 2) / 3
        for i, (label, days) in enumerate(cds):
            cx, ry = x + P + (i % 3) * colw, cy + (i // 3) * CD_ROW
            p.setPen(WHITE)
            p.setFont(font(22, QFont.Bold))
            num = str(days)
            nw = QFontMetricsF(p.font()).horizontalAdvance(num)
            p.drawText(QRectF(cx, ry, nw + 4, 28), Qt.AlignVCenter, num)
            p.setPen(MUTED)
            p.setFont(font(11))
            p.drawText(QRectF(cx + nw + 5, ry + 4, colw - nw - 5, 22), Qt.AlignVCenter,
                       "today" if days == 0 else ("day" if days == 1 else "days"))
            p.setPen(GREEN)
            p.setFont(font(10, QFont.Bold))
            self.text(p, QRectF(cx, ry + 26, colw - 6, 14), label)
        cy += (-(-len(cds) // 3) or 1) * CD_ROW + 6
        # journal, two pills, hidden when no journal folder is set (Dec 8)
        j = t.get("journal", {})
        pw = (W - P * 2 - 8) / 2
        for i, k in enumerate(("am", "pm") if j is not None else ()):
            rr = QRectF(x + P + i * (pw + 8), cy, pw, 28)
            done = bool(j.get(k))
            if not done:
                self.buttons[f"journal:{k}"] = rr
            hov = rr.contains(m) and not done
            p.setPen(Qt.NoPen)
            p.setBrush(tint(34 if hov else 16))
            p.drawRoundedRect(rr, 14, 14)
            c = QPointF(rr.x() + 16, rr.center().y())
            if done:
                p.setPen(QPen(GREEN, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(QPointF(c.x() - 4, c.y()), QPointF(c.x() - 1, c.y() + 3))
                p.drawLine(QPointF(c.x() - 1, c.y() + 3), QPointF(c.x() + 4, c.y() - 3))
            else:
                p.setBrush(YELLOW)
                p.drawEllipse(c, 3.5, 3.5)
            p.setPen(MUTED if done else WHITE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(rr.adjusted(28, 0, 0, 0), Qt.AlignVCenter, f"{k.upper()} journal")
        if j is not None:
            cy += 36
        # night jobs switch, only with the night jobs add-on (Dec 8)
        on = t.get("night_on")
        if t.get("night_row", True):
            p.setPen(WHITE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(QRectF(x + P, cy, 160, 28), Qt.AlignVCenter, "Night jobs tonight")
            # (switch below, row is 28 tall like the pills)
            sw = QRectF(x + W - P - 40, cy + 4, 40, 22)
            self.buttons["night"] = sw.adjusted(-6, -4, 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN if on else (LINE if on is not None else dim(LINE, 120)))
            p.drawRoundedRect(sw, 11, 11)
            p.setBrush(PURE_W)
            p.drawEllipse(QPointF(sw.right() - 11 if on else sw.x() + 11, sw.center().y()), 9, 9)
            cy += 36
        # recent work files
        files = (t.get("files") or [])[:3]
        if files:
            self.caption(p, QRectF(x + P, cy + 2, 120, 16), "Recent")
            cy += 22
            for i, (name, _) in enumerate(files):
                rr = QRectF(x + P - 6, cy, W - P * 2 + 12, 24)
                self.buttons[f"file:{i}"] = rr
                hov = rr.contains(m)
                if hov:
                    p.setPen(Qt.NoPen)
                    p.setBrush(tint(22))
                    p.drawRoundedRect(rr, 7, 7)
                ext = name.rsplit(".", 1)[-1].lower()
                col = {"pptx": "#FF9F0A", "docx": "#0A84FF", "xlsx": "#30D158", "pdf": "#FF453A",
                       "md": "#BF5AF2", "html": "#64D2FF"}.get(ext, "#8E8E93")
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(x + P, cy + 7, 8, 10), 2, 2)
                p.setPen(WHITE if hov else MUTED)
                p.setFont(font(12))
                self.text(p, QRectF(x + P + 16, cy, W - P * 2 - 16, 24), name.rsplit(".", 1)[0])
                cy += 24

    # ---- next calendar event (Dec 8) -------------------------------------------
    def draw_agenda(self, p, ev, rr, m):
        """Title on top, time and countdown under it. Click opens the calendar file."""
        from datetime import datetime
        from ..agenda import when
        self.buttons["agenda"] = rr
        if rr.contains(m):
            p.setPen(Qt.NoPen)
            p.setBrush(tint(22))
            p.drawRoundedRect(rr, 8, 8)
        now = datetime.now()
        soon = not ev.all_day and (ev.start - now).total_seconds() <= SOON_MIN * 60
        p.setPen(Qt.NoPen)
        p.setBrush(GREEN if soon else BLUE)
        p.drawEllipse(QPointF(rr.x() + 10, rr.y() + 11), 3.5, 3.5)
        p.setPen(WHITE)
        p.setFont(font(12, QFont.Bold))
        self.text(p, QRectF(rr.x() + 20, rr.y() + 2, rr.width() - 26, 18), ev.title)
        p.setPen(GREEN if soon else MUTED)
        p.setFont(font(11))
        self.text(p, QRectF(rr.x() + 20, rr.y() + 18, rr.width() - 26, 16), when(ev, now))

    def soon_text(self):
        """Countdown for the closed pill, only in the last SOON_MIN minutes."""
        ev = self.state.d.agenda
        if ev is None or ev.all_day:
            return ""
        from datetime import datetime
        from ..agenda import countdown
        now = datetime.now()
        secs = (ev.start - now).total_seconds()
        return countdown(ev, now) if 0 < secs <= SOON_MIN * 60 else ""

    # ---- mic mute pill and toasts (Dec 8) ----------------------------------------
    def rest_extra(self):
        """Room at the right end of the closed pill for the meeting countdown and the muted mic."""
        w, s = 0, self.soon_text()
        if s:
            w += QFontMetricsF(font(12, QFont.Bold)).horizontalAdvance(s) + 10
        if self.state.d.mic_muted:
            w += 24
        return w

    def draw_rest_extra(self, p, r):
        right = r.right() - 10
        if self.state.d.mic_muted:
            self.mic_off(p, QRectF(right - 16, r.center().y() - 8, 16, 16))
            right -= 22
        s = self.soon_text()
        if s:
            p.setFont(font(12, QFont.Bold))
            p.setPen(YELLOW)
            tw = QFontMetricsF(p.font()).horizontalAdvance(s)
            p.drawText(QRectF(right - tw - 2, r.y(), tw + 4, 36), Qt.AlignVCenter | Qt.AlignRight, s)

    def set_countdowns(self):
        from datetime import date
        from ..today import COUNTDOWNS
        today = date.today().isoformat()
        return [c for c in self.cfg.get("countdowns", COUNTDOWNS) if c.get("date", "") >= today]
    # ---- clicks, see CLICKS in ui.py ------------------------------------
    def click_night(self):
        on = (self.state.d.today or {}).get("night_on")
        if on is not None:
            self.act.emit("night", "off" if on else "on")

    def click_file(self, i):
        files = (self.state.d.today or {}).get("files", [])
        if i < len(files):
            self.act.emit("file", files[i][1])
