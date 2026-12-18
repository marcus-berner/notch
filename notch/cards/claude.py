"""Claude Code bubble, terminal list, usage line, tokens, stats and the permission ask. Split out of ui.py Dec 18, the window class inherits it."""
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


class ClaudeCard:
    # ---- what each piece should look like right now --------------------
    def bubble_dots(self):
        ts = self.state.d.terminals
        return ([t for t in ts if t.status == "working"]
                + [t for t in ts if t.status == "done" and not t.seen])

    def alert_text(self):
        n = self.state.needs()
        return f"{n[0].area} needs you" if n else ""

    def mail_text(self):
        m = self.state.d.mails
        if not m:
            return ""
        if m[0].get("later"):              # a Send later run finished (Dec 6)
            return m[0]["later"] + (f"  +{len(m) - 1}" if len(m) > 1 else "")
        who = (m[0].get("who") or "Someone").split()[0]
        return f"{who} replied" + (f"  +{len(m) - 1}" if len(m) > 1 else "")

    def chip_w(self, text):
        """Dot, words, even padding. Never wider than it needs (audit Dec 5)."""
        return min(260, 29 + QFontMetricsF(font(12, QFont.Bold)).horizontalAdvance(text) + 16)

    # -- bubble pieces: dots, then the session percent
    def dots_w(self, dots):
        n = len(dots)
        return n * 7 + (n - 1) * 5 if n else 0

    def pct_text(self):
        v = self.state.d.session_pct
        return "" if v is None else f"{int(round(v))}%"

    def pct_color(self):
        """Session % colour, green under 80, yellow 80 to 89, red 90 and up (Marcus Dec 4)."""
        v = self.state.d.session_pct or 0
        return RED if v >= 90 else (YELLOW if v >= 80 else GREEN)

    def pct_w(self):
        t = self.pct_text()
        return QFontMetricsF(font(13, QFont.Bold)).horizontalAdvance(t) if t else 0

    def pct_gap(self):
        return 8 if self.pct_text() and self.bubble_dots() else 0

    # -- usage line under the Claude Code title (Marcus Dec 8)
    def list_head(self):
        return LIST_HEAD + (USAGE_H if self.state.d.session_pct is not None else 0)

    def usage_parts(self):
        """(session text, reset text, week text) for the usage line, "" when unknown."""
        d = self.state.d
        u = d.usage or {}
        ses = f"Session {self.pct_text()}" if d.session_pct is not None else ""
        reset = ""
        if ses and u.get("reset"):
            from datetime import datetime
            t = datetime.fromtimestamp(u["reset"])
            reset = f"resets {t.hour % 12 or 12}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"
        week = f"Week {int(round(u['week']))}%" if ses and u.get("week") is not None else ""
        return ses, reset, week

    def week_color(self, v):
        return RED if v >= 90 else (YELLOW if v >= 80 else GREEN)

    def draw_usage(self, p, x, y, W, P):
        ses, reset, week = self.usage_parts()
        if not ses:
            return
        p.setFont(font(12, QFont.Bold))
        p.setPen(self.pct_color())
        sw = QFontMetricsF(p.font()).horizontalAdvance(ses)
        p.drawText(QRectF(x + P, y, sw + 2, USAGE_H), Qt.AlignVCenter | Qt.AlignLeft, ses)
        if week:
            p.setPen(self.week_color((self.state.d.usage or {}).get("week") or 0))
            ww = QFontMetricsF(p.font()).horizontalAdvance(week)
            p.drawText(QRectF(x + W - P - ww, y, ww + 2, USAGE_H), Qt.AlignVCenter | Qt.AlignLeft, week)
        if reset:
            p.setFont(font(11, family=MONO))
            p.setPen(MUTED)
            p.drawText(QRectF(x + P + sw + 8, y, 150, USAGE_H), Qt.AlignVCenter | Qt.AlignLeft, reset)

    def tok_text(self):
        """Today's tokens for the small bubble (Marcus Dec 5)."""
        from ..tokens import short
        tk = self.state.d.tokens
        return short(tk.get("today", 0)) if tk else ""

    def tok_w(self):
        """Bolt, gap and today's tokens, plus the gap before it."""
        t = self.tok_text()
        if not t:
            return 0
        lead = 10 if (self.pct_text() or self.bubble_dots()) else 0
        return lead + 12 + QFontMetricsF(font(13, QFont.Bold)).horizontalAdvance(t)

    def badge(self, p, x, cy, s, left=False):
        """Small grey count pill. Right aligned at x unless left is set."""
        p.setFont(font(11, QFont.Bold))
        tw = QFontMetricsF(p.font()).horizontalAdvance(s)
        bw = max(18, tw + 12)
        br = QRectF(x if left else x - bw, cy - 8, bw, 16)
        p.setPen(Qt.NoPen)
        p.setBrush(LINE)
        p.drawRoundedRect(br, 8, 8)
        p.setPen(MUTED)
        p.drawText(br, Qt.AlignCenter, s)

    def chevron(self, p, cx, cy, up):
        pen = QPen(MUTED, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        k = -1 if up else 1
        path = QPainterPath()
        path.moveTo(cx - 4, cy - 2 * k)
        path.lineTo(cx, cy + 2 * k)
        path.lineTo(cx + 4, cy - 2 * k)
        p.drawPath(path)
        p.restore()

    # -- bubble content
    def draw_bubble(self, p, mode, r):
        d = self.state.d
        x, y = r.x(), r.y()
        if mode == "dots":
            dots = self.bubble_dots()
            w = self.dots_w(dots) + self.pct_gap() + self.pct_w()
            sx = x + (r.width() - w) / 2
            p.setPen(Qt.NoPen)
            for i, t in enumerate(dots):
                p.setBrush(DOT[t.status])
                p.drawEllipse(QRectF(sx + i * 12, y + 14.5, 7, 7))
            if self.pct_text():
                p.setPen(self.pct_color())
                p.setFont(font(13, QFont.Bold))
                px = sx + self.dots_w(dots) + self.pct_gap()
                p.drawText(QRectF(px, y, self.pct_w() + 2, 36), Qt.AlignVCenter | Qt.AlignLeft,
                           self.pct_text())
        elif mode == "alert":
            t = self.state.needs()[0] if self.state.needs() else None
            p.setPen(Qt.NoPen)
            p.setBrush(RED)
            p.drawEllipse(QRectF(x + 14, y + 14.5, 7, 7))
            p.setPen(WHITE)
            p.setFont(font(12, QFont.Bold))
            self.text(p, QRectF(x + 29, y, r.width() - 29 - 12, 36), self.alert_text())
        elif mode == "mail":
            a = d.mails[0] if d.mails else {}
            p.setPen(Qt.NoPen)
            p.setBrush(BLUE)
            p.drawEllipse(QRectF(x + 14, y + 14.5, 7, 7))
            p.setPen(WHITE)
            p.setFont(font(12, QFont.Bold))
            self.text(p, QRectF(x + 29, y, r.width() - 29 - 12 - MAIL_X, 36), self.mail_text())
            # small x on the right, dismiss without opening (Marcus Dec 7)
            cx, cy = x + r.width() - 12 - MAIL_X / 2 + 4, y + 18
            self.mail_x_rect = QRectF(cx - 8, cy - 8, 16, 16)
            pen = QPen(SECONDARY)
            pen.setWidthF(1.6)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(cx - 4, cy - 4), QPointF(cx + 4, cy + 4))
            p.drawLine(QPointF(cx - 4, cy + 4), QPointF(cx + 4, cy - 4))
        elif mode == "ask":
            self.draw_ask(p, x, y)
        elif mode == "stats":
            self.draw_stats(p, x, y)
            self.bubble_dots_foot(p, r, "stats")
        elif mode == "list":
            W, P = BUBBLE_LIST_W, LIST_PAD
            n = len(d.terminals)
            p.setPen(WHITE)
            p.setFont(font(14, QFont.Bold))
            p.drawText(QRectF(x + P, y + 12, 160, 22), Qt.AlignVCenter, "Claude Code")
            self.badge(p, x + W - P, y + 23, str(n))
            self.draw_usage(p, x, y + LIST_HEAD - 6, W, P)     # session, reset, week (Dec 8)
            head = self.list_head()
            self.row_rects = {}
            self.compact_rects = {}
            for i, t in enumerate(d.terminals[:LIST_MAX_ROWS]):
                ry = y + head + i * LIST_ROW
                self.row_rects[t.id] = QRectF(x + 8, ry - 4, W - 16, LIST_ROW)
                p.setPen(Qt.NoPen)
                p.setBrush(DOT.get(t.status, GREY))
                p.drawEllipse(QRectF(x + P, ry + 6, 7, 7))
                status = {"working": "Working", "done": "Done", "idle": "Idle",
                          "needs": "Needs you"}.get(t.status, t.status)
                p.setFont(font(12, family=MONO))
                sw = QFontMetricsF(p.font()).horizontalAdvance(status)
                p.setPen(MUTED)
                p.drawText(QRectF(x + W - P - sw, ry, sw + 2, 18), Qt.AlignVCenter, status)
                tx = x + P + 17
                tw = W - P - 10 - sw - (tx - x)
                p.setPen(WHITE)
                p.setFont(font(12, QFont.Bold))
                self.text(p, QRectF(tx, ry, tw, 18), t.area)
                p.setFont(font(12, family=MONO))
                kw = 0
                if t.size:   # chat size, hover list only, warn colours match chat_size_warn.py (Dec 7)
                    k = f"{round(t.size / 1000)}K"
                    kw = QFontMetricsF(p.font()).horizontalAdvance(k)
                    p.setPen(RED if t.size >= 150_000 else YELLOW if t.size >= 120_000 else MUTED)
                    p.drawText(QRectF(x + W - P - kw, ry + 17, kw + 2, 18), Qt.AlignVCenter, k)
                    kw += 10
                    if t.size >= 150_000:   # red row, compact button left of the size (Marcus Dec 7)
                        p.setFont(font(10, QFont.Bold))
                        cw = QFontMetricsF(p.font()).horizontalAdvance("compact") + 12
                        cr = QRectF(x + W - P - kw - cw, ry + 18.5, cw, 15)
                        self.compact_rects[t.id] = cr
                        p.setPen(QPen(RED, 1.2))
                        p.setBrush(Qt.NoBrush)
                        p.drawRoundedRect(cr, 7.5, 7.5)
                        p.setPen(RED)
                        p.drawText(cr, Qt.AlignCenter, "compact")
                        kw += cw + 8
                        p.setFont(font(12, family=MONO))
                p.setPen(MUTED)
                self.text(p, QRectF(tx, ry + 17, min(tw, W - P - kw - (tx - x)), 18), t.task)
            if not d.terminals:
                p.setPen(MUTED)
                p.setFont(font(12))
                p.drawText(QRectF(x + P, y + head, W - P * 2, 18), Qt.AlignVCenter, "No terminals open")
            if d.tokens:
                self.draw_tokens(p, x, y + head + (min(len(d.terminals), LIST_MAX_ROWS) or 1) * LIST_ROW + 4)
                self.bubble_dots_foot(p, r, "list")

    def draw_tokens(self, p, x, ty):
        """All time tokens and today, under the open terminals (Marcus Dec 5)."""
        from ..tokens import short
        tk, W, P = self.state.d.tokens, BUBBLE_LIST_W, LIST_PAD
        p.setPen(LINE)
        p.drawLine(QPointF(x + P, ty), QPointF(x + W - P, ty))
        cy = ty + TOKENS_H / 2 + 1
        self.bolt(p, QRectF(x + P, cy - 8, 11, 16), GREEN)
        p.setPen(WHITE)
        p.setFont(font(13, QFont.Bold))
        a = short(tk.get("all", 0))
        aw = QFontMetricsF(p.font()).horizontalAdvance(a)
        p.drawText(QRectF(x + P + 18, cy - 10, aw + 2, 20), Qt.AlignVCenter, a)
        p.setPen(MUTED)
        p.setFont(font(11, family=MONO))
        p.drawText(QRectF(x + P + 24 + aw, cy - 10, 140, 20), Qt.AlignVCenter, "tokens all time")
        p.setPen(GREEN)
        p.drawText(QRectF(x + W - P - 140, cy - 10, 140, 20), Qt.AlignVCenter | Qt.AlignRight,
                   f"+{short(tk.get('today', 0))} today")

    def bubble_dots_foot(self, p, r, face):
        """Two page dots under the terminal list and the stats card, same as the
        song card. Tap one or swipe (Marcus Dec 5)."""
        cx, cy = r.center().x(), r.bottom() - 13
        p.setPen(Qt.NoPen)
        self.bub_dots = {}
        for i, f in enumerate(("list", "stats")):
            dx = cx - 6 + i * 12
            p.setBrush(WHITE if f == face else GREY)
            p.drawEllipse(QPointF(dx, cy), 3, 3)
            self.bub_dots[f] = QRectF(dx - 6, cy - 11, 12, 22)

    def draw_stats(self, p, x, y):
        """Token stats card. Odometer, heatmap since day one, four tiles (Marcus Dec 5)."""
        from datetime import date, timedelta
        from ..tokens import money, short
        tk, W, P = self.state.d.tokens, STATS_W, 22
        # header
        self.bolt(p, QRectF(x + P, y + 15, 9, 13), GREEN)
        self.caption(p, QRectF(x + P + 15, y + 13, 200, 18), "Tokens all time")
        # odometer
        n = int(self.odo if self.odo is not None else tk.get("all", 0))
        rolling = n < tk.get("all", 0)
        p.setPen(GREEN if rolling else WHITE)
        p.setFont(font(27, QFont.Bold, MONO))
        p.drawText(QRectF(x + P - 1, y + 32, W - P * 2, 34), Qt.AlignVCenter, f"{n:,}")
        # heatmap, one column per week, Monday on top, newest week on the right
        daily = tk.get("daily", {})
        today = date.today()
        # starts on his first week, coming weeks stay dark. Past months stay in view
        # (into the new year too), it only rolls once today is HEAT_AHEAD weeks
        # from the right edge, then the oldest week drops off (Marcus Dec 5)
        week0 = today - timedelta(days=today.weekday())
        try:
            first = date.fromisoformat(tk.get("since"))
            first -= timedelta(days=first.weekday())
        except Exception:
            first = week0
        cols = HEAT_COLS
        start = max(first, week0 - timedelta(weeks=cols - 1 - HEAT_AHEAD))
        jan1, dec31 = start, start + timedelta(weeks=cols) - timedelta(days=1)
        vals = sorted(v for v in daily.values() if v)
        cuts = [vals[int(len(vals) * q)] for q in (0.25, 0.5, 0.75)] if vals else [1, 1, 1]
        cw = HEAT_CELL
        step = cstep = HEAT_CELL + HEAT_GAP
        gw = 14 + cols * step - HEAT_GAP                         # day letters plus the grid
        hx, hy = x + (W - gw) / 2 + 14, y + 90                  # centred in the card
        p.setFont(font(9, family=MONO))
        p.setPen(GREY)
        for i, lab in ((0, "M"), (2, "W"), (4, "F")):
            p.drawText(QRectF(hx - 16, hy + i * step - 2, 12, HEAT_CELL + 4), Qt.AlignCenter, lab)
        mouse = QPointF(self.mapFromGlobal(QCursor.pos()))
        hovered, last_month = None, None
        for c in range(cols):
            d0 = start + timedelta(weeks=c)
            end = d0 + timedelta(days=6)             # label the week a month starts in
            lab = end if end.month != d0.month else d0
            if lab.month != last_month and lab <= dec31:
                p.setPen(MUTED)
                p.drawText(QRectF(hx + c * cstep, hy - 15, 60, 12), Qt.AlignLeft | Qt.AlignVCenter,
                           f"{lab:%b %Y}" if lab.month == 1 else f"{lab:%b}")
            last_month = lab.month
            for r in range(7):
                d = d0 + timedelta(days=r)
                if d > dec31 or d < jan1:
                    continue
                v = daily.get(d.isoformat(), 0) if d <= today else 0
                cell = QRectF(hx + c * cstep, hy + r * step, cw, HEAT_CELL)
                # GitHub greens, dark mode bright for busy days, light mode dark (Dec 6)
                col = HEAT[0] if v <= 0 else HEAT[1 + sum(v > k for k in cuts)]
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(cell, 3, 3)
                if d == today:
                    p.setPen(QPen(WHITE, 1.2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(cell.adjusted(-1, -1, 1, 1), 3.5, 3.5)
                if cell.adjusted(-1, -1, 2, 2).contains(mouse):
                    hovered = (d, v)
        # caption, the hovered day or the best day
        cap_y = hy + 7 * step + 2
        p.setFont(font(10, family=MONO))
        if hovered:
            d, v = hovered
            p.setPen(WHITE)
            p.drawText(QRectF(x + P, cap_y, W - P * 2, 16), Qt.AlignVCenter,
                       f"{d:%a %b} {d.day}   {short(v)} tokens")
        elif daily:
            bd = max(daily, key=daily.get)
            bdd = date.fromisoformat(bd)
            p.setPen(MUTED)
            p.drawText(QRectF(x + P, cap_y, W - P * 2, 16), Qt.AlignVCenter,
                       f"Best day {bdd:%a %b} {bdd.day}, {short(daily[bd])}")
        # tiles
        prev = tk.get("last_week_so_far", 0)
        trend = (tk.get("week", 0) - prev) / prev * 100 if prev else None
        tiles = (("sun", "Today", short(tk.get("today", 0)), None),
                 ("week", "This week", short(tk.get("week", 0)), trend),
                 ("cal", "This month", short(tk.get("month", 0)), None),
                 ("coin", "API value", money(tk.get("cost", 0)), None))
        ty, gap = cap_y + 24, 8
        tw = (W - P * 2 - gap * 3) / 4
        for i, (ic, label, val, tr) in enumerate(tiles):
            r = QRectF(x + P + i * (tw + gap), ty, tw, 48)
            p.setPen(Qt.NoPen)
            p.setBrush(tint(14))
            p.drawRoundedRect(r, 12, 12)
            self.stat_icon(p, QRectF(r.x() + 9, r.y() + 9, 11, 11), ic)
            p.setPen(MUTED)
            p.setFont(font(9, family=MONO))
            p.drawText(QRectF(r.x() + 24, r.y() + 6, tw - 26, 16), Qt.AlignVCenter, label)
            p.setPen(WHITE)
            p.setFont(font(15, QFont.Bold))
            p.drawText(QRectF(r.x() + 9, r.y() + 22, tw - 12, 22), Qt.AlignVCenter, val)
            if tr is not None:
                vw = QFontMetricsF(p.font()).horizontalAdvance(val)
                p.setPen(GREEN if tr >= 0 else RED)
                p.setFont(font(9, QFont.Bold, MONO))
                p.drawText(QRectF(r.x() + 13 + vw, r.y() + 24, tw - vw - 14, 20), Qt.AlignVCenter,
                           f"{'▲' if tr >= 0 else '▼'}{abs(tr):.0f}%")

    def bolt(self, p, r, col):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        path = QPainterPath()
        for i, (a, b) in enumerate(((0.62, 0), (0.05, 0.58), (0.45, 0.58), (0.3, 1),
                                    (0.95, 0.38), (0.55, 0.38), (0.75, 0))):
            pt = QPointF(x + a * w, y + b * h)
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(path)

    def stat_icon(self, p, r, kind):
        c = r.center()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(GREEN, 1.4, Qt.SolidLine, Qt.RoundCap))
        if kind == "sun":
            p.drawEllipse(c, 2.6, 2.6)
            for k in range(8):
                import math
                a = k * math.pi / 4
                p.drawLine(QPointF(c.x() + 4.3 * math.cos(a), c.y() + 4.3 * math.sin(a)),
                           QPointF(c.x() + 5.8 * math.cos(a), c.y() + 5.8 * math.sin(a)))
        elif kind == "week":
            pts = [QPointF(r.left(), r.bottom() - 1), QPointF(r.x() + 4, r.y() + 5),
                   QPointF(r.x() + 7, r.y() + 7.5), QPointF(r.right(), r.top() + 1)]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
        elif kind == "cal":
            p.drawRoundedRect(r.adjusted(0, 1, 0, 0), 2, 2)
            p.drawLine(QPointF(r.left(), r.y() + 4.5), QPointF(r.right(), r.y() + 4.5))
            p.drawLine(QPointF(r.x() + 3, r.y()), QPointF(r.x() + 3, r.y() + 2))
            p.drawLine(QPointF(r.right() - 3, r.y()), QPointF(r.right() - 3, r.y() + 2))
        elif kind == "coin":
            p.drawEllipse(c, 5.5, 5.5)
            p.setPen(GREEN)
            p.setFont(font(8, QFont.Bold))
            p.drawText(r.adjusted(-2, -2, 2, 2), Qt.AlignCenter, "$")

    def draw_ask(self, p, x, y):
        """Claude needs your OK. Allow, Deny, or send it back to VS Code."""
        asks = self.state.d.asks
        if not asks:
            return
        a = asks[0]
        P, W = 18, ASK_W
        p.setPen(Qt.NoPen)
        p.setBrush(RED)
        p.drawEllipse(QRectF(x + P, y + P + 5, 8, 8))
        p.setPen(WHITE)
        p.setFont(font(13, QFont.Bold))
        more = f"  +{len(asks) - 1}" if len(asks) > 1 else ""
        self.text(p, QRectF(x + P + 16, y + P - 2, W - P * 2 - 16, 22),
                  f"{a.get('area', 'Claude')} needs your OK{more}")
        p.setPen(MUTED)
        p.setFont(font(11, family=MONO))
        self.text(p, QRectF(x + P, y + P + 24, W - P * 2, 18), a.get("detail", ""))
        p.setPen(GREY)
        self.text(p, QRectF(x + P, y + P + 42, W - P * 2, 16), a.get("task", ""))
        by = y + ASK_H - P - 28
        bw = 128
        self.ask_buttons = {"allow": QRectF(x + P, by, bw, 28),
                            "deny": QRectF(x + P + bw + 8, by, bw, 28),
                            "vscode": QRectF(x + W - P - 70, by, 70, 28)}
        for name, label, keys, bg, fg in (("allow", "Allow", "Ctrl+Alt+Y", WHITE, BLACK),
                                         ("deny", "Deny", "Ctrl+Alt+N", LINE, WHITE)):
            r = self.ask_buttons[name]
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 14, 14)
            p.setPen(fg)
            p.setFont(font(12, QFont.Bold))
            lw = QFontMetricsF(p.font()).horizontalAdvance(label)
            p.setFont(font(10, family=MONO))
            kw = QFontMetricsF(p.font()).horizontalAdvance(keys)
            sx = r.x() + (r.width() - lw - 8 - kw) / 2
            p.setFont(font(12, QFont.Bold))
            p.drawText(QRectF(sx, r.y(), lw + 2, 28), Qt.AlignVCenter | Qt.AlignLeft, label)
            c = QColor(fg)
            c.setAlphaF(0.55)
            p.setPen(c)
            p.setFont(font(10, family=MONO))
            p.drawText(QRectF(sx + lw + 8, r.y(), kw + 2, 28), Qt.AlignVCenter | Qt.AlignLeft, keys)
        p.setPen(MUTED)
        p.setFont(font(11, family=MONO))
        p.drawText(self.ask_buttons["vscode"], Qt.AlignVCenter | Qt.AlignRight, "VS Code ›")
