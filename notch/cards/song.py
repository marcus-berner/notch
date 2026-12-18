"""Song card, controls, sound outputs and the pill icons. Split out of ui.py Dec 18, the window class inherits it."""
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


class SongCard:
    def draw_open(self, p, x, y):
        """The song card. Song row, controls, volume and share, then weather.
        With nothing playing it is just the Spotify logo, the words and weather."""
        d = self.state.d
        t = d.track
        P, W = OPEN_PAD, OPEN_W
        self.art(p, QRectF(x + P, y + P, 52, 52), ART_R)
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        tw = W - P * 2 - 66 - (26 if not t.title else 22)   # room for the gear and sound button
        self.text(p, QRectF(x + P + 66, y + P + 4, tw, 22), t.title or "Nothing playing")
        p.setPen(MUTED)
        p.setFont(font(12))
        self.text(p, QRectF(x + P + 66, y + P + 26, tw, 18),
                  t.artist if t.title else "Spotify")
        # cover art or Spotify logo opens the Spotify app (Marcus Dec 4)
        self.buttons, self.slider = {"spotify": QRectF(x + P, y + P, 52, 52)}, None
        # gear top right opens Settings (Marcus picked design B, Dec 6)
        gr = QRectF(x + W - P - 15, y + P - 3, 15, 15)
        self.buttons["gear"] = gr.adjusted(-3, -3, 3, 3)
        self.gear(p, gr, WHITE if gr.adjusted(-3, -3, 3, 3).contains(QPointF(self.mapFromGlobal(QCursor.pos()))) else SECONDARY)
        if not t.title:
            # sound output button top right when nothing plays (Marcus Dec 4)
            self.buttons["out"] = QRectF(x + W - P - 20, y + P + 17, 18, 18)
            self.output_icon(p, self.buttons["out"], self.sound_open)
        if t.title:
            cy, cx = y + 88, x + W / 2
            self.buttons |= {"shuffle": QRectF(x + P + 8, cy - 9, 18, 18),
                            "prev": QRectF(cx - 44, cy - 8, 16, 16),
                            "playpause": QRectF(cx - 10, cy - 10, 20, 20),
                            "next": QRectF(cx + 28, cy - 8, 16, 16),
                            "repeat": QRectF(x + W - P - 28, cy - 9, 18, 18)}
            for name in ("prev", "playpause", "next"):
                self.icon(p, name, self.buttons[name], t.playing)
            self.toggle(p, "shuffle", self.buttons["shuffle"], t.shuffle, t.can_shuffle, smart=t.shuffle == 2)
            self.toggle(p, "repeat", self.buttons["repeat"], t.repeat != 0, t.can_repeat, t.repeat == 1)
            # volume row: speaker and slider (share removed, Marcus Dec 4)
            vy = y + 118
            self.speaker(p, QRectF(x + P + 8, vy - 8, 16, 16))
            self.slider = QRectF(x + P + 34, vy - 2, W - P * 2 - 34 - 40, 4)
            # sound output button at the end, opens the device row (Marcus Dec 4)
            self.buttons["out"] = QRectF(x + W - P - 20, vy - 9, 18, 18)
            self.output_icon(p, self.buttons["out"], self.sound_open)
            v = d.volume
            p.setPen(Qt.NoPen)
            p.setBrush(LINE if v is not None else dim(LINE, 120))
            p.drawRoundedRect(self.slider, 2, 2)
            if v is not None:
                fill = QRectF(self.slider.x(), self.slider.y(), self.slider.width() * v, 4)
                p.setBrush(WHITE)
                p.drawRoundedRect(fill, 2, 2)
                p.drawEllipse(QPointF(fill.right(), vy), 6, 6)
            line_y = y + 138
            if self.sound_open:
                self.draw_outputs(p, x, line_y)
                line_y += SOUND_ROW
        else:
            line_y = y + 78
            if self.sound_open:
                self.draw_outputs(p, x, line_y)
                line_y += SOUND_ROW
        p.fillRect(QRectF(x + P, line_y, W - P * 2, 1), LINE)
        colw = (W - P * 2) / 2
        wy = line_y + 12
        for i, c in enumerate((d.cities or [])[:2]):
            cx0 = x + P + i * colw
            p.setPen(MUTED)
            p.setFont(font(12))
            p.drawText(QRectF(cx0, wy, colw, 16), Qt.AlignCenter, c.name)
            p.setFont(font(20, QFont.Bold))
            tw = QFontMetricsF(p.font()).horizontalAdvance(c.temp)
            iw = 26 if c.icon else 0     # icon and words for both cities (Marcus, Dec 4)
            sx = cx0 + (colw - tw - iw) / 2
            if c.icon:
                weather_icon(p, QRectF(sx, wy + 22, 22, 22), c.icon, c.day)
            p.setPen(WHITE)
            p.drawText(QRectF(sx + iw, wy + 19, tw + 4, 28), Qt.AlignVCenter | Qt.AlignLeft, c.temp)
            if c.desc:
                p.setPen(MUTED)
                p.setFont(font(12))
                p.drawText(QRectF(cx0, wy + 48, colw, 16), Qt.AlignCenter, c.desc)

    def draw_foot(self, p, r, face):
        """Two page dots at the bottom, or the Undo line right after a copy."""
        cy = r.bottom() - 13
        if face == "rem" and self.rem_flash_on():
            P = OPEN_PAD
            msg = self.rem_flash[0]
            if msg and msg != "Undone" and not msg.startswith(("Already", "Prompt")):
                ur = QRectF(r.right() - P - 40, cy - 10, 40, 20)
                self.buttons["rundo"] = ur
                p.setFont(font(12, QFont.Bold))
                p.setPen(BLUE)
                p.drawText(ur, Qt.AlignVCenter | Qt.AlignRight, "Undo")
            p.setPen(MUTED if msg else RED)
            p.setFont(font(11))
            self.text(p, QRectF(r.x() + P, cy - 10, r.width() - P * 2 - 48, 20),
                      msg or "Line changed in the Brain, try again")
            return
        if face == "hand" and self.undo_active():
            P = OPEN_PAD
            ur = QRectF(r.right() - P - 40, cy - 10, 40, 20)
            self.buttons["undo"] = ur
            p.setFont(font(12, QFont.Bold))
            p.setPen(BLUE)
            p.drawText(ur, Qt.AlignVCenter | Qt.AlignRight, "Undo")
            p.setPen(MUTED)
            p.setFont(font(11))
            self.text(p, QRectF(r.x() + P, cy - 10, r.width() - P * 2 - 48, 20),
                      self.undo_info[1])
            return
        cx = r.center().x()
        p.setPen(Qt.NoPen)
        fs = self.faces()
        for i, f in enumerate(fs):
            dx = cx - (len(fs) - 1) * 6 + i * 12
            p.setBrush(WHITE if f == face else GREY)
            p.drawEllipse(QPointF(dx, cy), 3, 3)
            self.buttons[f"face:{f}"] = QRectF(dx - 6, cy - 11, 12, 22)

    # -- sound output picker
    def draw_outputs(self, p, x, top):
        """Four round device icons under the volume. Green is playing now, a
        pulsing ring is connecting, red says Could not connect."""
        snd = self.state.d.sound
        P, W = OPEN_PAD, OPEN_W
        colw = (W - P * 2) / len(OUTPUTS)
        pulse = 0.4 + 0.6 * abs(math.sin((time.monotonic() - self.t0) * 4))
        for i, (key, label, kind) in enumerate(OUTPUTS):
            cx = x + P + colw * (i + 0.5)
            c = QRectF(cx - 15, top + 6, 30, 30)
            self.buttons[f"dev:{key}"] = QRectF(cx - colw / 2, top + 2, colw, SOUND_ROW - 4)
            lit = snd.get("current") == key
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN if lit else FILL)
            p.drawEllipse(c)
            if snd.get("busy") == key:
                col = QColor(WHITE)
                col.setAlphaF(pulse)
                p.setPen(QPen(col, 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c.adjusted(-1, -1, 1, 1))
            elif snd.get("failed") == key:
                p.setPen(QPen(RED, 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c.adjusted(-1, -1, 1, 1))
            self.device_icon(p, c.adjusted(7, 7, -7, -7), kind, PURE_K if lit else WHITE)
            failed = snd.get("failed") == key
            p.setPen(RED if failed else (WHITE if lit else MUTED))
            p.setFont(font(9 if "\n" in label or failed else 10, QFont.Bold if lit else None))
            p.drawText(QRectF(cx - 34, top + 38, 68, 22), Qt.AlignHCenter | Qt.AlignTop,
                       "Could not\nconnect" if failed else label)

    def output_icon(self, p, r, on):
        """AirPlay style output icon, a screen with a triangle under it."""
        s = r.width() / 24.0
        ox, oy = r.x(), r.y()
        col = GREEN if on else MUTED
        pen = QPen(col, 1.8)
        pen.setJoinStyle(Qt.RoundJoin)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(ox + 7 * s, oy + 17 * s)
        path.lineTo(ox + 3 * s, oy + 17 * s)
        path.lineTo(ox + 3 * s, oy + 4 * s)
        path.lineTo(ox + 21 * s, oy + 4 * s)
        path.lineTo(ox + 21 * s, oy + 17 * s)
        path.lineTo(ox + 17 * s, oy + 17 * s)
        p.drawPath(path)
        tri = QPainterPath()
        tri.moveTo(ox + 12 * s, oy + 13 * s)
        tri.lineTo(ox + 17.5 * s, oy + 21 * s)
        tri.lineTo(ox + 6.5 * s, oy + 21 * s)
        tri.closeSubpath()
        p.fillPath(tri, col)
        p.restore()

    def device_icon(self, p, r, kind, col):
        """Line icons for laptop, earbuds, speaker and boombox, on a 16 box."""
        s = r.width() / 16.0
        ox, oy = r.x(), r.y()
        P = lambda a, b: QPointF(ox + a * s, oy + b * s)
        R = lambda a, b, w, h: QRectF(ox + a * s, oy + b * s, w * s, h * s)
        pen = QPen(col, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if kind == "laptop":
            p.drawRoundedRect(R(2.5, 3, 11, 7.5), 1.2 * s, 1.2 * s)
            p.drawLine(P(0.5, 13), P(15.5, 13))
        elif kind == "buds":
            for bx in (3.5, 12.5):
                p.drawEllipse(QPointF(ox + bx * s, oy + 5 * s), 2.6 * s, 2.6 * s)
                p.drawLine(P(bx, 7.6), P(bx, 14))
        elif kind == "speaker":
            p.drawRoundedRect(R(3.5, 1, 9, 14), 2 * s, 2 * s)
            p.drawEllipse(QPointF(ox + 8 * s, oy + 9.5 * s), 2.8 * s, 2.8 * s)
            p.drawPoint(P(8, 4))
        else:   # boombox
            p.drawRoundedRect(R(0.5, 5, 15, 9), 2 * s, 2 * s)
            p.drawEllipse(QPointF(ox + 4.5 * s, oy + 9.5 * s), 2.3 * s, 2.3 * s)
            p.drawEllipse(QPointF(ox + 11.5 * s, oy + 9.5 * s), 2.3 * s, 2.3 * s)
            path = QPainterPath()
            path.moveTo(P(4, 5))
            path.lineTo(P(4, 2))
            path.lineTo(P(12, 2))
            path.lineTo(P(12, 5))
            p.drawPath(path)
        p.restore()

    def art(self, p, r, rad):
        img = self.state.d.track.art
        path = squircle(r, rad)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        if img is not None and not img.isNull():
            p.drawImage(r, img)
        elif not self.state.d.track.title:
            p.fillPath(path, QColor("#121212"))
            self.spotify_logo(p, r.adjusted(r.width() * 0.16, r.height() * 0.16,
                                            -r.width() * 0.16, -r.height() * 0.16))
        else:
            p.fillPath(path, QColor(self.state.d.track.art_color))
        p.restore()

    def padlock(self, p, r, closed):
        """Small padlock. Body at the bottom, shackle on top, the shackle
        lifts and swings open when not locked."""
        p.save()
        bw = r.width() * 0.87          # between the old and skinny base (Marcus Dec 4)
        body = QRectF(r.center().x() - bw / 2, r.y() + r.height() * 0.45, bw, r.height() * 0.55)
        p.setPen(Qt.NoPen)
        p.setBrush(WHITE if closed else MUTED)
        p.drawRoundedRect(body, 3, 3)
        pen = QPen(WHITE if closed else MUTED, 2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        sw = bw * 0.68
        sx = r.center().x() - sw / 2
        lift = 0 if closed else r.height() * 0.14
        top = r.y() + 1 - lift
        bot = body.y()
        path = QPainterPath()
        path.moveTo(sx, bot if closed else bot - r.height() * 0.12)
        path.lineTo(sx, top + sw / 2)
        path.arcTo(QRectF(sx, top, sw, sw), 180, -180)
        path.lineTo(sx + sw, bot)
        p.drawPath(path)
        p.restore()

    def spotify_logo(self, p, r):
        """Green circle with the three curved bars."""
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(SPOTIFY)
        p.drawEllipse(r)
        w = r.width()
        cx = r.center().x()
        for k, (yy, half, th) in enumerate(((0.33, 0.30, 0.10), (0.52, 0.26, 0.085), (0.69, 0.21, 0.07))):
            pen = QPen(QColor("#000000"), w * th)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            path = QPainterPath()
            y0 = r.y() + w * yy
            path.moveTo(cx - w * half, y0)
            path.quadTo(cx, y0 - w * 0.09, cx + w * half, y0 + w * 0.05)
            p.drawPath(path)
        p.restore()

    def toggle(self, p, name, r, on, can, one=False, smart=False):
        """Shuffle and repeat. Green with a dot under it when on, grey when Spotify
        does not allow it."""
        col = SPOTIFY if on else (MUTED if can else GREY)
        s = r.width() / 24.0
        ox, oy = r.x(), r.y()
        pen = QPen(col, 2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        P = lambda a, b: QPointF(ox + a * s, oy + b * s)
        path = QPainterPath()
        if name == "shuffle":
            path.moveTo(P(3, 7)); path.cubicTo(P(10, 7), P(12, 17), P(20, 17))
            path.moveTo(P(3, 17)); path.cubicTo(P(10, 17), P(12, 7), P(20, 7))
            for yy in (7, 17):
                path.moveTo(P(17, yy - 3)); path.lineTo(P(20.5, yy)); path.lineTo(P(17, yy + 3))
        else:
            path.addRoundedRect(QRectF(ox + 3 * s, oy + 6 * s, 18 * s, 12 * s), 4 * s, 4 * s)
            path.moveTo(P(13, 3)); path.lineTo(P(16, 6)); path.lineTo(P(13, 9))
        p.drawPath(path)
        if one:
            p.setPen(Qt.NoPen)
            p.setBrush(SPOTIFY)
            p.drawEllipse(QPointF(ox + 21 * s, oy + 4 * s), 5 * s, 5 * s)
            p.setPen(QColor("#000"))
            p.setFont(font(max(7, int(8 * s)), QFont.Bold))
            p.drawText(QRectF(ox + 16 * s, oy - 1 * s, 10 * s, 10 * s), Qt.AlignCenter, "1")
        if smart:
            # Smart Shuffle sparkle, a small four point star top right, like Spotify
            cx, cy, R, k = ox + 22 * s, oy + 2 * s, 5 * s, 1.3 * s
            star = QPainterPath()
            star.moveTo(cx, cy - R)
            star.quadTo(cx + k * 0.3, cy - k * 0.3, cx + R, cy)
            star.quadTo(cx + k * 0.3, cy + k * 0.3, cx, cy + R)
            star.quadTo(cx - k * 0.3, cy + k * 0.3, cx - R, cy)
            star.quadTo(cx - k * 0.3, cy - k * 0.3, cx, cy - R)
            p.setPen(QPen(QColor("#000"), 2.4))
            p.setBrush(SPOTIFY)
            p.drawPath(star)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(SPOTIFY)
            p.drawEllipse(QPointF(r.center().x(), r.bottom() + 5), 1.8, 1.8)
        p.restore()

    def speaker(self, p, r):
        s = r.width() / 24.0
        ox, oy = r.x(), r.y()
        path = QPainterPath()
        path.moveTo(ox + 3 * s, oy + 9 * s)
        path.lineTo(ox + 8 * s, oy + 9 * s)
        path.lineTo(ox + 14 * s, oy + 4 * s)
        path.lineTo(ox + 14 * s, oy + 20 * s)
        path.lineTo(ox + 8 * s, oy + 15 * s)
        path.lineTo(ox + 3 * s, oy + 15 * s)
        path.closeSubpath()
        p.fillPath(path, MUTED)
        pen = QPen(MUTED, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(ox + 12 * s, oy + 7 * s, 8 * s, 10 * s), -60 * 16, 120 * 16)
        p.restore()

    def share_icon(self, p, r):
        """Box with an arrow out the top, like iPhone share."""
        s = r.width() / 24.0
        ox, oy = r.x(), r.y()
        pen = QPen(MUTED, 2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(ox + 8 * s, oy + 10 * s)
        path.lineTo(ox + 5 * s, oy + 10 * s)
        path.lineTo(ox + 5 * s, oy + 21 * s)
        path.lineTo(ox + 19 * s, oy + 21 * s)
        path.lineTo(ox + 19 * s, oy + 10 * s)
        path.lineTo(ox + 16 * s, oy + 10 * s)
        path.moveTo(ox + 12 * s, oy + 15 * s)
        path.lineTo(ox + 12 * s, oy + 2.5 * s)
        path.moveTo(ox + 8.5 * s, oy + 6 * s)
        path.lineTo(ox + 12 * s, oy + 2.5 * s)
        path.lineTo(ox + 15.5 * s, oy + 6 * s)
        p.drawPath(path)
        p.restore()

    def icon(self, p, name, r, playing):
        s = r.width() / 24.0
        ox, oy = r.x(), r.y()
        path = QPainterPath()

        def rect(a, b, c, d):
            path.addRect(QRectF(ox + a * s, oy + b * s, c * s, d * s))

        def tri(pts):
            path.moveTo(ox + pts[0][0] * s, oy + pts[0][1] * s)
            for px, py in pts[1:]:
                path.lineTo(ox + px * s, oy + py * s)
            path.closeSubpath()

        if name == "prev":
            rect(6, 5, 2, 14); tri([(20, 5), (20, 19), (9, 12)])
        elif name == "next":
            rect(16, 5, 2, 14); tri([(4, 5), (4, 19), (15, 12)])
        elif playing:
            rect(7, 5, 4, 14); rect(13, 5, 4, 14)
        else:
            tri([(7, 4), (7, 20), (20, 12)])
        p.fillPath(path, WHITE)
    # ---- clicks, see CLICKS in ui.py ------------------------------------
    def click_out(self):
        self.sound_open = not self.sound_open
        self.relayout()
