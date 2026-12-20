"""Colours, sizes, fonts and drawing helpers shared by every notch card.
Split out of ui.py Dec 18. Colours are shared QColor objects that use_theme()
repaints in place, so `from .look import *` stays live. THEME and GLASS are
rebound, read them as look.THEME and look.GLASS."""
import logging
import math

from PySide6.QtCore import QFileInfo, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QDrag, QFont, QFontMetricsF, QLinearGradient,
                           QBrush, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QWidget

from . import areas as area_cfg

log = logging.getLogger("notch")

# ---- look -------------------------------------------------------------
BLACK = QColor("#000000")
WHITE = QColor("#FFFFFF")
MUTED = QColor("#D1D1D6")   # secondary text, kept bright on purpose
LINE = QColor("#2C2C2E")
GREEN = QColor("#30D158")
BLUE = QColor("#0A84FF")   # just finished, blue not yellow so it stands apart from green
RED = QColor("#FF453A")
YELLOW = QColor("#FFD60A")
SPOTIFY = QColor("#1ED760")
GREY = QColor("#636366")
SECONDARY = QColor("#8E8E93")   # Apple secondary label, section captions (audit Dec 5)
FILL = QColor("#1C1C1E")        # raised rows, circles and tiles
EDGE = QColor(255, 255, 255, 18)   # hairline round each piece
PURE_W, PURE_K = QColor("#FFFFFF"), QColor("#000000")   # on coloured fills, never themed
# GitHub's own heatmap greens, empty then four levels (Marcus Dec 6)
HEAT = [QColor(c) for c in ("#161B22", "#0E4429", "#006D32", "#26A641", "#39D353")]

# Light and dark mode (Marcus Dec 6). The colours above are shared objects, so
# use_theme() repaints them in place and every card follows. Dark is the look
# the notch always had. Light uses Apple's light greys and GitHub's light
# heatmap, where busy days are dark.
THEMES = {
    "dark": {"BLACK": "#000000", "WHITE": "#FFFFFF", "MUTED": "#D1D1D6", "LINE": "#2C2C2E",
             "GREY": "#636366", "SECONDARY": "#8E8E93", "FILL": "#1C1C1E", "EDGE": (255, 255, 255, 18),
             "GREEN": "#30D158", "BLUE": "#0A84FF", "RED": "#FF453A", "YELLOW": "#FFD60A",
             "HEAT": ("#161B22", "#0E4429", "#006D32", "#26A641", "#39D353")},
    "light": {"BLACK": "#F5F5F7", "WHITE": "#1C1C1E", "MUTED": "#3A3A3C", "LINE": "#D8D8DC",
              "GREY": "#AEAEB2", "SECONDARY": "#6C6C70", "FILL": "#E5E5EA", "EDGE": (0, 0, 0, 26),
              "GREEN": "#24A148", "BLUE": "#007AFF", "RED": "#FF3B30", "YELLOW": "#E0A800",
              "HEAT": ("#EBEDF0", "#9BE9A8", "#40C463", "#30A14E", "#216E39")},
}
THEME = "dark"

# Frosted glass (Marcus Dec 8, option A). Raised rows, lines and the hairline
# edge turn see-through so the blur shows under them too.
GLASS = False
GLASS_OVER = {"dark": {"FILL": (255, 255, 255, 24), "LINE": (255, 255, 255, 34), "EDGE": (255, 255, 255, 46)},
              "light": {"FILL": (0, 0, 0, 16), "LINE": (0, 0, 0, 30), "EDGE": (255, 255, 255, 150)}}
# glass tint, (r, g, b, alpha open card, alpha small pill)
GLASS_TINT = {"dark": (18, 20, 26, 30, 80), "light": (246, 246, 248, 50, 75)}   # "more glossy, middle ground", Marcus Dec 8
FLIP_ON, FLIP_OFF = 0.60, 0.50   # screen brightness that flips the glass light, and back (Dec 8)
GLASS_LENS = 1.06   # slight magnify under the glass, Apple style lens


def use_theme(name):
    """Repaint the shared colours for dark or light. Cheap, runs per piece."""
    global THEME
    if name == THEME:
        return
    THEME = name
    g = globals()
    for k, v in THEMES[name].items():
        if k == "HEAT":
            for c, hx in zip(HEAT, v):
                n = QColor(hx)
                c.setRgb(n.red(), n.green(), n.blue())
            continue
        c = QColor(*v) if isinstance(v, tuple) else QColor(v)
        g[k].setRgb(c.red(), c.green(), c.blue(), c.alpha())
    if GLASS:
        for k, v in GLASS_OVER[name].items():
            g[k].setRgb(*v)


def set_glass(on):
    """Turn the glass colours on or off and repaint the shared colours."""
    global GLASS, THEME
    on = bool(on)
    if on == GLASS:
        return
    GLASS = on
    cur, THEME = THEME, None
    use_theme(cur)


def tint(a):
    """See-through overlay in the text colour, white on dark, ink on light."""
    c = QColor(WHITE)
    c.setAlpha(a)
    return c


def dim(c, a):
    c = QColor(c)
    c.setAlpha(a)
    return c


def mix(a, b, t):
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))
DOT = {"working": GREEN, "done": BLUE, "needs": RED, "idle": GREY}

TOP = 6          # gap from the top edge of the screen
GAP = 8          # gap between pill and bubble
WIN_W, WIN_H = 760, 560   # taller again Dec 8, Today was cut off and Reminders can run long (Marcus)
SOUND_ROW = 58             # device row height when the sound button is on
OUTPUTS = [("laptop", "Laptop", "laptop"), ("airpods", "AirPods", "buds"),
           ("sony", "Sony", "speaker"), ("living", "Living room", "boombox")]   # living room speaker

# fixed sizes from the design page: (width, height, corner)
OPEN_PAD, ART_R = 18, 14          # card corner = ART_R + OPEN_PAD
# tightened Dec 4 (Marcus, too much open black), was 300 wide, 248 and 178 tall
OPEN_W, OPEN_H_SONG, OPEN_H_EMPTY = 252, 226, 164   # second squeeze, Marcus "slightly more"
FOOT = 16            # page dots under both card faces (Handoffs card, Dec 4)
HAND_HEAD, HAND_SEC, HAND_ROW = 80, 30, 26   # head holds the Start chat row (Dec 5)
UNDO_FOR = 4.0       # seconds the Undo shows after a blurb is copied
# areas come from capture_config.json, see areas.py (Dec 8). Read once at start.
_AREAS = area_cfg.load()
AREA_ORDER = tuple(a.key for a in _AREAS)
AREA_NAME = {a.key: a.name for a in _AREAS}
AREA_COLOR = {a.key: a.color for a in _AREAS}
START_LETTERS = {a.key: a.letter for a in _AREAS}
PILL ={"rest": (150, 36, 18), "open": (OPEN_W, OPEN_H_SONG, OPEN_PAD + ART_R),
        "hand": (OPEN_W, OPEN_H_EMPTY, OPEN_PAD + ART_R),
        "cover": (36, 36, 18), "talk": (440, 66, 24),
        "today": (OPEN_W, 0, OPEN_PAD + ART_R), "week": (OPEN_W, 0, OPEN_PAD + ART_R),
        "rem": (320, 0, OPEN_PAD + ART_R), "later": (320, 0, OPEN_PAD + ART_R), "set": (300, 0, OPEN_PAD + ART_R),
        "shelf": (300, 0, OPEN_PAD + ART_R), "toast": (150, 36, 18)}
FACES = ("song", "hand", "rem", "today", "week", "shelf")   # pages of the card, swipe or dots (rem Dec 6, shelf Dec 8, Later removed Dec 20 by Marcus)
CARDS = ("open", "hand", "rem", "later", "today", "week", "shelf", "set")
CLOSED = ("rest", "cover", "talk", "capdone", "dots", "alert", "mail", "toast")   # small pill shapes   # pill modes that are an open card
TALK_W, TALK_H = 440, 66                 # dictation bar, two lines (was 380 by 44, Marcus Dec 10)
REM_W, REM_ROW, REM_CAP = 440, 24, 22   # was 320, wider so more of each line shows (Marcus Dec 8)
REM_W_WIDE, HAND_W_WIDE = 500, 330   # cards widen a little when opened up, like the token card (Marcus Dec 8)
SET_W, SET_ROW, SET_TILE = 300, 28, 52    # Settings card, gear on the song card (Marcus Dec 6)     # Reminders card, next to Handoffs (Marcus Dec 6)
REM_MAX = {"now": 6, "due": 5, "coming": 2}   # Tasks card, Short term then reminders (Dec 20)   # rows shown per list, the caption has the full count
REM_FLASH = 5.0      # seconds the Done or Tomorrow line with Undo stays
BUBBLE_MAIL = (190, 36, 18)
SHELF_W, SHELF_ROW = 300, 22   # Shelf card, files dragged onto the notch (Dec 8)
TOAST_FOR = 1.8                # seconds a toast like "Mic muted" stays on the pill
AGENDA_ROW = 40                # next calendar event row on the Today card (Dec 8)
SOON_MIN = 30                  # the closed pill shows the countdown this many minutes before
BUBBLE_ALERT = (170, 36, 18)
MAIL_X = 22     # dismiss x on the mail chip (Marcus Dec 7)
ASK_W, ASK_H = 380, 128
BUBBLE_LIST_W, LIST_ROW, LIST_HEAD, LIST_PAD = 360, 40, 44, 20
LIST_MAX_ROWS = 5   # was 6, room for the token strip (Dec 5)
TOKENS_H = 40       # token strip under the terminal list (Marcus Dec 5)
USAGE_H = 22        # session %, reset time and week % under the Claude Code title (Marcus Dec 8)
CD_ROW = 44         # one row of countdowns on the Today card (Marcus Dec 5)
STATS_W, STATS_H = 400, 300   # token stats card, wide for the heatmap (Marcus Dec 5)
CAP_W, CAP_ROW = 460, 30      # Brain capture card, Alt+Space (Marcus picked design 2 Card, Dec 5)
LATER_TILE = 40               # Send later time tiles (design B, Dec 6)
LATER_COL = QColor("#5E5CE6")   # Apple indigo, the Later badge and card colour
LATER_W, LATER_ROW = 320, 26  # Later card page
WEEK_H = 268                  # Where did my week go card, 4th face (Dec 5)
INBOX_H = 222                 # Inbox swipe card, type inbox in the capture card (Dec 5)
HEAT_COLS, HEAT_CELL, HEAT_GAP = 22, 12, 3   # about 5 months of square days, narrow card (Dec 5)
HEAT_AHEAD = 4      # weeks kept ahead of today once it rolls

CLOSE_DELAY = 0.25   # seconds the pill stays open after the mouse leaves
HIDE_AFTER = 10.0    # seconds the notch stays after the mouse leaves the top area
WAKE_ZONE_H = 14     # the top strip of the screen that wakes the notch

FAMILY = "Inter"        # main font, bold and bright (Marcus, Dec 4)
MONO = "Geist Mono"      # typewriter font for the terminal list details


REGULAR = QFont.DemiBold   # plain text is semibold, titles are bold


def font(size, weight=None, family=None):
    f = QFont(family or FAMILY)
    f.setPixelSize(size)
    f.setWeight(REGULAR if weight is None else weight)
    try:  # variable font files need the weight set on the axis too
        f.setVariableAxis(QFont.Tag("wght"), float((REGULAR if weight is None else weight).value))
    except Exception:
        pass
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def squircle(r: QRectF, rad: float) -> QPainterPath:
    """Rounded rect with smooth Apple style corners."""
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p = QPainterPath()
    if w <= 0.5 or h <= 0.5:
        return p
    rad = max(0.0, min(rad, w / 2, h / 2))
    e = min(rad * 1.4, w / 2, h / 2)              # where the curve starts
    blend = 0.0 if rad == 0 else max(0.0, min(1.0, (rad * 1.4 - e) / (rad * 0.4)))
    c = e * (0.30 + 0.148 * blend)                # handle length
    p.moveTo(x + e, y)
    p.lineTo(x + w - e, y)
    p.cubicTo(x + w - c, y, x + w, y + c, x + w, y + e)
    p.lineTo(x + w, y + h - e)
    p.cubicTo(x + w, y + h - c, x + w - c, y + h, x + w - e, y + h)
    p.lineTo(x + e, y + h)
    p.cubicTo(x + c, y + h, x, y + h - c, x, y + h - e)
    p.lineTo(x, y + e)
    p.cubicTo(x, y + c, x + c, y, x + e, y)
    p.closeSubpath()
    return p


def weather_icon(p, r, kind, day=True):
    """Small drawn weather icons: clear, partly, cloud, fog, rain, snow, storm."""
    x, y, w = r.x(), r.y(), r.width()
    # Colours (Marcus Dec 4, no more all gray). Warm sun, pale gold moon,
    # soft blue white cloud, darker slate cloud for rain, snow and storm.
    sun, sun_edge, moon = QColor("#FFD60A"), QColor("#FF9F0A"), QColor("#FFE7A3")
    if kind in ("rain", "storm"):
        cloud_c = QColor("#8E9BB3")
    elif kind == "snow":
        cloud_c = QColor("#C9D6E8")
    elif kind == "partly":
        cloud_c = QColor("#F2F6FC")
    else:
        cloud_c = QColor("#D5E0EE")
    if THEME == "light":            # pale clouds vanish on a light card (Dec 6)
        cloud_c, moon = cloud_c.darker(150), moon.darker(125)
    p.save()
    p.setPen(Qt.NoPen)

    def body(cx, cy, rad):
        if day:
            g = QRadialGradient(QPointF(cx - rad * 0.3, cy - rad * 0.3), rad * 1.4)
            g.setColorAt(0, sun)
            g.setColorAt(1, sun_edge)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), rad, rad)
            pen = QPen(sun_edge, w * 0.07)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for k in range(8):
                a = k * math.pi / 4
                p.drawLine(QPointF(cx + math.cos(a) * rad * 1.45, cy + math.sin(a) * rad * 1.45),
                           QPointF(cx + math.cos(a) * rad * 1.85, cy + math.sin(a) * rad * 1.85))
            p.setPen(Qt.NoPen)
        else:
            m = QPainterPath()
            m.addEllipse(QPointF(cx, cy), rad * 1.3, rad * 1.3)
            c = QPainterPath()
            c.addEllipse(QPointF(cx + rad * 0.75, cy - rad * 0.55), rad * 1.1, rad * 1.1)
            p.fillPath(m.subtracted(c), moon)

    def cloud(ox, oy, s):
        c = QPainterPath()
        c.setFillRule(Qt.WindingFill)
        c.addEllipse(QRectF(ox, oy + s * 0.35, s * 0.5, s * 0.45))
        c.addEllipse(QRectF(ox + s * 0.2, oy + s * 0.1, s * 0.55, s * 0.6))
        c.addEllipse(QRectF(ox + s * 0.5, oy + s * 0.3, s * 0.45, s * 0.5))
        c.addRoundedRect(QRectF(ox + s * 0.15, oy + s * 0.45, s * 0.65, s * 0.35), s * 0.1, s * 0.1)
        p.fillPath(c.simplified(), cloud_c)

    if kind == "clear":
        body(x + w / 2, y + w / 2, w * 0.26)
    elif kind == "partly":
        body(x + w * 0.38, y + w * 0.36, w * 0.18)
        cloud(x + w * 0.15, y + w * 0.3, w * 0.85)
    else:
        top = kind in ("rain", "snow", "storm")
        cloud(x, y + (0 if top else w * 0.08), w)
        if kind == "rain":
            pen = QPen(QColor("#40A9FF"), w * 0.08)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for k in range(3):
                bx = x + w * (0.3 + k * 0.2)
                p.drawLine(QPointF(bx, y + w * 0.86), QPointF(bx - w * 0.06, y + w * 1.0))
        elif kind == "snow":
            p.setBrush(QColor("#BFE6FF"))
            for k in range(3):
                p.drawEllipse(QPointF(x + w * (0.3 + k * 0.2), y + w * 0.93), w * 0.05, w * 0.05)
        elif kind == "storm":
            b = QPainterPath()
            b.moveTo(x + w * 0.52, y + w * 0.7)
            b.lineTo(x + w * 0.38, y + w * 0.92)
            b.lineTo(x + w * 0.5, y + w * 0.92)
            b.lineTo(x + w * 0.42, y + w * 1.08)
            b.lineTo(x + w * 0.64, y + w * 0.82)
            b.lineTo(x + w * 0.52, y + w * 0.82)
            b.closeSubpath()
            p.fillPath(b, sun)
        elif kind == "fog":
            pen = QPen(QColor("#A9B4C4"), w * 0.07)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for k in range(2):
                yy = y + w * (0.9 + k * 0.12)
                p.drawLine(QPointF(x + w * 0.15, yy), QPointF(x + w * 0.85, yy))
    p.restore()


class Spring:
    """One animated number. Light bounce, settles in about half a second."""

    def __init__(self, v, k=260.0, damp=0.82):
        self.v, self.t, self.vel = float(v), float(v), 0.0
        self.k, self.c = k, 2 * math.sqrt(k) * damp

    def step(self, dt):
        a = self.k * (self.t - self.v) - self.c * self.vel
        self.vel += a * dt
        self.v += self.vel * dt
        if abs(self.t - self.v) < 0.05 and abs(self.vel) < 0.5:
            self.v, self.vel = self.t, 0.0

    def busy(self):
        return self.v != self.t or self.vel != 0.0


class Shape:
    """Width, height and corner of one piece, all springs."""

    def __init__(self, w, h, r):
        self.w, self.h, self.r = Spring(w), Spring(h), Spring(r)
        self.mode = None          # what is drawn inside
        self.old_mode = None
        self.fade = 1.0           # 0 to 1 cross fade between old and new
        self.slide = 0            # page flips slide sideways, -1 or 1, 0 just fades
        self.next_slide = 0

    def target(self, w, h, r):
        self.w.t, self.h.t, self.r.t = w, h, r

    def set_mode(self, m):
        if m != self.mode:
            self.old_mode, self.mode, self.fade = self.mode, m, 0.0
            self.slide, self.next_slide = self.next_slide, 0

    def step(self, dt):
        for s in (self.w, self.h, self.r):
            s.step(dt)
        if self.fade < 1.0:
            self.fade = min(1.0, self.fade + dt / 0.35)

    def busy(self):
        return any(s.busy() for s in (self.w, self.h, self.r)) or self.fade < 1.0
