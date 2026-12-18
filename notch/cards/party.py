"""Confetti when a job finishes. Split out of ui.py Dec 18, the window class inherits it."""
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


class PartyLayer:
    def check_party(self):
        """Fires once per billion, from 3B up. The last one played is kept on disk."""
        n = (self.state.d.tokens or {}).get("all") or 0
        b = int(n // 1_000_000_000)
        if b < 3:
            return
        try:
            done = json.loads(self.PARTY_FILE.read_text("utf-8")).get("b", 2)
        except Exception:
            done = 2
        if b <= done:
            return
        try:
            self.PARTY_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.PARTY_FILE.write_text(json.dumps({"b": b, "at": time.time()}), "utf-8")
        except OSError:
            log.exception("confetti file")
        self.celebrate(b)

    def celebrate(self, b=3):
        """Two bursts of confetti out of the notch, plus a banner for 5 s."""
        now = time.monotonic()
        self.party = (f"{b} billion tokens", now)
        self.last_near = now                  # bring the notch back if it was hidden
        cx = WIN_W / 2
        for side in (-1, 1):
            for _ in range(90):
                ang = math.radians(random.uniform(15, 80))
                sp = random.uniform(260, 620)
                self.confetti.append({
                    "x": cx + side * random.uniform(40, 120), "y": TOP + 30,
                    "vx": side * math.cos(ang) * sp, "vy": math.sin(ang) * sp * 0.35 - random.uniform(40, 160),
                    "a": random.uniform(0, 360), "va": random.uniform(-540, 540),
                    "w": random.uniform(5, 9), "h": random.uniform(3, 5),
                    "c": QColor(random.choice(self.PARTY_COLOURS)), "round": random.random() < 0.25,
                    "wob": random.uniform(0, 6.28), "born": now + random.uniform(0, 0.25)})
        self.timer.start(16)

    def step_party(self, dt, now):
        if not self.confetti and not self.party:
            return False
        keep = []
        for c in self.confetti:
            if now < c["born"]:
                keep.append(c)
                continue
            c["vy"] += 520 * dt                       # gravity
            c["vx"] *= (1 - 1.6 * dt)                 # air drag
            c["vy"] = min(c["vy"], 210)               # flutter, not drop
            c["x"] += (c["vx"] + 30 * math.sin(now * 5 + c["wob"])) * dt
            c["y"] += c["vy"] * dt
            c["a"] += c["va"] * dt
            if c["y"] < WIN_H + 20 and now - c["born"] < 6:
                keep.append(c)
        self.confetti = keep
        if self.party and now - self.party[1] > 5.0:
            self.party = None
        return True

    def draw_party(self, p):
        now = time.monotonic()
        p.save()
        p.setPen(Qt.NoPen)
        for c in self.confetti:
            if now < c["born"]:
                continue
            fade = max(0.0, min(1.0, (WIN_H + 10 - c["y"]) / 80, (6 - (now - c["born"])) / 1.0))
            p.save()
            p.translate(c["x"], c["y"])
            p.rotate(c["a"])
            col = QColor(c["c"])
            col.setAlphaF(fade)
            p.setBrush(col)
            squash = abs(math.cos(math.radians(c["a"] * 1.7)))   # paper turning over
            if c["round"]:
                p.drawEllipse(QRectF(-3, -3 * squash - 0.5, 6, 6 * squash + 1))
            else:
                p.drawRect(QRectF(-c["w"] / 2, -c["h"] / 2 * squash - 0.5, c["w"], c["h"] * squash + 1))
            p.restore()
        if self.party:
            age = now - self.party[1]
            k = min(1.0, age / 0.35, max(0.0, (5.0 - age) / 0.5))
            e = 1 - (1 - k) ** 3
            f = font(15, QFont.Bold)
            text = self.party[0]
            tw = QFontMetricsF(f).horizontalAdvance(text) + 36
            pr, _, _ = self.rects()
            r = QRectF(WIN_W / 2 - tw / 2, pr.bottom() + 12 - (1 - e) * 14, tw, 34)
            p.setOpacity(e)
            p.setBrush(QColor("#000000"))
            p.setPen(QPen(QColor(255, 214, 10, 200), 1.5))
            p.drawRoundedRect(r, 17, 17)
            p.setFont(f)
            p.setPen(YELLOW)
            p.drawText(r, Qt.AlignCenter, text)
        p.restore()
