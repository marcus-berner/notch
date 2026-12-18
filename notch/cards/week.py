"""Where did my week go card. Split out of ui.py Dec 18, the window class inherits it."""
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


class WeekCard:
    def draw_week(self, p, r):
        """Where did my week go. Total, change on last week, a stacked bar per
        day in area colours, and the top areas (Dec 5)."""
        from datetime import date
        from ..week import hours
        self.buttons, self.slider = {}, None
        wk = getattr(self.state.d, "week", None) or {}
        x, y, W, P = r.x(), r.y(), OPEN_W, OPEN_PAD
        colours = dict(AREA_COLOR, comms="#8E8E93", other="#48484A", **{"break": "#5E5CE6"})
        names = dict(AREA_NAME, comms="Email", other="Other", **{"break": "Breaks"})
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 140, 22), Qt.AlignVCenter, "This week")
        now = wk.get("now")
        if now:                                   # what the clock is on right now
            p.setFont(font(11))
            label = names.get(now, now)
            lw = QFontMetricsF(p.font()).horizontalAdvance(label)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colours.get(now, "#48484A")))
            p.drawEllipse(QPointF(x + W - P - lw - 9, y + P + 7), 3.5, 3.5)
            p.setPen(MUTED)
            p.drawText(QRectF(x + W - P - lw - 2, y + P - 4, lw + 2, 22), Qt.AlignVCenter | Qt.AlignRight, label)
        total = wk.get("total") or {}
        work = sum(v for k, v in total.items() if k not in ("break", "other"))
        cy = y + P + 24
        p.setPen(WHITE)
        p.setFont(font(28, QFont.Bold))
        big = hours(sum(total.values())) if total else "0m"
        bw = QFontMetricsF(p.font()).horizontalAdvance(big)
        p.drawText(QRectF(x + P, cy, bw + 4, 34), Qt.AlignVCenter | Qt.AlignLeft, big)
        p.setFont(font(11))
        p.setPen(MUTED)
        p.drawText(QRectF(x + P + bw + 8, cy + 2, W - P * 2 - bw - 8, 16), Qt.AlignVCenter | Qt.AlignLeft,
                   f"{hours(work)} on your areas")
        last = wk.get("last_total") or 0
        if last:
            diff = sum(total.values()) - last
            p.setPen(GREEN if diff >= 0 else SECONDARY)
            p.drawText(QRectF(x + P + bw + 8, cy + 17, W - P * 2 - bw - 8, 16), Qt.AlignVCenter | Qt.AlignLeft,
                       ("+" if diff >= 0 else "-") + hours(abs(diff)) + " on last week")
        cy += 44

        # one stacked bar per day, Monday first
        days = wk.get("days") or []
        top = max([sum(d["areas"].values()) for d in days] + [3600])
        colw = (W - P * 2) / 7
        bar_h = 64
        order = [a for a, _ in sorted(total.items(), key=lambda kv: -kv[1])]
        today = date.today().isoformat()
        for i, d in enumerate(days[:7]):
            bx = x + P + i * colw + colw * 0.2
            bwid = colw * 0.6
            p.setPen(Qt.NoPen)
            p.setBrush(FILL)
            p.drawRoundedRect(QRectF(bx, cy, bwid, bar_h), 4, 4)
            yb = cy + bar_h
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(bx, cy, bwid, bar_h), 4, 4)
            p.save()
            p.setClipPath(clip, Qt.IntersectClip)
            for a in order:
                v = d["areas"].get(a, 0)
                if v <= 0:
                    continue
                hgt = bar_h * v / top
                p.fillRect(QRectF(bx, yb - hgt, bwid, hgt), QColor(colours.get(a, "#48484A")))
                yb -= hgt
            p.restore()
            p.setFont(font(11, QFont.Bold if d["date"] == today else None))
            p.setPen(WHITE if d["date"] == today else SECONDARY)
            p.drawText(QRectF(x + P + i * colw, cy + bar_h + 4, colw, 14), Qt.AlignCenter, "MTWTFSS"[i])
        cy += bar_h + 26

        # top areas, two columns
        shown = [a for a in order if total.get(a, 0) >= 60][:6]
        if not shown:
            p.setFont(font(12))
            p.setPen(SECONDARY)
            p.drawText(QRectF(x + P, cy, W - P * 2, 18), Qt.AlignVCenter | Qt.AlignLeft,
                       "Counting starts now, away time skipped")
            return
        half = (W - P * 2) / 2
        for i, a in enumerate(shown):
            lx, ly = x + P + (i % 2) * half, cy + (i // 2) * 20
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colours.get(a, "#48484A")))
            p.drawEllipse(QPointF(lx + 4, ly + 9), 3.5, 3.5)
            p.setFont(font(12))
            p.setPen(WHITE)
            nm = names.get(a, a)
            p.drawText(QRectF(lx + 13, ly, half - 50, 18), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetricsF(p.font()).elidedText(nm, Qt.ElideRight, half - 52))
            p.setPen(MUTED)
            p.drawText(QRectF(lx + half - 46, ly, 40, 18), Qt.AlignVCenter | Qt.AlignRight, hours(total[a]))
