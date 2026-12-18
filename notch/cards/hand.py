"""Handoffs card, the Start row and opened blurbs. Split out of ui.py Dec 18, the window class inherits it."""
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


class HandCard:
    # -- Handoffs card: folded list of areas, one area open at a time
    def hand_groups(self):
        groups = {}
        for b in self.state.d.handoffs:
            groups.setdefault(b.get("area"), []).append(b)
        return [(a, groups[a]) for a in AREA_ORDER if a in groups]

    def hand_layout(self):
        """Card height and rows, each row (kind, data, y offset from the card top).
        kind is sec (area row) or blurb. Kept inside the window height."""
        P = OPEN_PAD
        groups = self.hand_groups()
        if self.open_area not in [a for a, _ in groups]:
            self.open_area = None
        open_set = {a for a, _ in groups} if self.hand_all else {self.open_area}
        ob = next((b for a, its in groups if a in open_set for b in its
                   if b.get("id") == self.hand_open), None)
        if ob is None:
            self.hand_open = None
        oh = self.hand_open_h(ob) if ob else HAND_ROW
        rows, y = [], P + HAND_HEAD
        self.sec_h = HAND_SEC
        if not groups:
            return P + HAND_HEAD + 40 + FOOT + 8, rows
        # the opened blurb takes its extra height first, the rest is shared
        avail = WIN_H - TOP - 4 - (P + HAND_HEAD + FOOT + 12) - (oh - HAND_ROW)
        n = len(groups)
        # open all (Marcus Dec 8) unfolds every area, else just the one clicked
        need = sum(len(its) * HAND_ROW + 4 for a, its in groups if a in open_set)
        # open areas get room for every blurb, the area rows shrink to make it
        self.sec_h = sec = max(22, min(HAND_SEC, (avail - need) // n))
        room = avail - n * sec
        # share the room, one blurb per open area per round, newest first
        take = {a: 0 for a, _ in groups if a in open_set}
        left = room
        while take and left >= HAND_ROW + 4:
            grew = False
            for a, its in groups:
                if a in take and take[a] < len(its):
                    extra = HAND_ROW + (4 if take[a] == 0 else 0)
                    if left >= extra:
                        take[a] += 1
                        left -= extra
                        grew = True
            if not grew:
                break
        for a, items in groups:
            rows.append(("sec", (a, items), y))
            y += sec
            if a in take:
                shown = list(reversed(items))[:max(1, take[a]) if a == self.open_area else take[a]]
                if ob is not None and ob in items and ob not in shown and shown:
                    shown[-1] = ob                      # keep the opened one in view
                for b in shown:
                    rows.append(("blurb", b, y))
                    y += oh if b is ob else HAND_ROW
                if take[a] or a == self.open_area:
                    y += 4
        return y + FOOT + 12, rows

    def hand_open_text(self, b):
        """Blurb body for the opened row, the /start line left out (the title says it)."""
        lines = (b.get("text") or "").splitlines()
        if lines and lines[0].startswith("/start"):
            first = lines[0].split(".", 1)
            lines[0] = first[1].strip() if len(first) > 1 else ""
        return "\n".join(l for l in lines if l.strip())

    def hand_open_h(self, b):
        """Height of an opened blurb, title, up to 10 lines of text, then the buttons."""
        w = self.hand_w() - OPEN_PAD * 2 - 17
        th = wrapped_h(font(11), w, self.hand_open_text(b), 10)
        return 6 + 20 + 4 + th + 10 + 26 + 8

    def hand_w(self):
        """Handoffs card grows wider once areas are open, so titles fit (Marcus Dec 8)."""
        return HAND_W_WIDE if (self.hand_all or self.open_area) else OPEN_W

    def hand_scroll_step(self):
        """Ease toward the target each frame, like iOS, a wheel notch glides (Dec 18)."""
        gap = self.hand_scroll_to - self.hand_scroll
        if abs(gap) < 0.5 or not self.hand_open:
            self.hand_scroll = self.hand_scroll_to if self.hand_open else 0.0
            self.hand_scroll_timer.stop()
        else:
            self.hand_scroll += gap * 0.25
        self.update()

    def draw_hand(self, p, r):
        """Handoffs card. Areas fold, one opens at a time. Click a blurb to open it
        (whole text, Start and Copy, Marcus Dec 18), or click copy on its row."""
        self.buttons, self.slider = {}, None
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD     # follows the card as it widens
        items = self.state.d.handoffs
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter | Qt.AlignLeft, "Handoffs")
        # Paste back, puts a copied blurb back on the card (Marcus Dec 14)
        tw = QFontMetricsF(p.font()).horizontalAdvance("Handoffs")
        p.setFont(font(11, QFont.Bold))
        pw = QFontMetricsF(p.font()).horizontalAdvance("Paste back")
        self.link(p, QRectF(x + P + tw + 10, y + P - 4, pw + 8, 22), "pasteback", "Paste back")
        p.setPen(WHITE)
        if items:
            self.badge(p, x + W - P, y + P + 7, str(len(items)))
        self.caption(p, QRectF(x + P, y + P + 22, 120, 14), "New chat")
        label_right = None
        if len(self.hand_groups()) > 1:        # Open all, Close all (Marcus Dec 8)
            m0 = QPointF(self.mapFromGlobal(QCursor.pos()))
            label = "Close all" if self.hand_all else "Open all"
            p.setFont(font(11, QFont.Bold))
            lw = QFontMetricsF(p.font()).horizontalAdvance(label)
            br = QRectF(x + W - P - lw - 4, y + P + 19, lw + 8, 20)
            self.link(p, br, "handall", label, m0)
            label_right = br.left() - 10       # Start label ends before it, no overlap
        self.draw_start_row(p, x, y + P + 40, W, P, label_right)
        h, rows = self.hand_layout()
        if not rows:
            p.setPen(MUTED)
            p.setFont(font(12))
            p.drawText(QRectF(x + P, y + P + HAND_HEAD, W - P * 2, 36), Qt.AlignCenter,
                       "Nothing waiting")
            return
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        for kind, data, oy in rows:
            ry = y + oy
            if ry + 20 > r.bottom() - FOOT:          # still growing, skip rows not shown yet
                break
            if kind == "sec":
                a, its = data
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, self.sec_h)
                self.buttons[f"sec:{a}"] = rect
                p.fillRect(QRectF(x + P, ry, W - P * 2, 1), FILL)
                if rect.contains(m):
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawRoundedRect(rect.adjusted(0, 2, 0, -2), 8, 8)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(AREA_COLOR.get(a, "#8E8E93")))
                p.drawEllipse(QRectF(x + P + 2, ry + self.sec_h / 2 - 3.5, 7, 7))
                p.setPen(WHITE)
                p.setFont(font(13, QFont.Bold))
                name = AREA_NAME.get(a, a)
                p.drawText(QRectF(x + P + 17, ry, 120, self.sec_h), Qt.AlignVCenter | Qt.AlignLeft, name)
                nw = QFontMetricsF(p.font()).horizontalAdvance(name)
                self.badge(p, x + P + 17 + nw + 8, ry + self.sec_h / 2, str(len(its)), left=True)
                self.chevron(p, x + W - P - 6, ry + self.sec_h / 2, self.hand_all or a == self.open_area)
            elif data.get("id") == self.hand_open:   # opened, whole blurb, Start and Copy (Dec 18)
                hid = data.get("id")
                oh = self.hand_open_h(data)
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, oh)
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 10, 10)
                tw = W - P * 2 - 17
                p.setPen(WHITE)
                p.setFont(font(12, QFont.Bold))
                self.text(p, QRectF(x + P + 17, ry + 6, tw, 20), data.get("title") or "Handoff")
                body = self.hand_open_text(data)
                p.setFont(font(11))
                p.setPen(SECONDARY)
                th = wrapped_h(p.font(), tw, body, 10)
                full = wrapped_h(p.font(), tw, body)
                self.hand_scroll_max = max(0.0, full - th)     # the wheel scrolls the rest (Dec 18)
                self.hand_scroll = min(self.hand_scroll, self.hand_scroll_max)
                self.hand_scroll_to = min(self.hand_scroll_to, self.hand_scroll_max)
                self.wrapped(p, QRectF(x + P + 17, ry + 30, tw, th), body, self.hand_scroll)
                if self.hand_scroll_max > 0:                   # thin scroll bar at the right edge
                    bar = max(18.0, th * th / full)
                    top = ry + 30 + (th - bar) * self.hand_scroll / self.hand_scroll_max
                    p.setPen(Qt.NoPen)
                    p.setBrush(GREY)
                    p.drawRoundedRect(QRectF(x + W - P + 1, top, 3, bar), 1.5, 1.5)
                by = ry + 30 + th + 10
                self.pill_buttons(p, x + P + 17, by, (("Start", f"hstart:{hid}", WHITE),
                                                      ("Copy", f"copy:{hid}", BLUE)), m)
                self.buttons[f"hopen:{hid}"] = QRectF(rect.x(), rect.y(), rect.width(), by - rect.y() - 2)
            else:
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, HAND_ROW)
                hov = rect.contains(m)
                if hov:
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)
                p.setFont(font(11))
                hint = "copy"                        # quick copy stays on the word, the row opens it
                hw = QFontMetricsF(p.font()).horizontalAdvance(hint)
                hr = QRectF(x + W - P - hw - 6, ry, hw + 12, HAND_ROW)
                self.buttons[f"copy:{data.get('id')}"] = hr
                self.buttons[f"hopen:{data.get('id')}"] = rect
                p.setPen((BLUE if hr.contains(m) else GREEN) if hov else GREY)
                p.drawText(QRectF(x + W - P - hw, ry, hw + 2, HAND_ROW), Qt.AlignVCenter, hint)
                p.setPen(WHITE if hov else MUTED)
                p.setFont(font(12))
                self.text(p, QRectF(x + P + 17, ry, W - P * 2 - 17 - hw - 8, HAND_ROW),
                          data.get("title") or "Handoff")

    def draw_start_row(self, p, x, y, W, P, label_right=None):
        """One tap starts a chat on an area, /start already typed (Marcus Dec 5).
        label_right keeps the Start label clear of Open all (Marcus Dec 8)."""
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        n = len(AREA_ORDER)
        if not n:                       # no areas set up yet (Dec 8)
            return
        step = (W - P * 2) / n
        hovered = None
        for i, a in enumerate(AREA_ORDER):
            c = QPointF(x + P + step * i + step / 2, y + 13)
            rect = QRectF(c.x() - 12, c.y() - 12, 24, 24)
            self.buttons[f"start:{a}"] = rect
            hov = rect.adjusted(-2, -2, 2, 2).contains(m)
            if hov:
                hovered = a
            col = QColor(AREA_COLOR.get(a, "#8E8E93"))
            col.setAlphaF(1.0 if hov else 0.22)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(c, 12, 12)
            p.setPen(PURE_K if hov else QColor(AREA_COLOR.get(a, "#FFFFFF")))
            p.setFont(font(9, QFont.Bold))
            p.drawText(rect, Qt.AlignCenter, START_LETTERS.get(a, a[:1].upper()))
        p.setPen(GREEN if hovered else GREY)
        p.setFont(font(11))
        lr = label_right if label_right is not None else x + W - P
        p.drawText(QRectF(x + P + 90, y - 18, max(0, lr - (x + P + 90)), 14), Qt.AlignVCenter | Qt.AlignRight,
                   f"Start {AREA_NAME.get(hovered, '')}" if hovered else "")
    # ---- clicks, see CLICKS in ui.py ------------------------------------
    def click_sec(self, a):
        if self.hand_all:                  # from open all, a click keeps just that area
            self.hand_all, self.open_area = False, a
        else:
            self.open_area = None if self.open_area == a else a
        self.relayout()

    def click_handall(self):
        self.hand_all = not self.hand_all
        if not self.hand_all:
            self.open_area = None
        self.relayout()

    def click_blurb(self, hid, verb, said):
        """Copy, or Start a new chat with the blurb typed in (Dec 18). Undo shows 4 s."""
        b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
        if b:
            label = f"{said} {AREA_NAME.get(b.get('area'), '')}, {b.get('title', '')}"
            self.undo_info = (hid, label, time.monotonic())
            self.hand_open = None
            self.handoff.emit(verb, hid)

    def click_hopen(self, hid):
        self.hand_open = None if self.hand_open == hid else hid
        self.hand_scroll = self.hand_scroll_to = 0.0
        self.relayout()
