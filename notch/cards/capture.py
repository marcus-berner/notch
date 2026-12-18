"""Alt+Space capture card and its done pill. Split out of ui.py Dec 18, the window class inherits it."""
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


class CaptureCard:
    def caption(self, p, r, text, align=Qt.AlignLeft):
        """Small grey capitals, Apple section header style (audit Dec 5)."""
        f = font(10, QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 0.8)
        p.setFont(f)
        p.setPen(SECONDARY)
        p.drawText(r, Qt.AlignVCenter | align, text.upper())

    # -- small drawing helpers
    # -- Brain capture card (Alt+Space, design 2 Card, Marcus Dec 5) ------------
    def cap_chips(self):
        """Chips under the typed line: area, date, then the file it lands in."""
        c = self.cap
        chips = [ch.text for ch in c.chips()[1:]]
        if c.where():
            chips.append(c.where().split(",")[0])
        return chips

    def cap_h(self):
        c, P = self.cap, OPEN_PAD
        if c.is_later():          # Send later line, time tiles and the chat row (Dec 6)
            return P + 26 + 12 + 2 * LATER_TILE + 6 + 12 + 16 + 4 + 26 + 12 + 16 + P - 2
        h = P + 26
        if self.cap_chips():
            h += 10 + 22
        if c.preview():
            h += 10 + 16
        rows = c.rows()
        if rows:
            h += 14 + len(rows) * CAP_ROW
        return h + 12 + 16 + P - 2

    def draw_cap(self, p, r):
        from ..capture.controller import KIND
        c = self.cap
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD
        self.cap_buttons = {}
        self.later_btns = {}
        if c.is_later():
            return self.draw_later_cap(p, r)
        tx, ty = x + P, y + P
        right = x + W - P

        # line 1, kind badge then the words with a blinking caret
        text, cur = c.text, c.cursor
        first = text.split(" ", 1)[0]
        if c.plan.kind != "search" and text.startswith(first + " "):
            cut = len(first) + 1
            text, cur = text[cut:], max(0, cur - cut)
            label, col = KIND[c.plan.kind]
            p.setFont(font(12, QFont.Bold))
            bw = QFontMetricsF(p.font()).horizontalAdvance(label) + 20
            badge = QRectF(tx, ty + 2, bw, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(badge, 11, 11)
            p.setPen(WHITE)
            p.drawText(badge, Qt.AlignCenter, label)
            tx += bw + 10
        elif text.strip():
            self.search_glyph(p, QRectF(tx, ty + 5, 16, 16))
            tx += 26
        self.draw_cap_text(p, tx, ty, right - tx - 4, text, cur, len(c.text) - len(text),
                           "Capture or search the Brain" if not c.text else "")
        cy = ty + 26

        # line 2, chips
        chips = self.cap_chips()
        if chips:
            cy += 10
            cx = x + P
            p.setFont(font(12))
            fm = QFontMetricsF(p.font())
            for t in chips:
                area = t.rstrip("?")
                dot = AREA_COLOR.get(area)
                w = fm.horizontalAdvance(t) + 20 + (12 if dot else 0)
                if cx + w > right:
                    break
                cr = QRectF(cx, cy, w, 22)
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(cr, 11, 11)
                tx2 = cx + 10
                if dot:
                    p.setBrush(QColor(dot))
                    p.drawEllipse(QPointF(tx2 + 3, cy + 11), 3.5, 3.5)
                    tx2 += 12
                p.setPen(MUTED if not t.endswith("?") else SECONDARY)
                p.drawText(QRectF(tx2, cy, w, 22), Qt.AlignVCenter | Qt.AlignLeft, t)
                cx += w + 8
            cy += 22

        # line 3, the exact line it will write
        pv = c.preview()
        if pv:
            cy += 10
            p.setFont(font(12))
            p.setPen(SECONDARY)
            self.text(p, QRectF(x + P, cy, W - P * 2, 16), pv)
            cy += 16

        # rows, a duplicate or search results, click or Enter opens in VS Code
        rows = c.rows()
        if rows:
            cy += 7
            p.fillRect(QRectF(x + P, cy, W - P * 2, 1), LINE)
            cy += 7
            for i, m in enumerate(rows):
                rr = QRectF(x + P - 8, cy, W - P * 2 + 16, CAP_ROW)
                self.cap_buttons[i] = rr
                if i == c.sel:
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawPath(squircle(rr, 10))
                p.setPen(Qt.NoPen)
                p.setBrush(YELLOW if c.dupe and c.plan.kind != "search" else BLUE)
                p.drawEllipse(QPointF(rr.x() + 14, rr.center().y()), 4, 4)
                p.setFont(font(11))
                p.setPen(SECONDARY)
                p.drawText(QRectF(rr.right() - 128, cy, 116, CAP_ROW), Qt.AlignVCenter | Qt.AlignRight,
                           QFontMetricsF(p.font()).elidedText(self.cap_source(m.path), Qt.ElideRight, 116))
                p.setFont(font(13))
                p.setPen(WHITE)
                body = m.text.lstrip("-# ").replace("[ ] ", "").replace("[x] ", "").replace("**", "")
                self.text(p, QRectF(rr.x() + 26, cy, rr.width() - 26 - 138, CAP_ROW), body)
                cy += CAP_ROW

        # hint line, on an empty card the four words in their own colours
        cy += 12
        p.setFont(font(12))
        if not c.text.strip() and not c.error:
            hx = x + P
            fm = QFontMetricsF(p.font())
            for word, kind in (("task", "task"), ("remind", "reminder"), ("log", "log"), ("idea", "idea")):
                p.setPen(QColor(KIND[kind][1]))
                p.drawText(QRectF(hx, cy, 80, 16), Qt.AlignVCenter | Qt.AlignLeft, word)
                hx += fm.horizontalAdvance(word) + 12
            p.setPen(SECONDARY)
            p.drawText(QRectF(hx, cy, right - hx, 16), Qt.AlignVCenter | Qt.AlignLeft, "or type to search")
            return
        p.setPen(RED if c.error else SECONDARY)
        self.text(p, QRectF(x + P, cy, W - P * 2, 16), c.hint())

    def draw_cap_text(self, p, tx, ty, avail, text, cur, offset, placeholder=""):
        """The typed line on the Alt+Space card, with the caret and the selection.
        text is what shows (the kind word or "later" cut off), offset is where it
        starts in cap.text. Keeps where each letter sits so a click or a drag
        can place the caret or select words (Marcus Dec 8)."""
        p.setFont(font(17, QFont.Bold))
        fm = QFontMetricsF(p.font())
        start = 0
        if placeholder:
            p.setPen(GREY)
            p.drawText(QRectF(tx + 6, ty, avail, 26), Qt.AlignVCenter | Qt.AlignLeft, placeholder)
            caret_x = tx - 1
        else:
            while start < cur and fm.horizontalAdvance(text[start:]) > avail:
                start += 1
            shown = text[start:]
            sel = self.cap.selection()
            if sel:                                   # soft blue behind the selected words
                a = max(0, min(len(shown), sel[0] - offset - start))
                b = max(0, min(len(shown), sel[1] - offset - start))
                xa, xb = tx + fm.horizontalAdvance(shown[:a]), tx + fm.horizontalAdvance(shown[:b])
                if b > a:
                    hl = QColor(BLUE)
                    hl.setAlphaF(0.38)
                    p.fillRect(QRectF(xa, ty + 2, min(xb, tx + avail) - xa, 23), hl)
            p.setPen(WHITE)
            p.drawText(QRectF(tx, ty, avail + 40, 26), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(shown, Qt.ElideRight, avail))
            caret_x = tx + fm.horizontalAdvance(text[start:cur])
        # where each gap between letters sits, for the mouse
        shown = "" if placeholder else text[start:]
        xs = [tx + fm.horizontalAdvance(shown[:i]) for i in range(len(shown) + 1)]
        self.cap_text_geo = (QRectF(tx - 8, ty - 4, avail + 16, 34), xs, offset + start)
        if not self.cap.selection() and (time.monotonic() - self.t0) % 1.0 < 0.6:
            p.fillRect(QRectF(caret_x + 1, ty + 4, 2, 19), BLUE)

    def cap_index_at(self, pos):
        """Index in cap.text for a mouse point on the typed line, None when off it."""
        geo = getattr(self, "cap_text_geo", None)
        if not geo or not geo[0].contains(pos):
            return None
        _, xs, base = geo
        if not xs:
            return base
        i = min(range(len(xs)), key=lambda k: abs(xs[k] - pos.x()))
        return base + i

    @staticmethod
    def cap_source(path):
        """Short name for where a line lives. Dated notes read as "Meeting, Dec 3"."""
        import re
        from datetime import date
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", path.stem)
        if not m:
            return path.stem
        d = date(int(m[1]), int(m[2]), int(m[3]))
        kind = {"Meetings": "Meeting", "Daily": "Daily", "Transcripts": "Chat",
                "Weekly": "Week"}.get(path.parent.name, path.parent.name)
        return f"{kind}, {d:%b} {d.day}"

    def draw_capdone(self, p, r):
        """Filed. The card shrinks to a pill with a green tick, then hides."""
        c = self.cap
        msg = c.flash if c else "Filed"
        p.setFont(font(12, QFont.Bold))
        tw = QFontMetricsF(p.font()).horizontalAdvance(msg)
        x0 = r.center().x() - (tw + 22) / 2
        pen = QPen(GREEN, 2.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        cy = r.center().y()
        path = QPainterPath()
        path.moveTo(x0 + 1, cy)
        path.lineTo(x0 + 5, cy + 4)
        path.lineTo(x0 + 13, cy - 5)
        p.drawPath(path)
        p.setPen(WHITE)
        p.drawText(QRectF(x0 + 22, r.y(), tw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, msg)

    def search_glyph(self, p, r):
        pen = QPen(SECONDARY, 2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(r.x() + 1, r.y() + 1, r.width() * 0.62, r.height() * 0.62))
        p.drawLine(QPointF(r.x() + r.width() * 0.58, r.y() + r.height() * 0.58),
                   QPointF(r.right() - 1, r.bottom() - 1))
