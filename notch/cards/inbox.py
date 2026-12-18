"""Inbox swipe card. Split out of ui.py Dec 18, the window class inherits it."""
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


class InboxCard:
    def draw_inbox(self, p, r, it, live=True):
        """Inbox swipe card. One email, keys along the bottom. The header stays
        still while the email under it slides (only the live face draws it)."""
        from ..inbox import when_text
        ib = self.inbox
        x, y, W, P = r.x(), r.y(), CAP_W, OPEN_PAD
        x = r.center().x() - W / 2
        right = x + W - P
        if live:
            e = 1 - (1 - self.pill.fade) ** 3
            p.save()
            p.translate(-36 * self.pill.slide * (1 - e), 0)     # cancel the slide for the header
            self.caption(p, QRectF(x + P, y + P - 2, 120, 16), "Inbox")
            p.setFont(font(12))
            p.setPen(SECONDARY)
            info = "Loading" if ib.loading else f"{ib.left()} left" + (f" · {ib.done_count} cleared" if ib.done_count else "")
            toast = self.keys.toast if self.keys else ("", 0.0)
            if toast[0] and time.monotonic() - toast[1] < 2.0:      # Archived, Task added, in the header
                p.setFont(font(12, QFont.Bold))
                p.setPen(GREEN)
                info = toast[0]
            p.drawText(QRectF(right - 300, y + P - 2, 300, 16), Qt.AlignVCenter | Qt.AlignRight, info)
            total = max(1, len(ib.items))               # thin progress line for this round
            p.fillRect(QRectF(x + P, y + P + 20, W - P * 2, 2), LINE)
            p.fillRect(QRectF(x + P, y + P + 20, (W - P * 2) * min(1.0, ib.i / total), 2), GREEN)
            p.restore()

        if not it:
            cy = r.y() + 44
            p.setFont(font(20, QFont.Bold))
            p.setPen(WHITE)
            msg = "Loading your inbox" if ib.loading else (ib.status or "Inbox zero")
            done = not ib.loading and msg == "Inbox zero"
            fm = QFontMetricsF(p.font())
            tw = fm.horizontalAdvance(msg)
            sx = r.center().x() - (tw + (30 if done else 0)) / 2
            if done:
                pen = QPen(GREEN, 3)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                path = QPainterPath()
                path.moveTo(sx + 2, cy + 22)
                path.lineTo(sx + 8, cy + 28)
                path.lineTo(sx + 20, cy + 14)
                p.drawPath(path)
                sx += 30
                p.setPen(WHITE)
            p.drawText(QRectF(sx, cy + 6, tw + 4, 30), Qt.AlignVCenter | Qt.AlignLeft, msg)
            p.setFont(font(12))
            p.setPen(SECONDARY)
            sub = (f"{ib.done_count} cleared this round · Z undoes the last one" if ib.done_count
                   else "R reloads · Backspace goes back to capture")
            p.drawText(QRectF(x, cy + 48, W, 18), Qt.AlignCenter, sub)
            return

        cy = y + P + 34
        if it.get("unread"):
            p.setPen(Qt.NoPen)
            p.setBrush(BLUE)
            p.drawEllipse(QPointF(x + P + 4, cy + 11), 4, 4)
        sx = x + P + (16 if it.get("unread") else 0)
        p.setFont(font(15, QFont.Bold))
        p.setPen(WHITE)
        self.text(p, QRectF(sx, cy, right - sx - 70, 22), it["who"])
        p.setFont(font(12))
        p.setPen(SECONDARY)
        p.drawText(QRectF(right - 70, cy, 70, 22), Qt.AlignVCenter | Qt.AlignRight, when_text(it.get("when")))
        cy += 28
        p.setFont(font(14, QFont.Bold))
        p.setPen(WHITE)
        fm = QFontMetricsF(p.font())
        sub = fm.elidedText(it["subject"], Qt.ElideRight, (W - P * 2) * 2 - 30)
        sr = QRectF(x + P, cy, W - P * 2, 40)
        p.drawText(sr, Qt.TextWordWrap | Qt.AlignTop | Qt.AlignLeft, sub)
        cy += min(40, fm.boundingRect(sr, Qt.TextWordWrap, sub).height()) + 8
        p.setFont(font(12))
        p.setPen(MUTED)
        snip = QFontMetricsF(p.font()).elidedText(it.get("snippet") or "No preview", Qt.ElideRight, (W - P * 2) * 3 - 40)
        p.drawText(QRectF(x + P, cy, W - P * 2, 52), Qt.TextWordWrap | Qt.AlignTop | Qt.AlignLeft, snip)
        cy = r.y() + INBOX_H - P - 28
        p.fillRect(QRectF(x + P, cy, W - P * 2, 1), LINE)
        cy += 12
        # buttons, click them or press the key shown (Marcus Dec 6, they were hints only)
        if live:
            self.inbox_btns = {}
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        hx = x + P
        for key, word, press in (("←", "Archive", (Qt.Key_Left, "")), ("→", "Later", (Qt.Key_Right, "")),
                                 ("T", "Task", (0, "t")), ("↵", "Open", (Qt.Key_Return, "")),
                                 ("Z", "Undo", (0, "z"))):
            p.setFont(font(12, QFont.Bold))
            kw = QFontMetricsF(p.font()).horizontalAdvance(key)
            p.setFont(font(12))
            ww = QFontMetricsF(p.font()).horizontalAdvance(word)
            br = QRectF(hx, cy - 6, kw + 5 + ww + 12, 28)
            hov = live and br.contains(m)
            if live:
                self.inbox_btns[press] = br
            p.setPen(Qt.NoPen)
            p.setBrush(tint(40 if hov else 16))
            p.drawRoundedRect(br, 9, 9)
            p.setFont(font(12, QFont.Bold))
            p.setPen(WHITE)
            p.drawText(QRectF(hx + 6, cy, kw + 2, 16), Qt.AlignVCenter | Qt.AlignLeft, key)
            p.setFont(font(12))
            p.setPen(WHITE if hov else MUTED)
            p.drawText(QRectF(hx + 6 + kw + 5, cy, ww + 2, 16), Qt.AlignVCenter | Qt.AlignLeft, word)
            hx += br.width() + 6
