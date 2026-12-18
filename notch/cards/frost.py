"""Frosted glass layer, live blur, brightness flip. Split out of ui.py Dec 18, the window class inherits it."""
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


class FrostLayer:
    def check_bright(self, dt):
        """Auto flip (Marcus Dec 8, option B, Apple's way). When the screen
        behind the notch is bright, the glass turns light and the text dark.
        Flips above FLIP_ON and back below FLIP_OFF so a half white page
        never flickers."""
        on = False
        if self.glass and self.glass_live and self.live.frame:
            pr, br, bon = self.rects()
            r = pr.united(br) if bon > 0.01 and br.width() > 1 else pr
            b = glass.brightness(self.live.lum, (r.x(), r.y(), r.width(), r.height()))
            if b is not None:
                on = b > FLIP_OFF if self.auto_light else b > FLIP_ON
        if on != self.auto_light:
            self.auto_light = on
            log.info("glass flip %s", "light" if on else "dark")
        self.lightk.t = 1.0 if on else 0.0
        self.lightk.step(dt)

    def theme_of(self, mode):
        """Dark or light for one mode. Small pill shapes stay black in light mode
        while the "Pill stays black" switch is on (Marcus Dec 6). Glass over a
        bright screen is always light, switched halfway through the fade."""
        if self.glass and self.lightk.v > 0.5:
            return "light"
        if not self.light:
            return "dark"
        return "dark" if mode in CLOSED and self.pill_black else "light"

    def refresh_glass(self, force=False):
        """Rebuild the blurred wallpaper when the wallpaper or screen changed."""
        if not self.glass:
            return
        try:
            scr = self.screen()
            k = (glass.key(), scr.geometry().size().toTuple() if scr else None)
            if not force and k == self.glass_key and self.glass_pm is not None:
                return
            self.glass_key = k
            self.glass_pm, self.glass_scale = glass.build(scr.geometry().size())
            log.info("glass built %s", k[0][0])
            self.update()
        except Exception:
            log.exception("glass build")
            self.glass_pm = None

    def feed_live(self):
        """Tell the live grab thread where the notch is, and pause it while
        the notch is hidden, the glass is off, or nothing moves (the slow 120 ms
        poll, no hover). The last frame stays, so the tint just holds still
        (Marcus Dec 10, saves about 3% of a core)."""
        resting = self.timer.interval() >= 120
        if self.glass and self.isVisible() and self.shown.v > 0.01 and not resting:
            r = wintypes.RECT()
            if ctypes.windll.user32.GetWindowRect(int(self.winId()), ctypes.byref(r)):
                self.live.rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
                self.live.logical = (self.width(), self.height())
                if not self.live.on.is_set():
                    log.info("glass live grab on")
                self.live.on.set()
        else:
            if self.live.on.is_set():
                log.info("glass live grab paused")
            self.live.on.clear()

    def draw_glass(self, p, path, rect, t, shape):
        """Frosted glass background, live screen behind (or the wallpaper),
        lens, edge refraction, tint, top shine and rim."""
        # soft drop shadow so the glass floats, under the glass so only the outside shows
        p.save()
        p.translate(0, 6)
        for i in range(1, 7):
            p.setPen(QPen(QColor(0, 0, 0, 9), i * 4.0))
            p.drawPath(path)
        p.restore()
        p.save()
        p.setClipPath(path)
        dev = p.transform().mapRect(rect)
        p.resetTransform()
        live = self.live.frame if self.glass_live else None
        if live:
            # the live picture covers this window exactly
            img, s = live
            org = QPoint(0, 0)
        else:
            img, s = self.glass_pm, self.glass_scale
            scr = self.screen()
            org = self.mapToGlobal(QPoint(0, 0)) - (scr.geometry().topLeft() if scr else QPoint(0, 0))
        draw = p.drawImage if isinstance(img, QImage) else p.drawPixmap

        def src(zoom):
            # wallpaper under the piece, zoomed about its centre like a lens
            cx, cy = (dev.center().x() + org.x()) * s, (dev.center().y() + org.y()) * s
            w, h = dev.width() * s / zoom, dev.height() * s / zoom
            return QRectF(cx - w / 2, cy - h / 2, w, h)

        draw(dev, img, src(GLASS_LENS))
        p.restore()
        # Apple style refraction, a thin band round the edge bends more
        band = max(3.0, min(9.0, rect.height() * 0.14))
        rc = rect.center()
        shrink = (QTransform().translate(rc.x(), rc.y())
                  .scale(max(0.1, (rect.width() - 2 * band) / rect.width()),
                         max(0.1, (rect.height() - 2 * band) / rect.height()))
                  .translate(-rc.x(), -rc.y()))
        p.save()
        p.setClipPath(path.subtracted(shrink.map(path)))
        p.resetTransform()
        p.setOpacity(p.opacity() * 0.8)
        draw(dev, img, src(GLASS_LENS * 1.22))
        p.restore()
        # tint, darker while small so the pill still reads as a pill
        d, l = GLASS_TINT["dark"], GLASS_TINT["light"]
        c = max(0.0, min(1.0, (shape.h.v - 44) / 70))
        ad = d[4] + (d[3] - d[4]) * c
        al = l[4] + (l[3] - l[4]) * c
        tint_c = QColor(round(d[0] + (l[0] - d[0]) * t), round(d[1] + (l[1] - d[1]) * t),
                        round(d[2] + (l[2] - d[2]) * t), round(ad + (al - ad) * t))
        p.fillPath(path, tint_c)
        # wet shine, a wide soft dome of light from above the top edge ("more glossy", Dec 8)
        cx, top, w, h = rect.center().x(), rect.top(), rect.width(), rect.height()
        p.save()
        p.setClipPath(path)
        p.translate(cx, top - h * 0.10)
        p.scale(1.0, max(0.05, (h * 0.70) / (w * 1.20)))
        dome = QRadialGradient(QPointF(0, 0), w * 1.20)
        dome.setColorAt(0.0, QColor(255, 255, 255, round(76 + 30 * t)))
        dome.setColorAt(0.45, QColor(255, 255, 255, 20))
        dome.setColorAt(0.60, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(-w, -h * 3, w * 2, h * 6), dome)
        p.restore()
        # faint light pooled along the bottom, glass thickness
        gb = QLinearGradient(0, rect.bottom() - min(18.0, h * 0.3), 0, rect.bottom())
        gb.setColorAt(0, QColor(255, 255, 255, 0))
        gb.setColorAt(1, QColor(255, 255, 255, 16))
        p.fillPath(path, gb)
        # specular rim, bright top left, faint bottom right, like Liquid Glass
        rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 250))
        rim.setColorAt(0.30, QColor(255, 255, 255, 64))
        rim.setColorAt(0.60, QColor(255, 255, 255, 30))
        rim.setColorAt(1.0, QColor(255, 255, 255, 190))
        p.save()
        p.setClipPath(path)
        p.setPen(QPen(QBrush(rim), 2.0))
        p.drawPath(path)
        # soft inner glow just inside the rim
        p.setPen(QPen(QColor(255, 255, 255, 22), 6.0))
        p.drawPath(path)
        p.restore()
