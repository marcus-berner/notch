"""Send later card and the later capture tiles. Split out of ui.py Dec 18, the window class inherits it."""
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


class LaterCard:
    # -- Later card (Send later, design B, Marcus Dec 6). Waiting and Done.
    def later_layout(self):
        """Height and rows, (kind, job or caption, y offset)."""
        data = self.state.d.later or {}
        wait, done = data.get("waiting") or [], data.get("done") or []
        rows, y = [], OPEN_PAD + 30
        if not wait and not done:
            rows.append(("empty", "Nothing waiting. Alt+Space, type later", y))
            y += 34
        for cap, js in (("Waiting", wait[:5]), ("Done", done[:4])):
            if not js:
                continue
            y += 4
            rows.append(("cap", cap, y))
            y += REM_CAP
            for j in js:
                rows.append(("row", j, y))
                y += LATER_ROW
        return y + 6 + FOOT + 12, rows

    def draw_later(self, p, r):
        """Hover a waiting row for edit, cancel or run now. Done rows open the chat."""
        from datetime import datetime
        from ..later import fmt_when
        self.buttons, self.slider = {}, None
        data = self.state.d.later or {}
        x, y, W, P = r.x(), r.y(), LATER_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 140, 22), Qt.AlignVCenter, "Later")
        if data.get("count"):
            self.badge(p, x + W - P, y + P + 7, str(data["count"]))
        now = datetime.now()
        pulse = 0.5 + 0.5 * math.sin((time.monotonic() - self.t0) * 4)
        for kind, item, oy in self.later_layout()[1]:
            ry = y + oy
            if ry + 18 > r.bottom() - FOOT:
                break
            if kind == "empty":
                p.setPen(MUTED)
                p.setFont(font(12))
                p.drawText(QRectF(x + P, ry, W - P * 2, 28), Qt.AlignVCenter, item)
                continue
            if kind == "cap":
                self.caption(p, QRectF(x + P, ry + 2, 160, 16), item.upper())
                continue
            j, st = item, item.get("status")
            rect = QRectF(x + P - 6, ry, W - P * 2 + 12, LATER_ROW)
            hov = rect.contains(m)
            if hov:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)
            col = {"waiting": LATER_COL, "busy": YELLOW, "done": GREEN, "failed": RED}.get(st, BLUE)
            c = QColor(col)
            if st in ("starting", "running", "replying"):
                c.setAlphaF(0.35 + 0.65 * pulse)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(QRectF(x + P + 2, ry + LATER_ROW / 2 - 3, 6, 6))
            p.setFont(font(11))
            fm = QFontMetricsF(p.font())
            done = st in ("done", "failed")
            if hov:
                acts = (([("open chat", f"lopen:{j['id']}")] if j.get("session") else [])
                        + [("clear", f"lclear:{j['id']}")] if done else
                        [("edit", f"ledit:{j['id']}"), ("cancel", f"lcancel:{j['id']}"), ("now", f"lnow:{j['id']}")]
                        if st == "waiting" else [("cancel", f"lcancel:{j['id']}")] if st == "busy" else [])
                ax = x + W - P
                for label, key in reversed(acts):
                    aw = fm.horizontalAdvance(label)
                    ar = QRectF(ax - aw - 4, ry, aw + 8, LATER_ROW)
                    self.buttons[key] = ar
                    on = ar.contains(m) or (done and label != "clear")
                    p.setPen((RED if label in ("cancel", "clear") else BLUE) if on else MUTED)
                    p.drawText(QRectF(ax - aw, ry, aw + 2, LATER_ROW), Qt.AlignVCenter, label)
                    ax -= aw + 12
                right = x + W - P - ax + 4
            else:
                if st == "busy":
                    side = "waits for chat"
                elif st in ("starting", "running", "replying"):
                    side = "running"
                elif done:
                    fin = j.get("finished") or j["when"]
                    side = ("failed " if st == "failed" else "") + fmt_when(datetime.fromisoformat(fin), now)
                else:
                    side = fmt_when(datetime.fromisoformat(j["when"]), now)
                lw = fm.horizontalAdvance(side)
                p.setPen(RED if st == "failed" else SECONDARY)
                p.drawText(QRectF(x + W - P - lw, ry, lw + 2, LATER_ROW), Qt.AlignVCenter, side)
                right = lw + 8
            if done and j.get("session"):        # after clear, so clear wins its own spot
                self.buttons.setdefault(f"lopen:{j['id']}", rect)   # rest of the Done row opens the chat
            p.setFont(font(12))
            p.setPen(WHITE if hov else MUTED)
            name = j.get("chat_name") or ""
            label = j["title"] + (f"  ·  {name}" if name and name != "New chat" and not hov else "")
            self.text(p, QRectF(x + P + 15, ry, W - P * 2 - 15 - right, LATER_ROW), label)

    def draw_later_cap(self, p, r):
        """Send later line (design B, Marcus Dec 6). The message, 6 time tiles
        (Left Right picks, a typed time lights Type a time), the chat row (Up Down)."""
        c = self.cap
        info = c.later_info()
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD
        tx, ty, right = x + P, y + P, x + W - P
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        # line 1, Later badge then the words with a blinking caret
        p.setFont(font(12, QFont.Bold))
        bw = QFontMetricsF(p.font()).horizontalAdvance("Later") + 20
        badge = QRectF(tx, ty + 2, bw, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(LATER_COL)
        p.drawRoundedRect(badge, 11, 11)
        p.setPen(PURE_W)
        p.drawText(badge, Qt.AlignCenter, "Later")
        tx += bw + 10
        lead = len(c.text) - len(c.text.lstrip()) + 5
        text = c.text[lead:].lstrip()
        cur = max(0, c.cursor - (len(c.text) - len(text)))
        self.draw_cap_text(p, tx, ty, right - tx - 4, text, cur, len(c.text) - len(text),
                           "What should Claude do?" if not text else "")
        cy = ty + 26 + 12

        # time tiles, 3 across, 2 down
        from ..later import PICKS
        tw = (W - P * 2 - 12) / 3
        for i, label in enumerate(PICKS):
            tr = QRectF(x + P + (i % 3) * (tw + 6), cy + (i // 3) * (LATER_TILE + 6), tw, LATER_TILE)
            on = i == info["pick"]
            self.later_btns[f"t:{i}"] = tr
            p.setPen(Qt.NoPen)
            p.setBrush(BLUE if on else (tint(30) if tr.contains(m) else FILL))
            p.drawPath(squircle(tr, 10))
            p.setFont(font(12, QFont.Bold))
            p.setPen(PURE_W if on else WHITE)
            p.drawText(QRectF(tr.x() + 10, tr.y() + 4, tr.width() - 16, 18), Qt.AlignVCenter, label)
            p.setFont(font(11))
            p.setPen(QColor(255, 255, 255, 210) if on else SECONDARY)
            sub = info["labels"][i] or "fri 3pm, in 2 hours"
            self.text(p, QRectF(tr.x() + 10, tr.y() + 21, tr.width() - 16, 16), sub)
        cy += 2 * LATER_TILE + 6 + 12

        # chat row, New chat or any open terminal
        self.caption(p, QRectF(x + P, cy, 200, 16), "SEND TO")
        cy += 16 + 4
        cx = x + P
        p.setFont(font(12))
        fm = QFontMetricsF(p.font())
        for i, (sid, name, st) in enumerate(info["chats"]):
            label = fm.elidedText(name, Qt.ElideRight, 120)
            w = fm.horizontalAdvance(label) + 22 + (10 if st in ("working", "needs") else 0)
            if cx + w > right:
                break
            cr = QRectF(cx, cy, w, 26)
            on = i == info["chat"]
            self.later_btns[f"c:{i}"] = cr
            p.setPen(Qt.NoPen)
            p.setBrush(BLUE if on else (tint(30) if cr.contains(m) else FILL))
            p.drawRoundedRect(cr, 13, 13)
            lx = cx + 11
            if st in ("working", "needs"):          # busy now, it waits till free
                p.setBrush(YELLOW)
                p.drawEllipse(QPointF(lx + 3, cy + 13), 3, 3)
                lx += 10
            p.setPen(PURE_W if on else MUTED)
            p.drawText(QRectF(lx, cy, w, 26), Qt.AlignVCenter, label)
            cx += w + 6
        cy += 26 + 12

        # hint
        p.setFont(font(12))
        if c.error:
            p.setPen(RED)
            self.text(p, QRectF(x + P, cy, W - P * 2, 16), c.error)
            return
        p.setPen(SECONDARY)
        verb = "Enter saves the change for " if c.editing else "Enter schedules for "
        hint = (verb + info["when_text"]) if info["when"] else "Type a time, like fri 3pm"
        hint += " · Left Right picks · Up Down chat" if not info["typed"] else " · typed time"
        self.text(p, QRectF(x + P, cy, W - P * 2, 16), hint)
