"""The notch window. Design B, Split Activities (final Dec 3).
Black song pill in the middle, terminal bubble to its right.
Everything is painted by hand so the shapes can morph smoothly."""
import ctypes
from ctypes import wintypes
import logging
import json
import math
import os
import random
import time
from pathlib import Path

from PySide6.QtCore import QFileInfo, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QDrag, QFont, QFontMetricsF, QLinearGradient,
                           QBrush, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QWidget

from . import areas as area_cfg
from . import glass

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
FACES = ("song", "hand", "rem", "later", "today", "week", "shelf")   # pages of the card, swipe or dots (rem Dec 6, shelf Dec 8)
CARDS = ("open", "hand", "rem", "later", "today", "week", "shelf", "set")
CLOSED = ("rest", "cover", "talk", "capdone", "dots", "alert", "mail", "toast")   # small pill shapes   # pill modes that are an open card
TALK_W, TALK_H = 440, 66                 # dictation bar, two lines (was 380 by 44, Marcus Dec 10)
REM_W, REM_ROW, REM_CAP = 440, 24, 22   # was 320, wider so more of each line shows (Marcus Dec 8)
REM_W_WIDE, HAND_W_WIDE = 500, 330   # cards widen a little when opened up, like the token card (Marcus Dec 8)
SET_W, SET_ROW, SET_TILE = 300, 28, 52    # Settings card, gear on the song card (Marcus Dec 6)     # Reminders card, next to Handoffs (Marcus Dec 6)
REM_MAX = {"due": 4, "tasks": 3, "coming": 2}   # rows shown per list, the caption has the full count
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


class NotchWindow(QWidget):
    control = Signal(str)  # prev, playpause, next, shuffle, repeat
    volume = Signal(float)  # Spotify volume 0 to 1 from the slider
    opened = Signal()       # the song card opened, time to read the volume
    answer = Signal(str)    # allow, deny or vscode for the oldest permission ask
    seen = Signal(str)     # a finished terminal was looked at
    handoff = Signal(str, str)   # ("copy" or "undo", blurb id)
    output = Signal(str)         # sound output picked, a key from sound.DEVICES
    jump = Signal(str)           # open this chat in VS Code, by session id (Dec 5)
    act = Signal(str, str)       # start, journal, night, file, brain, mail (Dec 5)
    rem = Signal(str, object)    # tick, snooze or undo plus the reminder or task dict (Dec 6)
    setting = Signal(str, object)   # a change on the Settings card, app.py saves it (Dec 6)
    later = Signal(str, str)     # edit, cancel, now or open plus a Send later job id (Dec 6)
    shelf = Signal(str, object)  # add (list of paths), remove or open (one path), Shelf card (Dec 8)

    def __init__(self, state):
        super().__init__(None)
        self.state = state
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFixedSize(WIN_W, WIN_H)
        self.setMouseTracking(True)

        self.pill = Shape(*PILL["rest"])
        self.bub = Shape(0, 36, 18)
        self.bub_on = Spring(0.0)          # 0 hidden, 1 shown
        self.hover = None                  # None, "pill", "bubble"
        self.left_at = 0.0
        self.t0 = time.monotonic()
        self.last = self.t0
        self.buttons = {}                  # control name to rect, open state only
        self.ticker_x = 0.0
        self.shown = Spring(1.0, k=200.0, damp=1.0)   # whole notch, 0 hidden, 1 shown
        self.last_near = time.monotonic()             # last time the mouse was up top
        self.click_through = False
        self.dragging = False              # volume slider held down
        self.slider = None                 # volume slider rect, open state only
        self.flash = ("", 0.0)             # short message like "Link copied" and when
        self.ask_buttons = {}              # allow, deny, vscode rects on the ask card
        self.face = "song"                 # song or hand, which side of the open card
        self.open_area = None              # the one Handoffs area unfolded
        self.hand_all = False              # Open all on the Handoffs card (Dec 8)
        self.hand_open = None              # blurb id opened by a click, Start and Copy (Dec 18)
        self.hand_scroll, self.hand_scroll_max = 0.0, 0.0   # scroll inside the opened blurb (Dec 18)
        self.hand_scroll_to = 0.0          # smooth scroll eases hand_scroll toward this (Marcus Dec 18)
        self.hand_scroll_timer = QTimer(self)
        self.hand_scroll_timer.setInterval(16)
        self.hand_scroll_timer.timeout.connect(self.hand_scroll_step)
        self.undo_info = None              # (blurb id, label, time) after a copy
        self.wheel_acc, self.wheel_last, self.wheel_armed = 0.0, 0.0, True
        self.sound_open = False            # device row under the volume, toggled by the button
        self.row_rects = {}                # terminal id to its row in the list, for clicks
        self.compact_rects = {}            # terminal id to its compact button, red rows only (Dec 7)
        self.bub_face = "list"             # list or stats, the token card (Dec 5)
        self.bub_dots = {}                 # list and stats page dots under the bubble
        self.odo = None                    # odometer value shown, rolls up to the real total
        self.cap = None                    # Brain capture controller, set by app.py (Dec 5)
        self.inbox = None                  # Inbox swipe, set by app.py
        self.keys = None                   # key catcher, holds the inbox toast line
        self.cap_buttons = {}              # result rows on the capture card
        self.rem_items = []                # rows on the Reminders card, by index
        self.rem_flash = None              # (message, time) after a tick or snooze
        self.rem_open = None               # the reminder line opened by a click
        self.light = False                 # light mode on, set by app.py from settings (Dec 6)
        self.pill_black = True             # small pill stays black in light mode
        self.glass = False                 # frosted glass look, set by app.py (Dec 8)
        self.glass_pm, self.glass_scale, self.glass_key = None, 1.0, None
        self.glass_live = True             # glass shows the screen behind, not the wallpaper (Dec 8)
        self.live = glass.LiveGrab()       # what is on screen behind the notch (Dec 8)
        self.auto_light = False            # screen behind is bright, glass flips light (Dec 8, option B)
        self.lightk = Spring(0.0, k=200.0, damp=1.0)   # 0 dark glass, 1 light glass, fades between
        self.live.start()
        self.cfg = {}                      # the notch settings, shared with app.py
        self.set_page = None               # settings sub page, cities, countdowns or cards
        self.screen_label = lambda: "Main"
        self.confetti = []                 # falling pieces, each a dict (Dec 6)
        self.party = None                  # (banner text, start time) while it plays
        self.startup_on = lambda: False
        self.toast = None                  # (text, kind, time), "Mic muted" and shelf lines (Dec 8)
        self.drop_in = False               # files being dragged over the notch
        self.shelf_press = None            # (row, press point) until it turns into a drag or a click
        self.icons = {}                    # path to its Windows file icon, 16 px
        self.mic_key = "Ctrl+Alt+M"        # set by app.py, named in the muted toast
        self.setAcceptDrops(True)

        self.painted_at = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        state.changed.connect(self.relayout)
        self.relayout()

    # ---- placement ------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        # never shows up in screen share, recordings or screenshots (Marcus Dec 4)
        WDA_EXCLUDEFROMCAPTURE = 0x11
        ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), WDA_EXCLUDEFROMCAPTURE)

    def place_on(self, screen):
        g = screen.geometry()
        self.move(int(g.x() + (g.width() - WIN_W) / 2), g.y())

    # ---- what each piece should look like right now --------------------
    def bubble_dots(self):
        ts = self.state.d.terminals
        return ([t for t in ts if t.status == "working"]
                + [t for t in ts if t.status == "done" and not t.seen])

    # ---- confetti at each new billion tokens (Marcus Dec 6) -------------
    PARTY_FILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "confetti.json"
    PARTY_COLOURS = ("#FF453A", "#FF9F0A", "#FFD60A", "#30D158", "#64D2FF", "#0A84FF", "#BF5AF2", "#FF375F")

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

    def relayout(self):
        d = self.state.d
        self.check_party()
        needs = self.state.needs()
        dots = self.bubble_dots()
        has_bubble = bool(dots or needs or d.session_pct is not None)

        if self.cap and self.cap.active and self.cap.mode == "inbox" and self.inbox:
            ib = self.inbox
            key = (ib.i, len(ib.items), ib.loading, ib.status)
            if key != getattr(self, "inbox_key", None):     # new email, slide the card
                self.inbox_key = key
                face = "inboxB" if self.pill.mode == "inboxA" else "inboxA"
                self.inbox_faces = getattr(self, "inbox_faces", {})
                self.inbox_faces[face] = ib.current()
                if self.pill.mode in ("inboxA", "inboxB"):
                    self.pill.next_slide = ib.last_dir
                self.pill.set_mode(face)
            h = INBOX_H if ib.current() else 150
            self.pill.target(CAP_W, h, OPEN_PAD + ART_R)
            self.bub_on.t = 0.0
            self.timer.start(16)
            return
        if self.cap and self.cap.active:          # Brain capture card wins over everything
            self.inbox_key = None
            if self.cap.flash:
                self.pill.target(self.chip_w(self.cap.flash) + 10, 40, 20)
                self.pill.set_mode("capdone")
            else:
                self.pill.target(CAP_W, self.cap_h(), OPEN_PAD + ART_R)
                self.pill.set_mode("cap")
            self.bub_on.t = 0.0
            self.timer.start(16)
            return
        card = {"hand": "hand", "rem": "rem", "later": "later", "today": "today", "week": "week",
                "shelf": "shelf", "set": "set"}.get(self.face, "open")
        if d.asks and not d.dictating:
            pm = card if self.hover == "pill" else "rest"
            bm = "ask"
        elif d.dictating:
            pm, bm = "talk", None
        elif (self.hover == "bubble" and (d.terminals or d.session_pct is not None or d.tokens)
              and (needs or not d.mails)):   # usage and tokens show with 0 terminals (Marcus Dec 10)
            # a waiting mail keeps its bubble under the mouse so a click opens it
            pm, bm = "cover", ("stats" if self.bub_face == "stats" and d.tokens else "list")
            for t in d.terminals:
                if t.status == "done" and not t.seen:
                    t.seen = True
                    self.seen.emit(t.id)
        elif self.hover == "pill":
            pm, bm = card, ("alert" if needs else "mail" if d.mails else "dots") if (has_bubble or d.mails) else None
        else:
            pm, bm = "rest", ("alert" if needs else "mail" if d.mails else "dots") if (has_bubble or d.mails) else None
        if self.hover != "bubble":
            self.bub_face = "list"
        if pm == "rest" and self.toast_on():      # "Mic muted" and shelf lines (Dec 8)
            pm = "toast"
        if pm not in CARDS:           # closed card starts on the song side again
            self.face, self.open_area, self.sound_open = "song", None, False
            self.hand_open = None
            self.set_page = None
            self.hold_h = 0.0

        w, h, r = PILL[pm]
        just_opened = pm in CARDS and self.pill.mode not in CARDS
        if pm == "open":
            h = (OPEN_H_SONG if d.track.title else OPEN_H_EMPTY) + FOOT
            if self.sound_open:          # picker works with or without Spotify (Marcus Dec 4)
                h += SOUND_ROW
        if pm == "hand":
            h = self.hand_layout()[0]
            w = self.hand_w()
        if pm == "today":
            h = self.today_h()
        if pm == "week":
            h = WEEK_H
        if pm == "rem":
            h = self.rem_layout()[0]
            w = self.rem_w()
        if pm == "later":
            h = self.later_layout()[0]
        if pm == "set":
            h = self.set_h()
        if pm == "shelf":
            h = self.shelf_h()
        if pm == "toast":
            w = self.chip_w(self.toast[0]) + 4
        if pm == "talk":
            w, h, r = TALK_W, TALK_H, 24     # two line captions, Marcus picked B plus A and C bits (Dec 10)
        if pm == "rest" and d.track.title:
            tw = QFontMetricsF(font(12, QFont.Bold)).horizontalAdvance(d.track.title)
            w = max(96, min(190, 38 + tw + 16))      # fits the title, no dead space (audit)
        if pm == "rest" and not d.track.title:
            w, h, r = 36, 36, 18          # nothing playing, just the Spotify logo (Dec 4)
        if pm == "rest":
            w += self.rest_extra()        # muted mic and a meeting soon sit at the right end (Dec 8)
        self.pill.target(w, h, r)
        self.pill.set_mode(pm)
        if just_opened:          # after set_mode, so the volume update cannot loop back here
            QTimer.singleShot(0, self.opened.emit)
        if bm == "dots":
            self.bub.target(max(52, 28 + self.dots_w(dots) + self.pct_gap()
                                + self.pct_w()), 36, 18)
        elif bm == "alert":
            self.bub.target(self.chip_w(self.alert_text()), 36, 18)
        elif bm == "mail":
            self.bub.target(self.chip_w(self.mail_text()) + MAIL_X, 36, 18)   # room for the x (Dec 7)
        elif bm == "ask":
            self.bub.target(ASK_W, ASK_H, 26)
        elif bm == "list":
            rows = min(len(d.terminals), LIST_MAX_ROWS) or 1     # 0 terminals keeps one quiet line
            extra = TOKENS_H + FOOT + 4 if d.tokens else 0      # token strip and page dots (Dec 5)
            self.bub.target(BUBBLE_LIST_W, self.list_head() + rows * LIST_ROW + 12 + extra, 28)
        elif bm == "stats":
            self.bub.target(STATS_W, STATS_H, 28)
        if bm:
            self.bub.set_mode(bm)
        self.bub_on.t = 1.0 if bm else 0.0
        self.timer.start(16)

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
        from .tokens import short
        tk = self.state.d.tokens
        return short(tk.get("today", 0)) if tk else ""

    def tok_w(self):
        """Bolt, gap and today's tokens, plus the gap before it."""
        t = self.tok_text()
        if not t:
            return 0
        lead = 10 if (self.pct_text() or self.bubble_dots()) else 0
        return lead + 12 + QFontMetricsF(font(13, QFont.Bold)).horizontalAdvance(t)

    # -- Handoffs card: folded list of areas, one area open at a time
    def hand_groups(self):
        groups = {}
        for b in self.state.d.handoffs:
            groups.setdefault(b.get("area"), []).append(b)
        return [(a, groups[a]) for a in AREA_ORDER if a in groups]

    def hand_layout(self):
        """Card height and rows, each row (kind, data, y offset from the card top).
        kind is sec (area row) or blurb. Kept inside the window height."""
        P = OPEN_PAD
        groups = self.hand_groups()
        if self.open_area not in [a for a, _ in groups]:
            self.open_area = None
        open_set = {a for a, _ in groups} if self.hand_all else {self.open_area}
        ob = next((b for a, its in groups if a in open_set for b in its
                   if b.get("id") == self.hand_open), None)
        if ob is None:
            self.hand_open = None
        oh = self.hand_open_h(ob) if ob else HAND_ROW
        rows, y = [], P + HAND_HEAD
        self.sec_h = HAND_SEC
        if not groups:
            return P + HAND_HEAD + 40 + FOOT + 8, rows
        # the opened blurb takes its extra height first, the rest is shared
        avail = WIN_H - TOP - 4 - (P + HAND_HEAD + FOOT + 12) - (oh - HAND_ROW)
        n = len(groups)
        # open all (Marcus Dec 8) unfolds every area, else just the one clicked
        need = sum(len(its) * HAND_ROW + 4 for a, its in groups if a in open_set)
        # open areas get room for every blurb, the area rows shrink to make it
        self.sec_h = sec = max(22, min(HAND_SEC, (avail - need) // n))
        room = avail - n * sec
        # share the room, one blurb per open area per round, newest first
        take = {a: 0 for a, _ in groups if a in open_set}
        left = room
        while take and left >= HAND_ROW + 4:
            grew = False
            for a, its in groups:
                if a in take and take[a] < len(its):
                    extra = HAND_ROW + (4 if take[a] == 0 else 0)
                    if left >= extra:
                        take[a] += 1
                        left -= extra
                        grew = True
            if not grew:
                break
        for a, items in groups:
            rows.append(("sec", (a, items), y))
            y += sec
            if a in take:
                shown = list(reversed(items))[:max(1, take[a]) if a == self.open_area else take[a]]
                if ob is not None and ob in items and ob not in shown and shown:
                    shown[-1] = ob                      # keep the opened one in view
                for b in shown:
                    rows.append(("blurb", b, y))
                    y += oh if b is ob else HAND_ROW
                if take[a] or a == self.open_area:
                    y += 4
        return y + FOOT + 12, rows

    def hand_open_text(self, b):
        """Blurb body for the opened row, the /start line left out (the title says it)."""
        lines = (b.get("text") or "").splitlines()
        if lines and lines[0].startswith("/start"):
            first = lines[0].split(".", 1)
            lines[0] = first[1].strip() if len(first) > 1 else ""
        return "\n".join(l for l in lines if l.strip())

    def hand_open_h(self, b):
        """Height of an opened blurb, title, up to 10 lines of text, then the buttons."""
        w = self.hand_w() - OPEN_PAD * 2 - 17
        fm = QFontMetricsF(font(11))
        th = min(10 * fm.lineSpacing(), fm.boundingRect(
            QRectF(0, 0, w, 2000), Qt.TextWordWrap, self.hand_open_text(b)).height())
        return 6 + 20 + 4 + th + 10 + 26 + 8

    def hand_w(self):
        """Handoffs card grows wider once areas are open, so titles fit (Marcus Dec 8)."""
        return HAND_W_WIDE if (self.hand_all or self.open_area) else OPEN_W

    def rem_w(self):
        """Reminders card grows wider while a line is opened (Marcus Dec 8)."""
        return REM_W_WIDE if self.rem_open else REM_W

    def undo_active(self):
        return self.undo_info and time.monotonic() - self.undo_info[2] < UNDO_FOR

    # ---- geometry of the two pieces in window coordinates ---------------
    def rects(self):
        """Song pill on the left, Claude bubble on the right. When the pill hides
        it shrinks away and the bubble slides into the middle (Marcus Dec 4)."""
        k = max(0.0, min(1.0, self.shown.v))
        pw, ph = self.pill.w.v * k, self.pill.h.v
        on = max(0.0, min(1.0, self.bub_on.v))
        bw = self.bub.w.v * on
        total = pw + (GAP * k + bw if on > 0.01 else 0)
        x0 = (WIN_W - total) / 2
        pr = QRectF(x0, TOP, pw, ph)
        br = QRectF(x0 + pw + GAP * k, TOP, bw, self.bub.h.v)
        return pr, br, on

    # ---- animation loop -------------------------------------------------
    def tick(self):
        now = time.monotonic()
        dt = min(0.05, now - self.last)
        self.last = now
        self.check_hover(now)
        for s in (self.pill, self.bub):
            s.step(dt)
        self.bub_on.step(dt)
        talking = self.state.d.dictating
        alert = bool(self.state.needs() or self.state.d.asks or self.state.d.mails)
        # auto hide: show while the mouse is up top, a terminal needs you or you talk
        if self.hover is not None or self.in_wake_zone():
            self.last_near = now
        capping = bool(self.cap and self.cap.active)
        hide_after = self.cfg.get("hide_after", HIDE_AFTER) if self.cfg.get("auto_hide", True) else 1e9
        # a muted mic stays on screen like a recording light, toasts and drops show too (Dec 8)
        held = bool(self.state.d.mic_muted) or self.toast_on() or self.drop_in
        want = talking or alert or capping or held or (now - self.last_near) < hide_after
        self.shown.t = 1.0 if want else 0.0
        self.shown.step(dt)
        self.set_click_through(self.shown.v < 0.05 and not self.state.d.asks)
        self.feed_live()
        self.check_bright(dt)
        if talking:
            self.ticker_x += dt * 40
        rolling = self.roll_odo(dt)
        partying = self.step_party(dt, now)
        if partying:
            self.last_near = now
        # at rest (slow 120 ms poll) nothing moves, so draw once a second, not 8 times
        # (Marcus Dec 10, efficiency pass). Any change goes back to 16 ms first.
        if self.timer.interval() < 120 or now - getattr(self, "painted_at", 0) >= 1.0:
            self.update()
        idle = not (self.pill.busy() or self.bub.busy() or self.bub_on.busy()
                    or self.shown.busy())
        flashing = (time.monotonic() - self.flash[1] < 1.8 or self.undo_active()
                    or bool(self.state.d.sound.get("busy")))
        if idle and not talking and not alert and not flashing and not rolling and not partying and not capping and self.hover is None:
            self.timer.start(120)   # slow poll for hover, saves battery
        elif self.timer.interval() != 16:
            self.timer.start(16)

    def roll_odo(self, dt):
        """Odometer eases up to the real total after each rescan. True while moving."""
        goal = (self.state.d.tokens or {}).get("all")
        if goal is None:
            return False
        if self.odo is None or self.odo > goal:
            self.odo = float(goal)
        gap = goal - self.odo
        if gap < 1:
            self.odo = float(goal)
            return False
        self.odo += max(gap * min(1.0, dt * 1.4), min(gap, 7919 * dt * 60))
        return self.bub.mode == "stats"

    def in_wake_zone(self):
        p = self.mapFromGlobal(QCursor.pos())
        return 0 <= p.x() < WIN_W and -2 <= p.y() < WAKE_ZONE_H

    def set_click_through(self, on):
        """When hidden, clicks pass straight to whatever is under the notch."""
        if on == self.click_through:
            return
        self.click_through = on
        hwnd = int(self.winId())
        GWL_EXSTYLE, WS_EX_TRANSPARENT, WS_EX_LAYERED = -20, 0x20, 0x80000
        u = ctypes.windll.user32
        st = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
        st = (st | WS_EX_TRANSPARENT | WS_EX_LAYERED) if on else (st & ~WS_EX_TRANSPARENT)
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, st)

    def check_hover(self, now):
        if self.cap and self.cap.active:          # the capture card ignores the mouse position
            return
        if self.shown.v < 0.6 and not self.bub_on.t:   # nothing on screen, no hover
            if self.hover is not None:
                self.hover = None
                self.relayout()
            return
        p = self.mapFromGlobal(QCursor.pos())
        pt = QPointF(p)
        pr, br, on = self.rects()
        if self.pill.mode in CARDS:
            # the card can shrink under the cursor (flip, fold, Undo), so keep the
            # tallest size it had as hover area until the mouse leaves (Marcus Dec 4)
            self.hold_h = max(getattr(self, "hold_h", 0.0), pr.height())
            pr = QRectF(pr.x(), pr.y(), pr.width(), self.hold_h)
        new = None
        if pr.adjusted(-4, -TOP, 4, 4).contains(pt):
            new = "pill"
        elif on > 0.5 and br.adjusted(-4, -TOP, 4, 4).contains(pt):
            new = "bubble"
        if self.dragging or self.drop_in:
            new = "pill"
        if new is None and self.hover is not None:
            if self.left_at == 0.0:
                self.left_at = now
            if now - self.left_at < CLOSE_DELAY:
                return
        self.left_at = 0.0
        if new != self.hover:
            self.hover = new
            self.relayout()

    # ---- clicks ---------------------------------------------------------
    def mousePressEvent(self, e):
        if self.cap and self.cap.active and self.cap.mode == "inbox" and self.keys:
            # the Archive, Later, Task, Open and Undo words are buttons too (Marcus Dec 6)
            for (k, ch), r in getattr(self, "inbox_btns", {}).items():
                if r.contains(e.position()):
                    log.info("inbox click %s", ch or k)
                    self.keys.inbox_key(k, ch)
                    self.keys.changed.emit()
                    self.relayout()
                    return
            return
        if self.cap and self.cap.active:
            i = self.cap_index_at(e.position())     # click puts the caret there, Shift click selects (Dec 8)
            if i is not None and e.button() == Qt.LeftButton:
                self.cap.place(i, select=bool(e.modifiers() & Qt.ShiftModifier))
                self.cap_drag = True
                self.update()
                return
            for key, r in getattr(self, "later_btns", {}).items():
                if r.contains(e.position()):          # a time tile or a chat (Send later)
                    kind, i = key.split(":")
                    if kind == "t" and not self.cap.later_info()["typed"] and int(i) < 5:
                        self.cap.later_pick = int(i)
                    elif kind == "c":
                        self.cap.later_chat = int(i)
                    self.cap.error = ""
                    self.relayout()
                    return
            for i, r in self.cap_buttons.items():
                if r.contains(e.position()):
                    self.act.emit("caprow", str(i))
            return
        if self.bub.mode == "ask":
            for name, r in self.ask_buttons.items():
                if r.adjusted(-4, -4, 4, 4).contains(e.position()):
                    self.answer.emit(name)
                    if name == "vscode" and self.state.d.asks:      # and take him to that chat
                        self.jump.emit(self.state.d.asks[0].get("sid", ""))
                    return
        # click a terminal, or the red needs you bubble, to go to that chat (Marcus Dec 5)
        _, br, on = self.rects()
        if on > 0.5 and br.contains(e.position()):
            if self.bub.mode in ("list", "stats"):
                for face, r in self.bub_dots.items():
                    if r.contains(e.position()):
                        if face != self.bub_face:
                            self.bub.next_slide = 1 if face == "stats" else -1
                            self.bub_face = face
                            self.relayout()
                        return
            if self.bub.mode == "list":
                for tid, r in self.compact_rects.items():   # before the row, the button sits inside it
                    if r.adjusted(-4, -4, 4, 4).contains(e.position()):
                        self.act.emit("compact", tid)
                        return
                for tid, r in self.row_rects.items():
                    if r.contains(e.position()):
                        self.jump.emit(tid)
                        return
            elif self.bub.mode == "mail" and self.state.d.mails:
                # x or right click dismisses, anywhere else opens Outlook (Marcus Dec 7)
                mid = self.state.d.mails[0].get("msgid", "")
                xr = getattr(self, "mail_x_rect", None)
                if e.button() == Qt.RightButton or (xr and xr.adjusted(-6, -6, 6, 6).contains(e.position())):
                    self.act.emit("maildismiss", mid)
                else:
                    self.act.emit("mail", mid)
                return
            elif self.bub.mode == "alert" and self.state.needs():
                self.jump.emit(self.state.needs()[0].id)
                return
        if self.pill.mode in CARDS:
            pos = e.position()
            if (self.pill.mode == "open" and self.slider
                    and self.slider.adjusted(-4, -10, 4, 10).contains(pos)):
                self.dragging = True
                self.set_volume_at(pos.x())
                return
            for name, r in self.buttons.items():
                exact = ":" in name or name == "undo"      # card rows sit close, no slack
                if (r if exact else r.adjusted(-6, -6, 6, 6)).contains(pos):
                    if name.startswith("shelf:"):     # a drag out or a click, decided on move or release
                        self.shelf_press = (int(name[6:]), QPointF(pos))
                        return
                    self.press(name)
                    return

    def press(self, name):
        if name.startswith("set:"):
            self.on_set(name[4:])
        elif name == "gear":
            self.flip("set")
        elif name.startswith("face:"):
            self.flip(name[5:])
        elif name.startswith("sec:"):
            a = name[4:]
            if self.hand_all:                  # from open all, a click keeps just that area
                self.hand_all, self.open_area = False, a
            else:
                self.open_area = None if self.open_area == a else a
            self.relayout()
        elif name == "handall":
            self.hand_all = not self.hand_all
            if not self.hand_all:
                self.open_area = None
            self.relayout()
        elif name.startswith("copy:"):
            hid = name[5:]
            b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
            if b:
                label = f"Copied {AREA_NAME.get(b.get('area'), '')}, {b.get('title', '')}"
                self.undo_info = (hid, label, time.monotonic())
                self.hand_open = None
                self.handoff.emit("copy", hid)
        elif name.startswith("hstart:"):          # Start, a new chat with the blurb typed in (Dec 18)
            hid = name[7:]
            b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
            if b:
                label = f"Started {AREA_NAME.get(b.get('area'), '')}, {b.get('title', '')}"
                self.undo_info = (hid, label, time.monotonic())
                self.hand_open = None
                self.handoff.emit("start", hid)
        elif name.startswith("hopen:"):
            hid = name[6:]
            self.hand_open = None if self.hand_open == hid else hid
            self.hand_scroll = self.hand_scroll_to = 0.0
            self.relayout()
        elif name == "pasteback":
            self.handoff.emit("paste", "")
        elif name.startswith("start:"):
            self.act.emit("start", name[6:])
        elif name.startswith("journal:"):
            self.act.emit("journal", name[8:])
        elif name == "night":
            on = (self.state.d.today or {}).get("night_on")
            if on is not None:
                self.act.emit("night", "off" if on else "on")
        elif name.startswith("file:"):
            files = (self.state.d.today or {}).get("files", [])
            i = int(name[5:])
            if i < len(files):
                self.act.emit("file", files[i][1])
        elif name == "brain":
            self.act.emit("brain", "")
        elif name == "out":
            self.sound_open = not self.sound_open
            self.relayout()
        elif name.startswith("dev:"):
            self.output.emit(name[4:])
        elif name.startswith(("rtick:", "rsnooze:", "rstart:")):
            kind, i = name.split(":")
            i = int(i)
            if i < len(self.rem_items):
                self.rem.emit({"rtick": "tick", "rsnooze": "snooze", "rstart": "start"}[kind],
                              self.rem_items[i])
        elif name.startswith("ropen:"):
            i = int(name[6:])
            if i < len(self.rem_items):
                line = self.rem_items[i]["line"]
                self.rem_open = None if self.rem_open == line else line
                self.relayout()
        elif name.startswith("shelfx:"):          # x takes it off the shelf, the file stays (Dec 8)
            items = self.state.d.shelf or []
            i = int(name[7:])
            if i < len(items):
                self.shelf.emit("remove", items[i]["path"])
        elif name == "agenda":
            self.act.emit("calendar", "")
        elif name.startswith(("ledit:", "lcancel:", "lnow:", "lopen:", "lclear:")):    # Later card (Dec 6)
            kind, jid = name.split(":", 1)
            self.later.emit(kind[1:], jid)
        elif name == "rundo":
            self.rem.emit("undo", {})
            self.rem_flash = None
            self.update()
        elif name == "undo":
            if self.undo_active():
                self.handoff.emit("undo", self.undo_info[0])
            self.undo_info = None
            self.update()
        else:
            self.control.emit(name)

    def flip(self, face=None, step=1):
        """Song card, Handoffs card, Today card, and round again."""
        fs = self.faces()
        if face is None and self.face == "set":     # swiping on Settings goes back to the song
            face = "song"
        cur = fs.index(self.face) if self.face in fs else 0
        new = face or fs[(cur + step) % len(fs)]
        if new != self.face:
            order = fs + ("set",)
            a = order.index(new) if new in order else 0
            b = order.index(self.face) if self.face in order else 0
            self.pill.next_slide = 1 if a > b else -1
        self.face = new
        if self.face == "hand" and self.open_area is None:
            g = self.hand_groups()
            if len(g) == 1:                       # only one area waiting, open it
                self.open_area = g[0][0]
        self.relayout()

    def wheelEvent(self, e):
        """Sideways trackpad swipe or mouse wheel over the open card flips it.
        One flip per gesture. Over the terminal list it flips to the token stats
        card and back the same way (Marcus Dec 5)."""
        on_bubble = self.hover == "bubble" and self.bub.mode in ("list", "stats")
        if self.pill.mode not in CARDS and not on_bubble:
            return
        d = e.angleDelta()
        # an opened handoff scrolls its text up and down, a sideways swipe still flips (Dec 18)
        if (not on_bubble and self.face == "hand" and self.hand_open
                and abs(d.y()) > abs(d.x()) and self.hand_scroll_max > 0):
            px = e.pixelDelta().y()               # trackpads give pixels, follow them 1 to 1
            step = px if px else QFontMetricsF(font(11)).lineSpacing() * 3 * d.y() / 120
            self.hand_scroll_to = min(max(self.hand_scroll_to - step, 0.0), self.hand_scroll_max)
            self.wheel_last = time.monotonic()
            if not self.hand_scroll_timer.isActive():
                self.hand_scroll_timer.start()
            return
        now = time.monotonic()
        if now - self.wheel_last > 0.3:
            self.wheel_acc, self.wheel_armed = 0.0, True
        self.wheel_last = now
        self.wheel_acc += d.x() if abs(d.x()) > abs(d.y()) else d.y()
        if self.wheel_armed and abs(self.wheel_acc) >= 60:
            self.wheel_armed = False
            if on_bubble:
                if self.state.d.tokens:
                    self.bub_face = "list" if self.bub_face == "stats" else "stats"
                    self.bub.next_slide = 1 if self.bub_face == "stats" else -1
                    self.relayout()
            else:
                self.flip(step=-1 if self.wheel_acc > 0 else 1)

    def hand_scroll_step(self):
        """Ease toward the target each frame, like iOS, a wheel notch glides (Dec 18)."""
        gap = self.hand_scroll_to - self.hand_scroll
        if abs(gap) < 0.5 or not self.hand_open:
            self.hand_scroll = self.hand_scroll_to if self.hand_open else 0.0
            self.hand_scroll_timer.stop()
        else:
            self.hand_scroll += gap * 0.25
        self.update()

    def mouseDoubleClickEvent(self, e):
        if self.cap and self.cap.active and self.cap.mode != "inbox":
            i = self.cap_index_at(e.position())
            if i is not None:                     # double click selects the word (Dec 8)
                self.cap.select_word(i)
                self.cap_drag = False
                self.update()
                return
        self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if getattr(self, "cap_drag", False) and e.buttons() & Qt.LeftButton and self.cap and self.cap.active:
            geo = getattr(self, "cap_text_geo", None)
            if geo:                               # drag selects, off the line it still follows x
                r = geo[0]
                pt = QPointF(min(max(e.position().x(), r.left() + 1), r.right() - 1), r.center().y())
                i = self.cap_index_at(pt)
                if i is not None:
                    self.cap.place(i, select=True)
                    self.update()
            return
        if self.dragging:
            self.set_volume_at(e.position().x())
        if self.shelf_press and e.buttons() & Qt.LeftButton:
            i, at = self.shelf_press
            if (e.position() - at).manhattanLength() >= QApplication.startDragDistance():
                self.shelf_press = None
                self.drag_out(i)

    def mouseReleaseEvent(self, e):
        self.dragging = False
        self.cap_drag = False
        if self.shelf_press:                  # a plain click opens the file
            i = self.shelf_press[0]
            self.shelf_press = None
            items = self.state.d.shelf or []
            if i < len(items) and not items[i].get("missing"):
                self.shelf.emit("open", items[i]["path"])

    def set_volume_at(self, px):
        r = self.slider
        v = max(0.0, min(1.0, (px - r.x()) / r.width()))
        self.state.d.volume = v
        self.volume.emit(v)
        self.update()

    # ---- painting -------------------------------------------------------
    def paintEvent(self, _):
        self.painted_at = time.monotonic()   # paint check in app.check_alive (Dec 10)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        pr, br, on = self.rects()
        k = max(0.0, min(1.0, self.shown.v))
        if k > 0.01:
            # the pill hides by shrinking up into the top edge and fading
            p.save()
            c = pr.center()
            p.translate(c.x(), TOP)
            p.scale(0.55 + 0.45 * k, 0.55 + 0.45 * k)
            p.translate(-c.x(), -TOP - (1 - k) * 30)
            full = QRectF(c.x() - self.pill.w.v / 2, pr.y(), self.pill.w.v, pr.height())
            self.draw_piece(p, self.pill, full, k, self.draw_pill)
            p.restore()
        if on > 0.01 and br.width() > 1:
            if self.bub.mode in ("alert", "ask", "mail"):
                self.draw_glow(p, br, self.bub.r.v, BLUE if self.bub.mode == "mail" else RED)
            self.draw_piece(p, self.bub, br, on, self.draw_bubble)
        if self.confetti or self.party:
            self.draw_party(p)
        p.end()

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

    def draw_piece(self, p, shape, rect, alpha, painter_fn):
        path = squircle(rect, shape.r.v)
        p.save()
        p.setOpacity(alpha)
        # background, a closed black pill fades to the light card as it grows
        a, b = self.theme_of("rest"), self.theme_of("open")
        t = 0.0 if not self.light else (1.0 if a == b else max(0.0, min(1.0, (shape.h.v - 44) / 70)))
        if self.glass:
            t = max(t, self.lightk.v)            # auto flip over bright screens
        if self.glass and (self.glass_pm is not None or self.live.frame):
            self.draw_glass(p, path, rect, t, shape)
        else:
            bg = mix(QColor(THEMES["dark"]["BLACK"]), QColor(THEMES["light"]["BLACK"]), t)
            p.fillPath(path, bg)
        use_theme("light" if t > 0.5 else "dark")
        if not (self.glass and (self.glass_pm is not None or self.live.frame)):
            p.setPen(QPen(EDGE, 1))
            p.drawPath(path)
        p.setClipPath(path)
        f = shape.fade
        e = 1 - (1 - f) ** 3                      # ease out, like iOS paging
        dx = 36 * shape.slide
        if shape.old_mode and f < 1.0:
            p.save()
            p.translate(-dx * e, 0)
            p.setOpacity(alpha * max(0.0, 1 - f / 0.4))
            use_theme(self.theme_of(shape.old_mode))
            painter_fn(p, shape.old_mode, rect)
            p.restore()
        p.save()
        p.translate(dx * (1 - e), 0)
        p.setOpacity(alpha * max(0.0, min(1.0, (f - 0.15 if shape.slide else f - 0.25) / 0.75)))
        use_theme(self.theme_of(shape.mode))
        painter_fn(p, shape.mode, rect)
        p.restore()
        p.restore()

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

    def draw_glow(self, p, r, rad, colour=RED):
        pulse = 0.65 + 0.35 * math.sin((time.monotonic() - self.t0) * 3.2)
        p.save()
        for i in range(10, 0, -1):
            c = QColor(colour)
            c.setAlphaF(0.05 * pulse * (11 - i) / 10)
            p.setPen(QPen(c, i * 2.2))
            p.drawPath(squircle(r, rad))
        c = QColor(colour)
        c.setAlphaF(0.95)
        p.setPen(QPen(c, 2))
        p.drawPath(squircle(r.adjusted(-1, -1, 1, 1), rad + 1))
        p.restore()

    # -- pill content
    def draw_pill(self, p, mode, r):
        d = self.state.d
        x, y = r.x(), r.y()
        badge = self.rest_extra() if mode == "rest" else 0
        if mode == "rest" and badge:
            self.draw_rest_extra(p, r)
        if mode == "rest" and not d.track.title:
            self.spotify_logo(p, QRectF(x + 7, y + 7, 22, 22))
        elif mode == "rest":
            self.art(p, QRectF(x + 8, y + 7, 22, 22), 7)
            p.setFont(font(12, QFont.Bold))
            p.setPen(WHITE)
            self.text(p, QRectF(x + 38, y, r.width() - 38 - 14 - badge, 36), d.track.title or "Nothing playing")
        elif mode == "toast":
            self.draw_toast(p, r)
        elif mode == "shelf":
            self.draw_shelf(p, r)
            self.draw_foot(p, r, "shelf")
        elif mode == "cover":
            self.art(p, QRectF(x + 7, y + 7, 22, 22), 7)
        elif mode == "open":
            self.draw_open(p, x, y)
            self.draw_foot(p, r, "song")
        elif mode == "hand":
            self.draw_hand(p, r)
            self.draw_foot(p, r, "hand")
        elif mode == "rem":
            self.draw_rem(p, r)
            self.draw_foot(p, r, "rem")
        elif mode == "later":
            self.draw_later(p, r)
            self.draw_foot(p, r, "later")
        elif mode == "today":
            self.draw_today(p, r)
            self.draw_foot(p, r, "today")
        elif mode == "week":
            self.draw_week(p, r)
            self.draw_foot(p, r, "week")
        elif mode == "set":
            self.draw_set(p, r)
        elif mode == "cap":
            self.draw_cap(p, r)
        elif mode == "capdone":
            self.draw_capdone(p, r)
        elif mode in ("inboxA", "inboxB"):
            self.draw_inbox(p, r, getattr(self, "inbox_faces", {}).get(mode), mode == self.pill.mode)
        elif mode == "talk":
            cy = y + r.height() / 2
            cap = d.caption or ""
            busy = not cap or cap == "Finishing..." or cap.startswith(("Pasted,", "Copied,"))
            self.wave(p, x + 16, cy, live=not busy)
            # padlock icon, open while holding, closed once locked (Marcus Dec 4)
            self.padlock(p, QRectF(x + r.width() - 30, cy - 9, 16, 18), d.locked)
            self.captions(p, QRectF(x + 44, y + 11, r.width() - 44 - 38, r.height() - 22), cap)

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

    def draw_hand(self, p, r):
        """Handoffs card. Areas fold, one opens at a time. Click a blurb to open it
        (whole text, Start and Copy, Marcus Dec 18), or click copy on its row."""
        self.buttons, self.slider = {}, None
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD     # follows the card as it widens
        items = self.state.d.handoffs
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter | Qt.AlignLeft, "Handoffs")
        # Paste back, puts a copied blurb back on the card (Marcus Dec 14)
        tw = QFontMetricsF(p.font()).horizontalAdvance("Handoffs")
        p.setFont(font(11, QFont.Bold))
        pw = QFontMetricsF(p.font()).horizontalAdvance("Paste back")
        pr = QRectF(x + P + tw + 10, y + P - 4, pw + 8, 22)
        self.buttons["pasteback"] = pr
        p.setPen(BLUE if pr.contains(QPointF(self.mapFromGlobal(QCursor.pos()))) else SECONDARY)
        p.drawText(pr, Qt.AlignCenter, "Paste back")
        p.setPen(WHITE)
        if items:
            self.badge(p, x + W - P, y + P + 7, str(len(items)))
        self.caption(p, QRectF(x + P, y + P + 22, 120, 14), "New chat")
        label_right = None
        if len(self.hand_groups()) > 1:        # Open all, Close all (Marcus Dec 8)
            m0 = QPointF(self.mapFromGlobal(QCursor.pos()))
            label = "Close all" if self.hand_all else "Open all"
            p.setFont(font(11, QFont.Bold))
            lw = QFontMetricsF(p.font()).horizontalAdvance(label)
            br = QRectF(x + W - P - lw - 4, y + P + 19, lw + 8, 20)
            self.buttons["handall"] = br
            p.setPen(BLUE if br.contains(m0) else SECONDARY)
            p.drawText(br, Qt.AlignCenter, label)
            label_right = br.left() - 10       # Start label ends before it, no overlap
        self.draw_start_row(p, x, y + P + 40, W, P, label_right)
        h, rows = self.hand_layout()
        if not rows:
            p.setPen(MUTED)
            p.setFont(font(12))
            p.drawText(QRectF(x + P, y + P + HAND_HEAD, W - P * 2, 36), Qt.AlignCenter,
                       "Nothing waiting")
            return
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        for kind, data, oy in rows:
            ry = y + oy
            if ry + 20 > r.bottom() - FOOT:          # still growing, skip rows not shown yet
                break
            if kind == "sec":
                a, its = data
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, self.sec_h)
                self.buttons[f"sec:{a}"] = rect
                p.fillRect(QRectF(x + P, ry, W - P * 2, 1), FILL)
                if rect.contains(m):
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawRoundedRect(rect.adjusted(0, 2, 0, -2), 8, 8)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(AREA_COLOR.get(a, "#8E8E93")))
                p.drawEllipse(QRectF(x + P + 2, ry + self.sec_h / 2 - 3.5, 7, 7))
                p.setPen(WHITE)
                p.setFont(font(13, QFont.Bold))
                name = AREA_NAME.get(a, a)
                p.drawText(QRectF(x + P + 17, ry, 120, self.sec_h), Qt.AlignVCenter | Qt.AlignLeft, name)
                nw = QFontMetricsF(p.font()).horizontalAdvance(name)
                self.badge(p, x + P + 17 + nw + 8, ry + self.sec_h / 2, str(len(its)), left=True)
                self.chevron(p, x + W - P - 6, ry + self.sec_h / 2, self.hand_all or a == self.open_area)
            elif data.get("id") == self.hand_open:   # opened, whole blurb, Start and Copy (Dec 18)
                hid = data.get("id")
                oh = self.hand_open_h(data)
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, oh)
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 10, 10)
                tw = W - P * 2 - 17
                p.setPen(WHITE)
                p.setFont(font(12, QFont.Bold))
                self.text(p, QRectF(x + P + 17, ry + 6, tw, 20), data.get("title") or "Handoff")
                body = self.hand_open_text(data)
                p.setFont(font(11))
                p.setPen(SECONDARY)
                fm = QFontMetricsF(p.font())
                th = min(10 * fm.lineSpacing(),
                         fm.boundingRect(QRectF(0, 0, tw, 2000), Qt.TextWordWrap, body).height())
                full = fm.boundingRect(QRectF(0, 0, tw, 4000), Qt.TextWordWrap, body).height()
                self.hand_scroll_max = max(0.0, full - th)     # the wheel scrolls the rest (Dec 18)
                self.hand_scroll = min(self.hand_scroll, self.hand_scroll_max)
                self.hand_scroll_to = min(self.hand_scroll_to, self.hand_scroll_max)
                p.save()
                p.setClipRect(QRectF(x + P + 17, ry + 30, tw, th))
                p.drawText(QRectF(x + P + 17, ry + 30 - self.hand_scroll, tw, 4000),
                           Qt.TextWordWrap | Qt.AlignLeft, body)
                p.restore()
                if self.hand_scroll_max > 0:                   # thin scroll bar at the right edge
                    bar = max(18.0, th * th / full)
                    top = ry + 30 + (th - bar) * self.hand_scroll / self.hand_scroll_max
                    p.setPen(Qt.NoPen)
                    p.setBrush(GREY)
                    p.drawRoundedRect(QRectF(x + W - P + 1, top, 3, bar), 1.5, 1.5)
                by = ry + 30 + th + 10
                bx = x + P + 17
                p.setFont(font(12, QFont.Bold))
                for label, key, c in (("Start", f"hstart:{hid}", WHITE), ("Copy", f"copy:{hid}", BLUE)):
                    bw = QFontMetricsF(p.font()).horizontalAdvance(label) + 22
                    br = QRectF(bx, by, bw, 26)
                    self.buttons[key] = br
                    p.setPen(Qt.NoPen)
                    p.setBrush(tint(46 if br.contains(m) else 22))
                    p.drawRoundedRect(br, 13, 13)
                    p.setPen(c)
                    p.drawText(br, Qt.AlignCenter, label)
                    bx += bw + 8
                self.buttons[f"hopen:{hid}"] = QRectF(rect.x(), rect.y(), rect.width(), by - rect.y() - 2)
            else:
                rect = QRectF(x + P - 6, ry, W - P * 2 + 12, HAND_ROW)
                hov = rect.contains(m)
                if hov:
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)
                p.setFont(font(11))
                hint = "copy"                        # quick copy stays on the word, the row opens it
                hw = QFontMetricsF(p.font()).horizontalAdvance(hint)
                hr = QRectF(x + W - P - hw - 6, ry, hw + 12, HAND_ROW)
                self.buttons[f"copy:{data.get('id')}"] = hr
                self.buttons[f"hopen:{data.get('id')}"] = rect
                p.setPen((BLUE if hr.contains(m) else GREEN) if hov else GREY)
                p.drawText(QRectF(x + W - P - hw, ry, hw + 2, HAND_ROW), Qt.AlignVCenter, hint)
                p.setPen(WHITE if hov else MUTED)
                p.setFont(font(12))
                self.text(p, QRectF(x + P + 17, ry, W - P * 2 - 17 - hw - 8, HAND_ROW),
                          data.get("title") or "Handoff")

    # -- Reminders card (Dec 6). Today and past due, tasks due, next 7 days.
    def rem_count(self):
        return (self.state.d.reminders or {}).get("count", 0)

    def rem_flash_on(self):
        return self.rem_flash and time.monotonic() - self.rem_flash[1] < REM_FLASH

    def rem_done(self, msg):
        """Called by the app when a tick or snooze lands, "" when it failed."""
        self.rem_flash = (msg, time.monotonic())
        self.update()
        QTimer.singleShot(int(REM_FLASH * 1000) + 50, self.update)

    def rem_badge(self, p, r):
        """Due count at the right end of the closed pill. Red when something is
        past due, yellow when it is only today's."""
        data = self.state.d.reminders or {}
        n = data.get("count", 0)
        late = bool(data.get("past")) or any(t["date"] < data.get("today_iso", "") for t in data.get("tasks", []))
        s = str(n) if n < 100 else "99"
        p.setFont(font(11, QFont.Bold))
        bw = max(18, QFontMetricsF(p.font()).horizontalAdvance(s) + 10)
        br = QRectF(r.right() - 9 - bw, r.center().y() - 9, bw, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(RED if late else YELLOW)
        p.drawRoundedRect(br, 9, 9)
        p.setPen(PURE_W if late else PURE_K)
        p.drawText(br, Qt.AlignCenter, s)

    def rem_open_h(self, item):
        """Height of an opened row, the whole line and its context wrapped, plus buttons."""
        w = self.rem_w() - OPEN_PAD * 2 - 15
        bold = QFontMetricsF(font(12, QFont.Bold))
        h = min(5 * bold.lineSpacing(),            # 5 lines at most, so the buttons stay on the card
                bold.boundingRect(QRectF(0, 0, w, 400), Qt.TextWordWrap, item["what"]).height())
        if item.get("ctx"):
            h += 4 + min(4 * QFontMetricsF(font(11)).lineSpacing(), QFontMetricsF(font(11)).boundingRect(
                QRectF(0, 0, w, 400), Qt.TextWordWrap, item["ctx"]).height())
        return 8 + h + 10 + 26 + 8

    def rem_layout(self):
        """Height and rows. Rows are (kind, item or caption, y offset, height)."""
        data = self.state.d.reminders or {}
        due = (data.get("past") or []) + (data.get("today") or [])
        tasks, coming = data.get("tasks") or [], data.get("coming") or []
        lines = {i["line"] for i in due + tasks + coming}
        if self.rem_open not in lines:
            self.rem_open = None
        opened = self.rem_open is not None

        def build(caps):
            rows, y = [], OPEN_PAD + 30
            if not due and not tasks:
                rows.append(("empty", "Nothing due today", y, 34))
                y += 34
            groups = [("", due, "due"), ("Tasks", tasks, "tasks"), ("Coming up", coming, "coming")]
            for cap, its, k in groups:
                if not its:
                    continue
                shown = its[:caps[k]]
                if opened and self.rem_open not in {i["line"] for i in shown}:
                    hit = [i for i in its if i["line"] == self.rem_open]
                    shown = shown[:-1] + hit if hit else shown     # keep the opened one in view
                if cap:
                    y += 4
                    rows.append(("cap", f"{cap}  {len(its)}" if len(its) > len(shown) else cap, y, REM_CAP))
                    y += REM_CAP
                for i in shown:
                    h = self.rem_open_h(i) if i["line"] == self.rem_open else REM_ROW
                    rows.append(("row", i, y, h))
                    y += h
                if not cap and len(its) > len(shown):
                    rows.append(("more", f"{len(its) - len(shown)} more", y, 18))
                    y += 18
            return y + 6 + FOOT + 12, rows

        # an opened row can make the card too tall for the window. Trim the other
        # lists a row at a time, never the list holding the opened row (it used to
        # drop Coming up whole, so an opened Coming up row vanished, Marcus Dec 6)
        caps = dict(REM_MAX)
        home = next((k for k, its in (("due", due), ("tasks", tasks), ("coming", coming))
                     if any(i["line"] == self.rem_open for i in its)), None)
        h, rows = build(caps)
        for floor in (1, 0):
            for k in ("coming", "tasks", "due"):
                while h > WIN_H - 10 and k != home and caps[k] > floor:
                    caps[k] -= 1
                    h, rows = build(caps)
        if h > WIN_H - 10 and home:          # still too tall, the opened row's own list shrinks too
            caps[home] = 1
            h, rows = build(caps)
        return h, rows

    def draw_rem(self, p, r):
        """Reminders card. Click a row to open it (whole line, context, Done and
        Tomorrow buttons), hover a closed row for quick done and tmrw (Marcus Dec 6)."""
        from datetime import date
        self.buttons, self.slider = {}, None
        data = self.state.d.reminders or {}
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD     # follows the card as it widens
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 140, 22), Qt.AlignVCenter, "Reminders")
        if data.get("count"):
            self.badge(p, x + W - P, y + P + 7, str(data["count"]))
        today = data.get("today_iso") or date.today().isoformat()
        self.rem_items = []
        for kind, item, oy, rh in self.rem_layout()[1]:
            ry = y + oy
            if ry + 18 > r.bottom() - FOOT:          # still growing, skip rows not shown yet
                break
            if kind == "empty":
                p.setPen(MUTED)
                p.setFont(font(12))
                p.drawText(QRectF(x + P, ry, W - P * 2, 28), Qt.AlignVCenter, item)
                continue
            if kind == "cap":
                self.caption(p, QRectF(x + P, ry + 2, 160, 16), item)
                continue
            if kind == "more":
                p.setPen(SECONDARY)
                p.setFont(font(11))
                p.drawText(QRectF(x + P + 15, ry, 160, 16), Qt.AlignVCenter, item)
                continue
            idx = len(self.rem_items)
            self.rem_items.append(item)
            is_open = item["line"] == self.rem_open
            rect = QRectF(x + P - 6, ry, W - P * 2 + 12, rh)
            hov = rect.contains(m)
            late = item["date"] < today
            upcoming = item["date"] > today
            col = (RED if late else GREY if upcoming
                   else QColor(AREA_COLOR.get(item.get("area"), "#FFD60A")) if item["kind"] == "task" else YELLOW)
            d = date.fromisoformat(item["date"])
            day = ("today" if item["date"] == today else f"{d:%a}" if upcoming else f"{d:%b} {d.day}")
            if is_open:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 10, 10)
                p.setBrush(col)
                p.drawEllipse(QRectF(x + P + 2, ry + 8 + 5, 6, 6))
                tw = W - P * 2 - 15
                p.setFont(font(12, QFont.Bold))
                p.setPen(WHITE)
                fmb = QFontMetricsF(p.font())
                th = min(5 * fmb.lineSpacing(),
                         fmb.boundingRect(QRectF(0, 0, tw, 400), Qt.TextWordWrap, item["what"]).height())
                p.save()
                p.setClipRect(QRectF(x + P + 15, ry + 8, tw, th))
                p.drawText(QRectF(x + P + 15, ry + 8, tw, 400), Qt.TextWordWrap | Qt.AlignLeft, item["what"])
                p.restore()
                cy = ry + 8 + th
                if item.get("ctx"):
                    p.setFont(font(11))
                    p.setPen(SECONDARY)
                    ch = min(4 * QFontMetricsF(font(11)).lineSpacing(), QFontMetricsF(p.font()).boundingRect(
                        QRectF(0, 0, tw, 400), Qt.TextWordWrap, item["ctx"]).height())
                    p.save()
                    p.setClipRect(QRectF(x + P + 15, cy + 4, tw, ch))
                    p.drawText(QRectF(x + P + 15, cy + 4, tw, 400), Qt.TextWordWrap | Qt.AlignLeft, item["ctx"])
                    p.restore()
                    cy += 4 + ch
                # buttons, Done and Tomorrow, plus the day at the right
                by = cy + 10
                bx = x + P + 15
                # every row has Tomorrow, tasks too (Marcus Dec 6)
                # Start opens a chat that does it, prompt copied too (Marcus Dec 8)
                acts = [("Start", f"rstart:{idx}", WHITE), ("Done", f"rtick:{idx}", GREEN),
                        ("Tomorrow", f"rsnooze:{idx}", BLUE)]
                p.setFont(font(12, QFont.Bold))
                for label, key, c in acts:
                    bw = QFontMetricsF(p.font()).horizontalAdvance(label) + 22
                    br = QRectF(bx, by, bw, 26)
                    self.buttons[key] = br
                    on = br.contains(m)
                    p.setPen(Qt.NoPen)
                    p.setBrush(tint(46 if on else 22))
                    p.drawRoundedRect(br, 13, 13)
                    p.setPen(c)
                    p.drawText(br, Qt.AlignCenter, label)
                    bx += bw + 8
                p.setFont(font(11))
                p.setPen(RED if late else SECONDARY)
                p.drawText(QRectF(x + W - P - 90, by, 90, 26), Qt.AlignVCenter | Qt.AlignRight, day)
                self.buttons[f"ropen:{idx}"] = QRectF(rect.x(), rect.y(), rect.width(), by - rect.y() - 2)
                continue
            if hov:
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(QRectF(x + P + 2, ry + REM_ROW / 2 - 3, 6, 6))
            p.setFont(font(11))
            fm = QFontMetricsF(p.font())
            if hov:                                   # quick actions, the row itself opens it
                acts = [("tmrw", f"rsnooze:{idx}"), ("done", f"rtick:{idx}")]   # every row (Marcus Dec 6)
                ax = x + W - P
                for label, key in reversed(acts):
                    aw = fm.horizontalAdvance(label)
                    ar = QRectF(ax - aw - 4, ry, aw + 8, REM_ROW)
                    self.buttons[key] = ar
                    on = ar.contains(m)
                    p.setPen(GREEN if on and label == "done" else BLUE if on else MUTED)
                    p.drawText(QRectF(ax - aw, ry, aw + 2, REM_ROW), Qt.AlignVCenter, label)
                    ax -= aw + 12
                right = x + W - P - ax + 4
            else:
                lw = fm.horizontalAdvance(day)
                p.setPen(RED if late else SECONDARY)
                p.drawText(QRectF(x + W - P - lw, ry, lw + 2, REM_ROW), Qt.AlignVCenter, day)
                right = lw + 8
            self.buttons[f"ropen:{idx}"] = rect          # after the actions, so they win the click
            p.setFont(font(12))
            p.setPen(WHITE if hov else (SECONDARY if item.get("done") else MUTED))
            self.text(p, QRectF(x + P + 15, ry, W - P * 2 - 15 - right, REM_ROW), item["what"])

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
        from .later import fmt_when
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
        from .tokens import short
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
        from .tokens import money, short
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

    def draw_start_row(self, p, x, y, W, P, label_right=None):
        """One tap starts a chat on an area, /start already typed (Marcus Dec 5).
        label_right keeps the Start label clear of Open all (Marcus Dec 8)."""
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        n = len(AREA_ORDER)
        if not n:                       # no areas set up yet (Dec 8)
            return
        step = (W - P * 2) / n
        hovered = None
        for i, a in enumerate(AREA_ORDER):
            c = QPointF(x + P + step * i + step / 2, y + 13)
            rect = QRectF(c.x() - 12, c.y() - 12, 24, 24)
            self.buttons[f"start:{a}"] = rect
            hov = rect.adjusted(-2, -2, 2, 2).contains(m)
            if hov:
                hovered = a
            col = QColor(AREA_COLOR.get(a, "#8E8E93"))
            col.setAlphaF(1.0 if hov else 0.22)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(c, 12, 12)
            p.setPen(PURE_K if hov else QColor(AREA_COLOR.get(a, "#FFFFFF")))
            p.setFont(font(9, QFont.Bold))
            p.drawText(rect, Qt.AlignCenter, START_LETTERS.get(a, a[:1].upper()))
        p.setPen(GREEN if hovered else GREY)
        p.setFont(font(11))
        lr = label_right if label_right is not None else x + W - P
        p.drawText(QRectF(x + P + 90, y - 18, max(0, lr - (x + P + 90)), 14), Qt.AlignVCenter | Qt.AlignRight,
                   f"Start {AREA_NAME.get(hovered, '')}" if hovered else "")

    def today_h(self):
        t = self.state.d.today or {}
        files = len(t.get("files", [])[:3])
        rows = -(-len(t.get("countdowns", [])) // 3) or 1
        extra = (36 if t.get("journal", {}) is not None else 0) + (36 if t.get("night_row", True) else 0)
        extra += AGENDA_ROW if self.state.d.agenda is not None else 0     # next event row (Dec 8)
        return OPEN_PAD + 28 + rows * CD_ROW + 6 + extra + (22 + files * 24 if files else 0) + FOOT + 12

    def draw_today(self, p, r):
        """Today card. Countdown, journal, night jobs, speak to the Brain, recent
        files (Marcus Dec 5)."""
        from datetime import date
        self.buttons, self.slider = {}, None
        t = self.state.d.today or {}
        x, y, W, P = r.x(), r.y(), OPEN_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter, "Today")
        td = date.today()
        p.setPen(MUTED)
        p.setFont(font(12))
        p.drawText(QRectF(x + W - P - 120, y + P - 4, 120, 22), Qt.AlignVCenter | Qt.AlignRight,
                   f"{td:%a %b} {td.day}")
        cy = y + P + 28
        # next calendar event and its countdown, only with calendar_file set (Dec 8)
        ev = self.state.d.agenda
        if ev is not None:
            self.draw_agenda(p, ev, QRectF(x + P - 6, cy - 4, W - P * 2 + 12, AGENDA_ROW - 6), m)
            cy += AGENDA_ROW
        # countdowns, every big moment ahead, 3 across like Apple widgets (Marcus Dec 5)
        cds = t.get("countdowns") or []
        colw = (W - P * 2) / 3
        for i, (label, days) in enumerate(cds):
            cx, ry = x + P + (i % 3) * colw, cy + (i // 3) * CD_ROW
            p.setPen(WHITE)
            p.setFont(font(22, QFont.Bold))
            num = str(days)
            nw = QFontMetricsF(p.font()).horizontalAdvance(num)
            p.drawText(QRectF(cx, ry, nw + 4, 28), Qt.AlignVCenter, num)
            p.setPen(MUTED)
            p.setFont(font(11))
            p.drawText(QRectF(cx + nw + 5, ry + 4, colw - nw - 5, 22), Qt.AlignVCenter,
                       "today" if days == 0 else ("day" if days == 1 else "days"))
            p.setPen(GREEN)
            p.setFont(font(10, QFont.Bold))
            self.text(p, QRectF(cx, ry + 26, colw - 6, 14), label)
        cy += (-(-len(cds) // 3) or 1) * CD_ROW + 6
        # journal, two pills, hidden when no journal folder is set (Dec 8)
        j = t.get("journal", {})
        pw = (W - P * 2 - 8) / 2
        for i, k in enumerate(("am", "pm") if j is not None else ()):
            rr = QRectF(x + P + i * (pw + 8), cy, pw, 28)
            done = bool(j.get(k))
            if not done:
                self.buttons[f"journal:{k}"] = rr
            hov = rr.contains(m) and not done
            p.setPen(Qt.NoPen)
            p.setBrush(tint(34 if hov else 16))
            p.drawRoundedRect(rr, 14, 14)
            c = QPointF(rr.x() + 16, rr.center().y())
            if done:
                p.setPen(QPen(GREEN, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(QPointF(c.x() - 4, c.y()), QPointF(c.x() - 1, c.y() + 3))
                p.drawLine(QPointF(c.x() - 1, c.y() + 3), QPointF(c.x() + 4, c.y() - 3))
            else:
                p.setBrush(YELLOW)
                p.drawEllipse(c, 3.5, 3.5)
            p.setPen(MUTED if done else WHITE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(rr.adjusted(28, 0, 0, 0), Qt.AlignVCenter, f"{k.upper()} journal")
        if j is not None:
            cy += 36
        # night jobs switch, only with the night jobs add-on (Dec 8)
        on = t.get("night_on")
        if t.get("night_row", True):
            p.setPen(WHITE)
            p.setFont(font(12, QFont.Bold))
            p.drawText(QRectF(x + P, cy, 160, 28), Qt.AlignVCenter, "Night jobs tonight")
            # (switch below, row is 28 tall like the pills)
            sw = QRectF(x + W - P - 40, cy + 4, 40, 22)
            self.buttons["night"] = sw.adjusted(-6, -4, 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN if on else (LINE if on is not None else dim(LINE, 120)))
            p.drawRoundedRect(sw, 11, 11)
            p.setBrush(PURE_W)
            p.drawEllipse(QPointF(sw.right() - 11 if on else sw.x() + 11, sw.center().y()), 9, 9)
            cy += 36
        # recent work files
        files = (t.get("files") or [])[:3]
        if files:
            self.caption(p, QRectF(x + P, cy + 2, 120, 16), "Recent")
            cy += 22
            for i, (name, _) in enumerate(files):
                rr = QRectF(x + P - 6, cy, W - P * 2 + 12, 24)
                self.buttons[f"file:{i}"] = rr
                hov = rr.contains(m)
                if hov:
                    p.setPen(Qt.NoPen)
                    p.setBrush(tint(22))
                    p.drawRoundedRect(rr, 7, 7)
                ext = name.rsplit(".", 1)[-1].lower()
                col = {"pptx": "#FF9F0A", "docx": "#0A84FF", "xlsx": "#30D158", "pdf": "#FF453A",
                       "md": "#BF5AF2", "html": "#64D2FF"}.get(ext, "#8E8E93")
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(x + P, cy + 7, 8, 10), 2, 2)
                p.setPen(WHITE if hov else MUTED)
                p.setFont(font(12))
                self.text(p, QRectF(x + P + 16, cy, W - P * 2 - 16, 24), name.rsplit(".", 1)[0])
                cy += 24

    # ---- next calendar event (Dec 8) -------------------------------------------
    def draw_agenda(self, p, ev, rr, m):
        """Title on top, time and countdown under it. Click opens the calendar file."""
        from datetime import datetime
        from .agenda import when
        self.buttons["agenda"] = rr
        if rr.contains(m):
            p.setPen(Qt.NoPen)
            p.setBrush(tint(22))
            p.drawRoundedRect(rr, 8, 8)
        now = datetime.now()
        soon = not ev.all_day and (ev.start - now).total_seconds() <= SOON_MIN * 60
        p.setPen(Qt.NoPen)
        p.setBrush(GREEN if soon else BLUE)
        p.drawEllipse(QPointF(rr.x() + 10, rr.y() + 11), 3.5, 3.5)
        p.setPen(WHITE)
        p.setFont(font(12, QFont.Bold))
        self.text(p, QRectF(rr.x() + 20, rr.y() + 2, rr.width() - 26, 18), ev.title)
        p.setPen(GREEN if soon else MUTED)
        p.setFont(font(11))
        self.text(p, QRectF(rr.x() + 20, rr.y() + 18, rr.width() - 26, 16), when(ev, now))

    def soon_text(self):
        """Countdown for the closed pill, only in the last SOON_MIN minutes."""
        ev = self.state.d.agenda
        if ev is None or ev.all_day:
            return ""
        from datetime import datetime
        from .agenda import countdown
        now = datetime.now()
        secs = (ev.start - now).total_seconds()
        return countdown(ev, now) if 0 < secs <= SOON_MIN * 60 else ""

    # ---- mic mute pill and toasts (Dec 8) ----------------------------------------
    def rest_extra(self):
        """Room at the right end of the closed pill for the meeting countdown and the muted mic."""
        w, s = 0, self.soon_text()
        if s:
            w += QFontMetricsF(font(12, QFont.Bold)).horizontalAdvance(s) + 10
        if self.state.d.mic_muted:
            w += 24
        return w

    def draw_rest_extra(self, p, r):
        right = r.right() - 10
        if self.state.d.mic_muted:
            self.mic_off(p, QRectF(right - 16, r.center().y() - 8, 16, 16))
            right -= 22
        s = self.soon_text()
        if s:
            p.setFont(font(12, QFont.Bold))
            p.setPen(YELLOW)
            tw = QFontMetricsF(p.font()).horizontalAdvance(s)
            p.drawText(QRectF(right - tw - 2, r.y(), tw + 4, 36), Qt.AlignVCenter | Qt.AlignRight, s)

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

    def toast_on(self):
        return bool(self.toast) and time.monotonic() - self.toast[2] < TOAST_FOR

    def show_toast(self, text, kind="ok"):
        """A short line on the closed pill, like Mic muted. kind is mic, micon, ok or warn."""
        if not text:
            return
        self.toast = (text, kind, time.monotonic())
        self.last_near = time.monotonic()
        self.relayout()
        QTimer.singleShot(int(TOAST_FOR * 1000) + 60, self.relayout)

    def mic_refused(self):
        """Ctrl+Win while muted. Dictation did not start, say why."""
        self.show_toast(f"Mic muted, {self.mic_key} turns it on", "mic")

    def draw_toast(self, p, r):
        if not self.toast:
            return
        msg, kind = self.toast[0], self.toast[1]
        p.setFont(font(12, QFont.Bold))
        tw = QFontMetricsF(p.font()).horizontalAdvance(msg)
        x0 = r.center().x() - (tw + 22) / 2
        cy = r.center().y()
        if kind in ("mic", "micon"):
            ir = QRectF(x0, cy - 8, 14, 16)
            if kind == "mic":
                self.mic_off(p, ir)
            else:
                p.save()
                self.mic(p, ir.adjusted(2, 0, -2, 0), GREEN)
                p.restore()
        else:
            pen = QPen(GREEN if kind == "ok" else YELLOW, 2.4)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            if kind == "ok":
                path = QPainterPath()
                path.moveTo(x0 + 1, cy)
                path.lineTo(x0 + 5, cy + 4)
                path.lineTo(x0 + 13, cy - 5)
                p.drawPath(path)
            else:
                p.drawLine(QPointF(x0 + 6, cy - 6), QPointF(x0 + 6, cy + 1))
                p.drawPoint(QPointF(x0 + 6, cy + 5))
        p.setFont(font(12, QFont.Bold))
        p.setPen(WHITE)
        p.drawText(QRectF(x0 + 22, r.y(), tw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, msg)

    # ---- Shelf card, files held by reference (Dec 8) ------------------------------
    def shelf_h(self):
        n = len(self.state.d.shelf or [])
        return OPEN_PAD + 30 + (n * SHELF_ROW if n else 44) + 6 + FOOT + 12

    def file_icon(self, path, size=16):
        """The Windows icon for a file or folder, kept after the first look."""
        key = (path, size)
        if key not in self.icons:
            try:
                if not hasattr(self, "_icon_maker"):
                    self._icon_maker = QFileIconProvider()
                self.icons[key] = self._icon_maker.icon(QFileInfo(path)).pixmap(size, size)
            except Exception:
                self.icons[key] = None
        return self.icons[key]

    def draw_shelf(self, p, r):
        """Shelf card. Rows of held files, drag one out to drop it anywhere,
        click to open, x takes it off the shelf. Missing files are grey."""
        self.buttons, self.slider = {}, None
        items = self.state.d.shelf or []
        x, y, W, P = r.x(), r.y(), SHELF_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter, "Shelf")
        note = self.toast[0] if self.toast_on() and self.toast[1] in ("ok", "warn") else ""
        if items:
            nw = QFontMetricsF(p.font()).horizontalAdvance("Shelf")
            self.badge(p, x + P + nw + 8, y + P + 7, str(len(items)), left=True)
        if items or note:                     # the last add or a full shelf shows here (Dec 8)
            p.setPen((GREEN if self.toast[1] == "ok" else YELLOW) if note else SECONDARY)
            p.setFont(font(11))
            self.text_right(p, QRectF(x + W - P - 170, y + P - 4, 170, 22), note or "Drag out to use")
        top = y + P + 30
        area = QRectF(x + P - 6, top - 2, W - P * 2 + 12, (len(items) * SHELF_ROW if items else 44) + 4)
        if self.drop_in:
            pen = QPen(BLUE, 1.6, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(dim(BLUE, 30))
            p.drawRoundedRect(area, 9, 9)
        if not items:
            p.setPen(WHITE if self.drop_in else MUTED)
            p.setFont(font(12))
            p.drawText(area, Qt.AlignCenter, "Drop to hold it here" if self.drop_in
                       else "Drag files onto the notch to hold them")
            return
        for i, it in enumerate(items):
            ry = top + i * SHELF_ROW
            if ry + SHELF_ROW > r.bottom() - FOOT:          # still growing
                break
            rect = QRectF(x + P - 6, ry, W - P * 2 + 12, SHELF_ROW)
            xr = QRectF(rect.right() - 24, ry + 2, 18, 18)
            self.buttons[f"shelfx:{i}"] = xr.adjusted(-2, -2, 2, 2)    # before the row, it sits inside it
            self.buttons[f"shelf:{i}"] = rect
            hov = rect.contains(m) and not self.drop_in
            missing = it.get("missing")
            if hov:
                p.setPen(Qt.NoPen)
                p.setBrush(tint(22))
                p.drawRoundedRect(rect, 7, 7)
            pm = self.file_icon(it["path"])
            ir = QRectF(x + P, ry + 3, 16, 16)
            p.save()
            if missing:
                p.setOpacity(p.opacity() * 0.35)
            if pm is not None and not pm.isNull():
                p.drawPixmap(ir, pm, QRectF(pm.rect()))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(GREY)
                p.drawRoundedRect(ir.adjusted(3, 1, -3, -1), 2, 2)
            p.restore()
            tail = 0
            if missing:
                p.setFont(font(11))
                p.setPen(GREY)
                tail = QFontMetricsF(p.font()).horizontalAdvance("missing") + 8
                p.drawText(QRectF(xr.x() - tail, ry, tail, SHELF_ROW), Qt.AlignVCenter, "missing")
            p.setPen(GREY if missing else (WHITE if hov else MUTED))
            p.setFont(font(12))
            self.text(p, QRectF(x + P + 24, ry, xr.x() - (x + P + 24) - tail - 4, SHELF_ROW), it.get("name", ""))
            if hov:
                xh = xr.adjusted(-2, -2, 2, 2).contains(m)
                p.setPen(Qt.NoPen)
                p.setBrush(RED if xh else FILL)
                p.drawEllipse(xr.adjusted(2, 2, -2, -2))
                c0 = xr.center()
                p.setPen(QPen(PURE_W if xh else MUTED, 1.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(c0.x() - 3, c0.y() - 3), QPointF(c0.x() + 3, c0.y() + 3))
                p.drawLine(QPointF(c0.x() + 3, c0.y() - 3), QPointF(c0.x() - 3, c0.y() + 3))

    def drag_out(self, i):
        """A real file drag (the path as a file link), so Explorer, mail and
        Teams take it like a file from Explorer. Copy or link only, never move,
        so the file always stays where it is."""
        items = self.state.d.shelf or []
        if i >= len(items):
            return
        it = items[i]
        if it.get("missing") or not os.path.exists(it["path"]):
            self.show_toast("File not found", "warn")
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(it["path"])])
        drag = QDrag(self)
        drag.setMimeData(md)
        pm = self.file_icon(it["path"], 32)
        if pm is not None and not pm.isNull():
            drag.setPixmap(pm)
        log.info("shelf drag out")
        drag.exec(Qt.CopyAction | Qt.LinkAction, Qt.CopyAction)

    @staticmethod
    def drop_paths(md):
        if not md or not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()]

    @staticmethod
    def drop_action(e):
        """Link, else copy. Never move, so Explorer never takes the file away."""
        acts = e.possibleActions()
        if acts & Qt.LinkAction:
            return Qt.LinkAction
        if acts & Qt.CopyAction:
            return Qt.CopyAction
        return None

    def dragEnterEvent(self, e):
        act = self.drop_action(e)
        if e.source() is self or act is None or not self.drop_paths(e.mimeData()) or (self.cap and self.cap.active):
            e.ignore()
            return
        e.setDropAction(act)
        e.accept()
        self.drop_in = True
        self.last_near = time.monotonic()
        self.hover = "pill"
        if self.face != "shelf":
            self.flip("shelf")
        else:
            self.relayout()

    def dragMoveEvent(self, e):
        act = self.drop_action(e)
        if not self.drop_in or act is None:
            e.ignore()
            return
        e.setDropAction(act)
        e.accept()

    def dragLeaveEvent(self, e):
        self.drop_in = False
        self.relayout()

    def dropEvent(self, e):
        act = self.drop_action(e)
        paths = self.drop_paths(e.mimeData())
        self.drop_in = False
        if act is None or not paths:
            e.ignore()
            self.relayout()
            return
        e.setDropAction(act)
        e.accept()
        self.shelf.emit("add", paths)
        self.relayout()
    # ---- settings card, the gear on the song card flips to it (Marcus Dec 6) ----
    def faces(self):
        """Card pages in order, the ones turned off in Settings left out."""
        on = self.cfg.get("faces")
        return tuple(f for f in FACES if f == "song" or on is None or f in on)

    def set_countdowns(self):
        from datetime import date
        from .today import COUNTDOWNS
        today = date.today().isoformat()
        return [c for c in self.cfg.get("countdowns", COUNTDOWNS) if c.get("date", "") >= today]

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
                p.setBrush(PURE_W if THEME == "light" else QColor("#48484A"))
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

    def caption(self, p, r, text, align=Qt.AlignLeft):
        """Small grey capitals, Apple section header style (audit Dec 5)."""
        f = font(10, QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 0.8)
        p.setFont(f)
        p.setPen(SECONDARY)
        p.drawText(r, Qt.AlignVCenter | align, text.upper())

    def mic(self, p, r, col):
        p.setPen(QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(r.x() + 2, r.y(), r.width() - 4, r.height() * 0.62), 3.5, 3.5)
        p.drawArc(QRectF(r.x(), r.y() + r.height() * 0.25, r.width(), r.height() * 0.55), 180 * 16, 180 * 16)
        p.drawLine(QPointF(r.center().x(), r.bottom() - 2), QPointF(r.center().x(), r.bottom()))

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

    # -- small drawing helpers
    # -- Brain capture card (Alt+Space, design 2 Card, Marcus Dec 5) ------------
    def cap_chips(self):
        """Chips under the typed line: area, date, then the file it lands in."""
        c = self.cap
        chips = [ch.text for ch in c.chips()[1:]]
        if c.where():
            chips.append(c.where().split(",")[0])
        return chips

    def cap_h(self):
        c, P = self.cap, OPEN_PAD
        if c.is_later():          # Send later line, time tiles and the chat row (Dec 6)
            return P + 26 + 12 + 2 * LATER_TILE + 6 + 12 + 16 + 4 + 26 + 12 + 16 + P - 2
        h = P + 26
        if self.cap_chips():
            h += 10 + 22
        if c.preview():
            h += 10 + 16
        rows = c.rows()
        if rows:
            h += 14 + len(rows) * CAP_ROW
        return h + 12 + 16 + P - 2

    def draw_cap(self, p, r):
        from .capture.controller import KIND
        c = self.cap
        x, y, W, P = r.x(), r.y(), r.width(), OPEN_PAD
        self.cap_buttons = {}
        self.later_btns = {}
        if c.is_later():
            return self.draw_later_cap(p, r)
        tx, ty = x + P, y + P
        right = x + W - P

        # line 1, kind badge then the words with a blinking caret
        text, cur = c.text, c.cursor
        first = text.split(" ", 1)[0]
        if c.plan.kind != "search" and text.startswith(first + " "):
            cut = len(first) + 1
            text, cur = text[cut:], max(0, cur - cut)
            label, col = KIND[c.plan.kind]
            p.setFont(font(12, QFont.Bold))
            bw = QFontMetricsF(p.font()).horizontalAdvance(label) + 20
            badge = QRectF(tx, ty + 2, bw, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(badge, 11, 11)
            p.setPen(WHITE)
            p.drawText(badge, Qt.AlignCenter, label)
            tx += bw + 10
        elif text.strip():
            self.search_glyph(p, QRectF(tx, ty + 5, 16, 16))
            tx += 26
        self.draw_cap_text(p, tx, ty, right - tx - 4, text, cur, len(c.text) - len(text),
                           "Capture or search the Brain" if not c.text else "")
        cy = ty + 26

        # line 2, chips
        chips = self.cap_chips()
        if chips:
            cy += 10
            cx = x + P
            p.setFont(font(12))
            fm = QFontMetricsF(p.font())
            for t in chips:
                area = t.rstrip("?")
                dot = AREA_COLOR.get(area)
                w = fm.horizontalAdvance(t) + 20 + (12 if dot else 0)
                if cx + w > right:
                    break
                cr = QRectF(cx, cy, w, 22)
                p.setPen(Qt.NoPen)
                p.setBrush(FILL)
                p.drawRoundedRect(cr, 11, 11)
                tx2 = cx + 10
                if dot:
                    p.setBrush(QColor(dot))
                    p.drawEllipse(QPointF(tx2 + 3, cy + 11), 3.5, 3.5)
                    tx2 += 12
                p.setPen(MUTED if not t.endswith("?") else SECONDARY)
                p.drawText(QRectF(tx2, cy, w, 22), Qt.AlignVCenter | Qt.AlignLeft, t)
                cx += w + 8
            cy += 22

        # line 3, the exact line it will write
        pv = c.preview()
        if pv:
            cy += 10
            p.setFont(font(12))
            p.setPen(SECONDARY)
            self.text(p, QRectF(x + P, cy, W - P * 2, 16), pv)
            cy += 16

        # rows, a duplicate or search results, click or Enter opens in VS Code
        rows = c.rows()
        if rows:
            cy += 7
            p.fillRect(QRectF(x + P, cy, W - P * 2, 1), LINE)
            cy += 7
            for i, m in enumerate(rows):
                rr = QRectF(x + P - 8, cy, W - P * 2 + 16, CAP_ROW)
                self.cap_buttons[i] = rr
                if i == c.sel:
                    p.setPen(Qt.NoPen)
                    p.setBrush(FILL)
                    p.drawPath(squircle(rr, 10))
                p.setPen(Qt.NoPen)
                p.setBrush(YELLOW if c.dupe and c.plan.kind != "search" else BLUE)
                p.drawEllipse(QPointF(rr.x() + 14, rr.center().y()), 4, 4)
                p.setFont(font(11))
                p.setPen(SECONDARY)
                p.drawText(QRectF(rr.right() - 128, cy, 116, CAP_ROW), Qt.AlignVCenter | Qt.AlignRight,
                           QFontMetricsF(p.font()).elidedText(self.cap_source(m.path), Qt.ElideRight, 116))
                p.setFont(font(13))
                p.setPen(WHITE)
                body = m.text.lstrip("-# ").replace("[ ] ", "").replace("[x] ", "").replace("**", "")
                self.text(p, QRectF(rr.x() + 26, cy, rr.width() - 26 - 138, CAP_ROW), body)
                cy += CAP_ROW

        # hint line, on an empty card the four words in their own colours
        cy += 12
        p.setFont(font(12))
        if not c.text.strip() and not c.error:
            hx = x + P
            fm = QFontMetricsF(p.font())
            for word, kind in (("task", "task"), ("remind", "reminder"), ("log", "log"), ("idea", "idea")):
                p.setPen(QColor(KIND[kind][1]))
                p.drawText(QRectF(hx, cy, 80, 16), Qt.AlignVCenter | Qt.AlignLeft, word)
                hx += fm.horizontalAdvance(word) + 12
            p.setPen(SECONDARY)
            p.drawText(QRectF(hx, cy, right - hx, 16), Qt.AlignVCenter | Qt.AlignLeft, "or type to search")
            return
        p.setPen(RED if c.error else SECONDARY)
        self.text(p, QRectF(x + P, cy, W - P * 2, 16), c.hint())

    def draw_cap_text(self, p, tx, ty, avail, text, cur, offset, placeholder=""):
        """The typed line on the Alt+Space card, with the caret and the selection.
        text is what shows (the kind word or "later" cut off), offset is where it
        starts in cap.text. Keeps where each letter sits so a click or a drag
        can place the caret or select words (Marcus Dec 8)."""
        p.setFont(font(17, QFont.Bold))
        fm = QFontMetricsF(p.font())
        start = 0
        if placeholder:
            p.setPen(GREY)
            p.drawText(QRectF(tx + 6, ty, avail, 26), Qt.AlignVCenter | Qt.AlignLeft, placeholder)
            caret_x = tx - 1
        else:
            while start < cur and fm.horizontalAdvance(text[start:]) > avail:
                start += 1
            shown = text[start:]
            sel = self.cap.selection()
            if sel:                                   # soft blue behind the selected words
                a = max(0, min(len(shown), sel[0] - offset - start))
                b = max(0, min(len(shown), sel[1] - offset - start))
                xa, xb = tx + fm.horizontalAdvance(shown[:a]), tx + fm.horizontalAdvance(shown[:b])
                if b > a:
                    hl = QColor(BLUE)
                    hl.setAlphaF(0.38)
                    p.fillRect(QRectF(xa, ty + 2, min(xb, tx + avail) - xa, 23), hl)
            p.setPen(WHITE)
            p.drawText(QRectF(tx, ty, avail + 40, 26), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(shown, Qt.ElideRight, avail))
            caret_x = tx + fm.horizontalAdvance(text[start:cur])
        # where each gap between letters sits, for the mouse
        shown = "" if placeholder else text[start:]
        xs = [tx + fm.horizontalAdvance(shown[:i]) for i in range(len(shown) + 1)]
        self.cap_text_geo = (QRectF(tx - 8, ty - 4, avail + 16, 34), xs, offset + start)
        if not self.cap.selection() and (time.monotonic() - self.t0) % 1.0 < 0.6:
            p.fillRect(QRectF(caret_x + 1, ty + 4, 2, 19), BLUE)

    def cap_index_at(self, pos):
        """Index in cap.text for a mouse point on the typed line, None when off it."""
        geo = getattr(self, "cap_text_geo", None)
        if not geo or not geo[0].contains(pos):
            return None
        _, xs, base = geo
        if not xs:
            return base
        i = min(range(len(xs)), key=lambda k: abs(xs[k] - pos.x()))
        return base + i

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
        from .later import PICKS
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

    def draw_inbox(self, p, r, it, live=True):
        """Inbox swipe card. One email, keys along the bottom. The header stays
        still while the email under it slides (only the live face draws it)."""
        from .inbox import when_text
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

    def draw_week(self, p, r):
        """Where did my week go. Total, change on last week, a stacked bar per
        day in area colours, and the top areas (Dec 5)."""
        from datetime import date
        from .week import hours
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

    @staticmethod
    def cap_source(path):
        """Short name for where a line lives. Dated notes read as "Meeting, Dec 3"."""
        import re
        from datetime import date
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", path.stem)
        if not m:
            return path.stem
        d = date(int(m[1]), int(m[2]), int(m[3]))
        kind = {"Meetings": "Meeting", "Daily": "Daily", "Transcripts": "Chat",
                "Weekly": "Week"}.get(path.parent.name, path.parent.name)
        return f"{kind}, {d:%b} {d.day}"

    def draw_capdone(self, p, r):
        """Filed. The card shrinks to a pill with a green tick, then hides."""
        c = self.cap
        msg = c.flash if c else "Filed"
        p.setFont(font(12, QFont.Bold))
        tw = QFontMetricsF(p.font()).horizontalAdvance(msg)
        x0 = r.center().x() - (tw + 22) / 2
        pen = QPen(GREEN, 2.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        cy = r.center().y()
        path = QPainterPath()
        path.moveTo(x0 + 1, cy)
        path.lineTo(x0 + 5, cy + 4)
        path.lineTo(x0 + 13, cy - 5)
        p.drawPath(path)
        p.setPen(WHITE)
        p.drawText(QRectF(x0 + 22, r.y(), tw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, msg)

    def search_glyph(self, p, r):
        pen = QPen(SECONDARY, 2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(r.x() + 1, r.y() + 1, r.width() * 0.62, r.height() * 0.62))
        p.drawLine(QPointF(r.x() + r.width() * 0.58, r.y() + r.height() * 0.58),
                   QPointF(r.right() - 1, r.bottom() - 1))

    def text(self, p, r, s):
        fm = QFontMetricsF(p.font())
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(s or "", Qt.ElideRight, r.width()))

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
            g.setColorAt(0, dim(BLACK, 140 if GLASS else 255))
            g.setColorAt(1, dim(BLACK, 0))
            p.fillRect(QRectF(r.x(), r.y(), r.width() * 0.35, r.height()), g)
        p.restore()
