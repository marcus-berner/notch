"""Dictation pill, mic, wave and live captions. Split out of ui.py Dec 18, the window class inherits it."""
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


class TalkCard:
    def mic_off(self, p, r, col=None):
        """Red mic with a slash through it."""
        col = col or RED
        p.save()
        self.mic(p, r.adjusted(3, 0, -3, 0), col)
        p.setPen(QPen(BLACK, 4, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(r.x() + 1, r.y() + 1), QPointF(r.right() - 1, r.bottom() - 1))
        p.setPen(QPen(col, 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(r.x() + 1, r.y() + 1), QPointF(r.right() - 1, r.bottom() - 1))
        p.restore()

    def mic(self, p, r, col):
        p.setPen(QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(r.x() + 2, r.y(), r.width() - 4, r.height() * 0.62), 3.5, 3.5)
        p.drawArc(QRectF(r.x(), r.y() + r.height() * 0.25, r.width(), r.height() * 0.55), 180 * 16, 180 * 16)
        p.drawLine(QPointF(r.center().x(), r.bottom() - 2), QPointF(r.center().x(), r.bottom()))

    def wave(self, p, x, cy, live=True):
        """Five red bars that move while listening, grey and still once it is
        finishing (Marcus liked the moving voice bars, Dec 10)."""
        t = time.monotonic() - self.t0
        p.setPen(Qt.NoPen)
        p.setBrush(RED if live else SECONDARY)
        for i, (sp, ph) in enumerate(((7.0, 0.0), (8.3, 1.3), (6.4, 2.6), (9.0, 0.7), (7.3, 3.6))):
            hgt = 4 + 12 * (0.5 + 0.5 * math.sin(t * sp + ph)) if live else 4
            p.drawRoundedRect(QRectF(x + i * 5, cy - hgt / 2, 3, hgt), 1.5, 1.5)

    def captions(self, p, r, s):
        """Two line live captions (Dec 10). New words fade up into place, older
        lines roll up and fade, the last 3 words stay grey while they can still
        change, white ones are locked. At the end a green "Pasted, 25 words"."""
        now = time.monotonic()
        p.save()
        p.setClipRect(r.adjusted(0, -4, 0, 4), Qt.IntersectClip)
        p.setFont(font(14))
        fm = QFontMetricsF(p.font())
        LH = 22.0
        if not s or s == "Finishing..." or s.startswith(("Pasted,", "Copied,")):
            p.setPen(GREEN if s.startswith(("Pasted,", "Copied,")) else SECONDARY)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, s or "Listening")
            self.cap_words, self.cap_scroll = [], 0.0
            p.restore()
            return
        # words that changed since the last caption get a fresh fade in
        old = getattr(self, "cap_words", [])
        words = s.split()
        born = []
        for i, w in enumerate(words):
            born.append(old[i][1] if i < len(old) and old[i][0] == w else now)
            if born[-1] == now and i < len(old):
                old = old[:i]                    # everything after a change is new too
        self.cap_words = list(zip(words, born))
        # wrap into lines
        sp = fm.horizontalAdvance(" ")
        lines, cur, cw = [], [], 0.0
        for i, w in enumerate(words):
            ww = fm.horizontalAdvance(w)
            if cur and cw + sp + ww > r.width():
                lines.append(cur)
                cur, cw = [], 0.0
            wx = cw + sp if cur else 0.0
            cur.append((i, w, wx))
            cw = wx + ww
        if cur:
            lines.append(cur)
        # roll up smoothly to the newest two lines
        target = max(0, len(lines) - 2) * LH
        last = getattr(self, "cap_t", now)
        self.cap_t = now
        sc = getattr(self, "cap_scroll", 0.0)
        sc += (target - sc) * min(1.0, (now - last) * 12)
        if abs(target - sc) < 0.3:
            sc = target
        self.cap_scroll = sc
        top = r.y() if len(lines) > 1 else r.center().y() - LH / 2
        live_from = len(words) - 3
        for li, line in enumerate(lines):
            ly = top + li * LH - sc
            if ly < r.y() - LH or ly > r.bottom():
                continue
            fade = max(0.0, min(1.0, (ly - r.y() + LH) / LH))   # the line rolling off the top fades
            for i, w, wx in line:
                k = min(1.0, (now - born[i]) / 0.2)
                e = 1 - (1 - k) ** 3
                c = QColor(WHITE)
                c.setAlphaF(fade * e * (0.5 if i >= live_from else 1.0))
                p.setPen(c)
                p.drawText(QPointF(r.x() + wx, ly + (1 - e) * 5 + LH / 2 + fm.ascent() / 2 - 1.5), w)
        p.restore()

    def ticker(self, p, r, s):
        """Captions slide left like a teleprompter, newest words on the right."""
        p.save()
        p.setClipRect(r, Qt.IntersectClip)
        p.setFont(font(15))
        p.setPen(WHITE)
        fm = QFontMetricsF(p.font())
        w = fm.horizontalAdvance(s)
        x = r.right() - w if w > r.width() else r.x()
        p.drawText(QRectF(x, r.y(), max(w, r.width()) + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, s)
        if w > r.width():
            # fade only when words scroll off the left, so Listening and
            # Finishing show in full (Marcus Dec 4)
            g = QLinearGradient(r.x(), 0, r.x() + r.width() * 0.35, 0)
            g.setColorAt(0, dim(BLACK, 140 if look.GLASS else 255))
            g.setColorAt(1, dim(BLACK, 0))
            p.fillRect(QRectF(r.x(), r.y(), r.width() * 0.35, r.height()), g)
        p.restore()
