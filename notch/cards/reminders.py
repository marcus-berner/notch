"""Reminders card, due, tasks and coming lists. Split out of ui.py Dec 18, the window class inherits it."""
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
from .kit import wrapped_h

log = logging.getLogger("notch")


class RemCard:
    def rem_w(self):
        """Reminders card grows wider while a line is opened (Marcus Dec 8)."""
        return REM_W_WIDE if self.rem_open else REM_W

    # -- Reminders card (Dec 6). Today and past due, tasks due, next 7 days.
    def rem_count(self):
        return (self.state.d.reminders or {}).get("count", 0)

    def rem_flash_on(self):
        return self.rem_flash and time.monotonic() - self.rem_flash[1] < REM_FLASH

    def rem_done(self, msg):
        """Called by the app when a tick or snooze lands, "" when it failed."""
        self.rem_flash = (msg, time.monotonic())
        self.update()
        QTimer.singleShot(int(REM_FLASH * 1000) + 50, self.update)

    def rem_badge(self, p, r):
        """Due count at the right end of the closed pill. Red when something is
        past due, yellow when it is only today's."""
        data = self.state.d.reminders or {}
        n = data.get("count", 0)
        late = bool(data.get("past")) or any(t["date"] < data.get("today_iso", "") for t in data.get("tasks", []))
        s = str(n) if n < 100 else "99"
        p.setFont(font(11, QFont.Bold))
        bw = max(18, QFontMetricsF(p.font()).horizontalAdvance(s) + 10)
        br = QRectF(r.right() - 9 - bw, r.center().y() - 9, bw, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(RED if late else YELLOW)
        p.drawRoundedRect(br, 9, 9)
        p.setPen(PURE_W if late else PURE_K)
        p.drawText(br, Qt.AlignCenter, s)

    def rem_open_h(self, item):
        """Height of an opened row, the whole line and its context wrapped, plus buttons."""
        w = self.rem_w() - OPEN_PAD * 2 - 15
        h = wrapped_h(font(12, QFont.Bold), w, item["what"], 5)   # 5 lines at most, buttons stay on the card
        if item.get("ctx"):
            h += 4 + wrapped_h(font(11), w, item["ctx"], 4)
        return 8 + h + 10 + 26 + 8

    def rem_layout(self):
        """Height and rows. Rows are (kind, item or caption, y offset, height)."""
        data = self.state.d.reminders or {}
        tab = self.rem_tab_now()
        if tab != "rem":                       # Short term and When free, one list each (Dec 20)
            return self.rem_list_layout(data.get(tab) or [], tab)
        due = (data.get("past") or []) + (data.get("today") or [])
        tasks, coming = data.get("tasks") or [], data.get("coming") or []
        lines = {i["line"] for i in due + tasks + coming}
        if self.rem_open not in lines:
            self.rem_open = None
        opened = self.rem_open is not None

        def build(caps):
            rows, y = [], OPEN_PAD + 30
            if not due and not tasks:
                rows.append(("empty", "Nothing due today", y, 34))
                y += 34
            groups = [("", due, "due"), ("Tasks", tasks, "tasks"), ("Coming up", coming, "coming")]
            for cap, its, k in groups:
                if not its:
                    continue
                shown = its[:caps[k]]
                if opened and self.rem_open not in {i["line"] for i in shown}:
                    hit = [i for i in its if i["line"] == self.rem_open]
                    shown = shown[:-1] + hit if hit else shown     # keep the opened one in view
                if cap:
                    y += 4
                    rows.append(("cap", f"{cap}  {len(its)}" if len(its) > len(shown) else cap, y, REM_CAP))
                    y += REM_CAP
                for i in shown:
                    h = self.rem_open_h(i) if i["line"] == self.rem_open else REM_ROW
                    rows.append(("row", i, y, h))
                    y += h
                if not cap and len(its) > len(shown):
                    rows.append(("more", f"{len(its) - len(shown)} more", y, 18))
                    y += 18
            return y + 6 + FOOT + 12, rows

        # an opened row can make the card too tall for the window. Trim the other
        # lists a row at a time, never the list holding the opened row (it used to
        # drop Coming up whole, so an opened Coming up row vanished, Marcus Dec 6)
        caps = dict(REM_MAX)
        home = next((k for k, its in (("due", due), ("tasks", tasks), ("coming", coming))
                     if any(i["line"] == self.rem_open for i in its)), None)
        h, rows = build(caps)
        for floor in (1, 0):
            for k in ("coming", "tasks", "due"):
                while h > WIN_H - 10 and k != home and caps[k] > floor:
                    caps[k] -= 1
                    h, rows = build(caps)
        if h > WIN_H - 10 and home:          # still too tall, the opened row's own list shrinks too
            caps[home] = 1
            h, rows = build(caps)
        return h, rows

    # -- tabs, Short term, Reminders, When free (Marcus Dec 20) -------------
    REM_TABS = (("now", "Short term"), ("rem", "Reminders"), ("free", "When free"))

    def rem_tab_now(self):
        return getattr(self, "rem_tab", "now")

    def rem_list_layout(self, items, tab):
        """Rows for the Short term or When free tab."""
        if self.rem_open not in {i["line"] for i in items}:
            self.rem_open = None
        cap = REM_MAX.get(tab, 10)
        rows, y = [], OPEN_PAD + 30
        if not items:
            msg = "Nothing short term, Alt+Space to add" if tab == "now" else "Nothing parked for a free hour"
            rows.append(("empty", msg, y, 34))
            y += 34
        shown = items[:cap]
        if self.rem_open and self.rem_open not in {i["line"] for i in shown}:
            shown = shown[:-1] + [i for i in items if i["line"] == self.rem_open]
        while True:
            rr, yy = list(rows), y
            for i in shown:
                h = self.rem_open_h(i) if i["line"] == self.rem_open else REM_ROW
                rr.append(("row", i, yy, h))
                yy += h
            if len(items) > len(shown):
                rr.append(("more", f"{len(items) - len(shown)} more", yy, 18))
                yy += 18
            h = yy + 6 + FOOT + 12
            if h <= WIN_H - 10 or len(shown) <= 1:
                return h, rr
            drop = next((k for k in range(len(shown) - 1, -1, -1) if shown[k]["line"] != self.rem_open), None)
            if drop is None:
                return h, rr
            shown = shown[:drop] + shown[drop + 1:]

    def rem_mark(self, item, today):
        """Dot colour, right side label, and whether it reads late, per kind."""
        from datetime import date
        area_col = QColor(AREA_COLOR.get(item.get("area"), "#FFD60A"))
        if item["kind"] == "now":
            return area_col, item.get("since", ""), bool(item.get("since"))
        if item["kind"] == "free":
            return area_col, area_cfg.default_name(item["area"]) if item.get("area") else "", False
        late, upcoming = item["date"] < today, item["date"] > today
        col = RED if late else GREY if upcoming else area_col if item["kind"] == "task" else YELLOW
        d = date.fromisoformat(item["date"])
        day = "today" if item["date"] == today else f"{d:%a}" if upcoming else f"{d:%b} {d.day}"
        return col, day, late

    def rem_tabs(self, p, x, y, W, P, m):
        """Segment row in the card head. The count shows after Short term and Reminders."""
        data = self.state.d.reminders or {}
        counts = {"now": len(data.get("now") or []), "rem": data.get("count", 0), "free": 0}
        tx = x + P
        for key, label in self.REM_TABS:
            on = key == self.rem_tab_now()
            p.setFont(font(13 if on else 12, QFont.Bold if on else QFont.Normal))
            text = label + (f"  {counts[key]}" if counts[key] else "")
            tw = QFontMetricsF(p.font()).horizontalAdvance(text)
            rect = QRectF(tx - 6, y + P - 6, tw + 12, 26)
            if on:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect, 9, 9)
            p.setPen(WHITE if on or rect.contains(m) else SECONDARY)
            p.drawText(QRectF(tx, y + P - 4, tw + 2, 22), Qt.AlignVCenter, text)
            self.buttons[f"rtab:{key}"] = rect
            tx += tw + 18

    def draw_rem(self, p, r):
        """Reminders card. Click a row to open it (whole line, context, Done and
        Tomorrow buttons), hover a closed row for quick done and tmrw (Marcus Dec 6)."""
        from datetime import date
        self.buttons, self.slider = {}, None
        data = self.state.d.reminders or {}
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD     # follows the card as it widens
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        self.rem_tabs(p, x, y, W, P, m)
        today = data.get("today_iso") or date.today().isoformat()
        self.rem_items = []
        for kind, item, oy, rh in self.rem_layout()[1]:
            ry = y + oy
            if ry + 18 > r.bottom() - FOOT:          # still growing, skip rows not shown yet
                break
            if kind == "empty":
                p.setPen(MUTED)
                p.setFont(font(12))
                p.drawText(QRectF(x + P, ry, W - P * 2, 28), Qt.AlignVCenter, item)
                continue
            if kind == "cap":
                self.caption(p, QRectF(x + P, ry + 2, 160, 16), item)
                continue
            if kind == "more":
                p.setPen(SECONDARY)
                p.setFont(font(11))
                p.drawText(QRectF(x + P + 15, ry, 160, 16), Qt.AlignVCenter, item)
                continue
            idx = len(self.rem_items)
            self.rem_items.append(item)
            is_open = item["line"] == self.rem_open
            rect = QRectF(x + P - 6, ry, W - P * 2 + 12, rh)
            hov = rect.contains(m)
            col, day, late = self.rem_mark(item, today)
            listy = item["kind"] in ("now", "free")      # Short term and When free rows
            if is_open:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 10, 10)
                p.setBrush(col)
                p.drawEllipse(QRectF(x + P + 2, ry + 8 + 5, 6, 6))
                tw = W - P * 2 - 15
                p.setFont(font(12, QFont.Bold))
                p.setPen(WHITE)
                th = wrapped_h(p.font(), tw, item["what"], 5)
                self.wrapped(p, QRectF(x + P + 15, ry + 8, tw, th), item["what"])
                cy = ry + 8 + th
                if item.get("ctx"):
                    p.setFont(font(11))
                    p.setPen(SECONDARY)
                    ch = wrapped_h(p.font(), tw, item["ctx"], 4)
                    self.wrapped(p, QRectF(x + P + 15, cy + 4, tw, ch), item["ctx"])
                    cy += 4 + ch
                # buttons, Done and Tomorrow, plus the day at the right
                by = cy + 10
                # every row has Tomorrow, tasks too (Marcus Dec 6)
                # Start opens a chat that does it, prompt copied too (Marcus Dec 8)
                acts = [("Start", f"rstart:{idx}", WHITE), ("Done", f"rtick:{idx}", GREEN),
                        ("Tomorrow", f"rsnooze:{idx}", BLUE)]
                if listy:                       # they roll over on their own, no Tomorrow
                    acts = acts[:2]
                self.pill_buttons(p, x + P + 15, by, acts, m)
                p.setFont(font(11))
                p.setPen(RED if late else SECONDARY)
                p.drawText(QRectF(x + W - P - 90, by, 90, 26), Qt.AlignVCenter | Qt.AlignRight, day)
                self.buttons[f"ropen:{idx}"] = QRectF(rect.x(), rect.y(), rect.width(), by - rect.y() - 2)
                continue
            if hov:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(QRectF(x + P + 2, ry + REM_ROW / 2 - 3, 6, 6))
            p.setFont(font(11))
            fm = QFontMetricsF(p.font())
            if hov:                                   # quick actions, the row itself opens it
                acts = [("tmrw", f"rsnooze:{idx}"), ("done", f"rtick:{idx}")]   # every row (Marcus Dec 6)
                if listy:
                    acts = acts[1:]
                ax = x + W - P
                for label, key in reversed(acts):
                    aw = fm.horizontalAdvance(label)
                    ar = QRectF(ax - aw - 4, ry, aw + 8, REM_ROW)
                    self.buttons[key] = ar
                    on = ar.contains(m)
                    p.setPen(GREEN if on and label == "done" else BLUE if on else MUTED)
                    p.drawText(QRectF(ax - aw, ry, aw + 2, REM_ROW), Qt.AlignVCenter, label)
                    ax -= aw + 12
                right = x + W - P - ax + 4
            else:
                lw = fm.horizontalAdvance(day)
                p.setPen(RED if late else SECONDARY)
                p.drawText(QRectF(x + W - P - lw, ry, lw + 2, REM_ROW), Qt.AlignVCenter, day)
                right = lw + 8
            self.buttons[f"ropen:{idx}"] = rect          # after the actions, so they win the click
            p.setFont(font(12))
            p.setPen(WHITE if hov else (SECONDARY if item.get("done") else MUTED))
            self.text(p, QRectF(x + P + 15, ry, W - P * 2 - 15 - right, REM_ROW), item["what"])
    # ---- clicks, see CLICKS in ui.py ------------------------------------
    def click_rem(self, kind, i):
        if i < len(self.rem_items):
            self.rem.emit(kind, self.rem_items[i])

    def click_ropen(self, i):
        if i < len(self.rem_items):
            line = self.rem_items[i]["line"]
            self.rem_open = None if self.rem_open == line else line
            self.relayout()

    def click_rtab(self, key):
        self.rem_tab, self.rem_open = key, None
        self.relayout()

    def click_rundo(self):
        self.rem.emit("undo", {})
        self.rem_flash = None
        self.update()
