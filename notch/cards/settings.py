"""Settings card, tiles, rows and switches. Split out of ui.py Dec 18, the window class inherits it."""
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


class SetCard:
    def set_h(self):
        P = OPEN_PAD
        if self.set_page == "city":
            return P + 34 + 2 * SET_ROW + 30 + P
        if self.set_page == "cd":
            return P + 34 + (len(self.set_countdowns()) + 1) * SET_ROW + 8 + P
        if self.set_page == "cards":
            return P + 34 + (len(FACES) - 1) * SET_ROW + 8 + P
        return P + 24 + 28 + 10 + SET_TILE * 3 + 16 + 10 + 5 * SET_ROW + 8

    def gear(self, p, r, col):
        """Small cog, eight teeth round a ring."""
        c, rad = r.center(), r.width() / 2
        p.save()
        p.setPen(QPen(col, 2.2, Qt.SolidLine, Qt.RoundCap))
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(c.x() + math.cos(a) * rad * 0.62, c.y() + math.sin(a) * rad * 0.62),
                       QPointF(c.x() + math.cos(a) * rad * 0.95, c.y() + math.sin(a) * rad * 0.95))
        p.setPen(QPen(col, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, rad * 0.55, rad * 0.55)
        p.restore()

    def tile_icon(self, p, r, kind, col):
        p.save()
        p.setPen(QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        if kind == "pill":
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, y + h * 0.3, w, h * 0.4), h * 0.2, h * 0.2)
        elif kind == "autohide":
            p.drawLine(QPointF(x, y + 2), QPointF(x + w, y + 2))
            p.drawLine(QPointF(x + w / 2, y + 6), QPointF(x + w / 2, y + h))
            p.drawLine(QPointF(x + w / 2 - 4, y + 10), QPointF(x + w / 2, y + 6))
            p.drawLine(QPointF(x + w / 2 + 4, y + 10), QPointF(x + w / 2, y + 6))
        elif kind == "anyapp":
            self.mic(p, r.adjusted(2, 0, -2, 0), col)
        elif kind == "paste":
            p.drawRoundedRect(QRectF(x + 1, y + 2, w - 2, h - 2), 2.5, 2.5)
            p.drawLine(QPointF(x + w * 0.35, y + 2), QPointF(x + w * 0.65, y + 2))
            p.drawLine(QPointF(x + 4, y + h * 0.55), QPointF(x + w - 4, y + h * 0.55))
        elif kind == "startup":
            p.drawArc(QRectF(x + 1, y + 2, w - 2, h - 2), 120 * 16, -240 * 16)
            p.drawLine(QPointF(x + w / 2, y), QPointF(x + w / 2, y + h * 0.45))
        elif kind == "sound":                  # speaker with two waves
            sp = QPainterPath()
            sp.moveTo(x, y + h * 0.35)
            sp.lineTo(x + w * 0.25, y + h * 0.35)
            sp.lineTo(x + w * 0.5, y + h * 0.1)
            sp.lineTo(x + w * 0.5, y + h * 0.9)
            sp.lineTo(x + w * 0.25, y + h * 0.65)
            sp.lineTo(x, y + h * 0.65)
            sp.closeSubpath()
            p.drawPath(sp)
            p.drawArc(QRectF(x + w * 0.45, y + h * 0.25, w * 0.3, h * 0.5), -60 * 16, 120 * 16)
            p.drawArc(QRectF(x + w * 0.45, y + h * 0.05, w * 0.55, h * 0.9), -60 * 16, 120 * 16)
        elif kind == "buzz":                   # mouse with buzz marks
            p.drawRoundedRect(QRectF(x + w * 0.28, y + 1, w * 0.44, h - 2), w * 0.22, w * 0.22)
            p.drawLine(QPointF(x + w / 2, y + 2), QPointF(x + w / 2, y + h * 0.35))
            p.drawLine(QPointF(x + 1, y + h * 0.35), QPointF(x + 1, y + h * 0.65))
            p.drawLine(QPointF(x + w - 1, y + h * 0.35), QPointF(x + w - 1, y + h * 0.65))
        elif kind == "night":
            path = QPainterPath()
            path.addEllipse(QRectF(x, y, w, h))
            cut = QPainterPath()
            cut.addEllipse(QRectF(x + w * 0.35, y - h * 0.15, w, h))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPath(path.subtracted(cut))
        p.restore()

    def set_header(self, p, x, y, W, P, title, back=False):
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        if back:
            br = QRectF(x + P - 4, y + P - 6, 90, 26)
            self.buttons["set:back"] = br
            p.setPen(BLUE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(br.adjusted(4, 0, 0, 0), Qt.AlignVCenter, "‹ Settings")
            p.setPen(WHITE)
            p.setFont(font(14, QFont.Bold))
            p.drawText(QRectF(x + P, y + P - 4, W - P * 2, 22), Qt.AlignCenter, title)
        else:
            p.drawText(QRectF(x + P, y + P - 4, 140, 22), Qt.AlignVCenter, title)
        dr = QRectF(x + W - P - 50, y + P - 6, 54, 26)
        self.buttons["set:done"] = dr
        p.setPen(BLUE)
        p.setFont(font(12, QFont.Bold))
        p.drawText(dr.adjusted(0, 0, -4, 0), Qt.AlignVCenter | Qt.AlignRight, "Done")

    def set_row(self, p, rr, label, value="", more=False, first=False, hov=False):
        if not first:
            p.fillRect(QRectF(rr.x(), rr.y(), rr.width(), 1), LINE)
        if hov:
            p.setPen(Qt.NoPen)
            p.setBrush(tint(16))
            p.drawRoundedRect(rr.adjusted(-6, 1, 6, 0), 7, 7)
        p.setPen(WHITE)
        p.setFont(font(12, QFont.Bold))
        p.drawText(rr, Qt.AlignVCenter | Qt.AlignLeft, label)
        p.setPen(MUTED)
        p.setFont(font(12))
        lw = QFontMetricsF(font(12, QFont.Bold)).horizontalAdvance(label) + 16
        self.text_right(p, QRectF(rr.x() + lw, rr.y(), rr.width() - lw, rr.height()),
                        value + ("  ›" if more else ""))

    def text_right(self, p, r, s):
        fm = QFontMetricsF(p.font())
        p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, fm.elidedText(s, Qt.ElideLeft, r.width()))

    def switch(self, p, sw, on):
        p.setPen(Qt.NoPen)
        p.setBrush(GREEN if on else LINE)
        p.drawRoundedRect(sw, sw.height() / 2, sw.height() / 2)
        p.setBrush(PURE_W)
        k = sw.height() / 2
        p.drawEllipse(QPointF(sw.right() - k if on else sw.x() + k, sw.center().y()), k - 2, k - 2)

    def draw_set(self, p, r):
        """Settings card. Dark, Light or Auto on top, six switch tiles like the
        iPhone Control Center, then rows that open a sub page or step a value."""
        self.buttons, self.slider = {}, None
        x, y, W, P = r.x(), r.y(), SET_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        cfg = self.cfg
        if self.set_page:
            return self.draw_set_page(p, x, y, W, P, m)
        self.set_header(p, x, y, W, P, "Settings")
        # Dark, Light, Auto
        sy = y + P + 24
        seg = QRectF(x + P, sy, W - P * 2, 28)
        p.setPen(Qt.NoPen)
        p.setBrush(FILL)
        p.drawRoundedRect(seg, 9, 9)
        cur = cfg.get("theme", "dark")
        sw = (seg.width() - 4) / 3
        for i, (key, label) in enumerate((("dark", "Dark"), ("light", "Light"), ("auto", "Auto"))):
            sr = QRectF(seg.x() + 2 + i * sw, sy + 2, sw, 24)
            self.buttons[f"set:theme:{key}"] = sr
            if key == cur:
                p.setPen(Qt.NoPen)
                p.setBrush(PURE_W if look.THEME == "light" else QColor("#48484A"))
                p.drawRoundedRect(sr, 7, 7)
            p.setPen(WHITE if key == cur else MUTED)
            p.setFont(font(12, QFont.Bold if key == cur else None))
            p.drawText(sr, Qt.AlignCenter, label)
        # six tiles
        ty = sy + 28 + 10
        today = self.state.d.today or {}
        tiles = (("pill", "Pill black", cfg.get("pill_black", True)),
                 ("autohide", "Auto hide", cfg.get("auto_hide", True)),
                 ("anyapp", "Any app", bool(cfg.get("dictate_anywhere"))),
                 ("paste", "Paste", cfg.get("paste", True)),
                 ("startup", "Startup", self.startup_on()),
                 ("night", "Night jobs", today.get("night_on")),
                 ("sound", "Sound", cfg.get("alert_sound", True)),        # when Claude needs you (Dec 11)
                 ("buzz", "Mouse buzz", cfg.get("alert_buzz", True)))
        tw = (W - P * 2 - 16) / 3
        for i, (key, label, on) in enumerate(tiles):
            tr = QRectF(x + P + (i % 3) * (tw + 8), ty + (i // 3) * (SET_TILE + 8), tw, SET_TILE)
            self.buttons[f"set:tile:{key}"] = tr
            hov = tr.contains(m)
            p.setPen(Qt.NoPen)
            p.setBrush(BLUE.lighter(110) if on and hov else BLUE if on else (tint(40) if hov else FILL))
            p.drawRoundedRect(tr, 14, 14)
            col = PURE_W if on else WHITE
            if on is None:
                col = SECONDARY
            self.tile_icon(p, QRectF(tr.x() + 11, tr.y() + 10, 14, 14), key, col)
            p.setPen(col)
            p.setFont(font(11, QFont.Bold))
            p.drawText(QRectF(tr.x() + 11, tr.bottom() - 22, tw - 14, 16), Qt.AlignVCenter, label)
        # rows
        ry = ty + SET_TILE * 3 + 16 + 10
        cities = ", ".join(c.name for c in (self.state.d.cities or [])) or "Not loaded"
        on_faces = [f for f in self.faces() if f != "song"]
        hide = f"{int(cfg.get('hide_after', HIDE_AFTER))} s" if cfg.get("auto_hide", True) else "Off"
        rows = (("screen", "Screen", self.screen_label(), False),
                ("hide", "Hide after", hide, False),
                ("city", "Weather", cities, True),
                ("cd", "Countdowns", str(len(self.set_countdowns())), True),
                ("cards", "Cards", f"{len(on_faces)} of {len(FACES) - 1}", True))
        for i, (key, label, val, more) in enumerate(rows):
            rr = QRectF(x + P, ry + i * SET_ROW, W - P * 2, SET_ROW)
            self.buttons[f"set:row:{key}"] = rr
            self.set_row(p, rr, label, val, more, first=i == 0, hov=rr.contains(m))

    def draw_set_page(self, p, x, y, W, P, m):
        page = self.set_page
        title = {"city": "Weather", "cd": "Countdowns", "cards": "Cards"}[page]
        self.set_header(p, x, y, W, P, title, back=True)
        ry = y + P + 34
        if page == "city":
            for i, c in enumerate((self.state.d.cities or [])[:2]):
                rr = QRectF(x + P, ry + i * SET_ROW, W - P * 2, SET_ROW)
                self.set_row(p, rr, c.name, "", first=i == 0, hov=rr.contains(m))
                cr = QRectF(rr.right() - 60, rr.y(), 60, rr.height())
                self.buttons[f"set:city:{i}"] = rr
                p.setPen(BLUE)
                p.setFont(font(12, QFont.Bold))
                p.drawText(cr, Qt.AlignVCenter | Qt.AlignRight, "Change")
            p.setPen(SECONDARY)
            p.setFont(font(11))
            p.drawText(QRectF(x + P, ry + 2 * SET_ROW + 4, W - P * 2, 22), Qt.AlignVCenter,
                       "Change opens Alt+Space, type the city, Enter")
        elif page == "cd":
            from datetime import date
            cds = self.set_countdowns()
            for i, c in enumerate(cds):
                rr = QRectF(x + P, ry + i * SET_ROW, W - P * 2, SET_ROW)
                try:
                    d = date.fromisoformat(c["date"])
                    when = f"{d:%b} {d.day}"
                except Exception:
                    when = c.get("date", "")
                self.set_row(p, QRectF(rr.x(), rr.y(), rr.width() - 30, rr.height()), c.get("label", ""),
                             when, first=i == 0)
                if i:
                    pass
                xr = QRectF(rr.right() - 22, rr.center().y() - 11, 22, 22)
                self.buttons[f"set:cdrm:{i}"] = xr.adjusted(-4, -3, 4, 3)
                hov = xr.adjusted(-4, -3, 4, 3).contains(m)
                p.setPen(Qt.NoPen)
                p.setBrush(RED if hov else FILL)
                p.drawEllipse(xr.adjusted(3, 3, -3, -3))
                p.setPen(QPen(PURE_W if hov else MUTED, 1.6, Qt.SolidLine, Qt.RoundCap))
                c0 = xr.center()
                p.drawLine(QPointF(c0.x() - 3.5, c0.y()), QPointF(c0.x() + 3.5, c0.y()))
            ar = QRectF(x + P, ry + len(cds) * SET_ROW, W - P * 2, SET_ROW)
            self.buttons["set:cdadd"] = ar
            if cds:
                p.fillRect(QRectF(ar.x(), ar.y(), ar.width(), 1), LINE)
            p.setPen(BLUE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(ar, Qt.AlignVCenter, "+  Add countdown")
        elif page == "cards":
            names = {"hand": "Handoffs", "rem": "Reminders", "later": "Later", "today": "Today", "week": "Week",
                     "shelf": "Shelf"}
            on = self.faces()
            for i, f in enumerate(FACES[1:]):
                rr = QRectF(x + P, ry + i * SET_ROW, W - P * 2, SET_ROW)
                self.buttons[f"set:face:{f}"] = rr
                self.set_row(p, rr, names.get(f, f), first=i == 0, hov=rr.contains(m))
                self.switch(p, QRectF(rr.right() - 38, rr.center().y() - 10, 38, 20), f in on)

    def on_set(self, what):
        """Clicks on the settings card. Moving between pages stays here, real
        changes go to app.py, which saves them in config.json."""
        if what == "done":
            self.set_page = None
            self.flip("song")
        elif what == "back":
            self.set_page = None
            self.relayout()
        elif what.startswith("row:"):
            key = what[4:]
            if key in ("city", "cd", "cards"):
                self.set_page = key
                self.relayout()
            else:
                self.setting.emit(key, None)
        elif what.startswith(("theme:", "tile:", "city:", "cdrm:", "face:")):
            kind, val = what.split(":", 1)
            self.setting.emit(kind, val)
        elif what == "cdadd":
            self.setting.emit("cdadd", None)
