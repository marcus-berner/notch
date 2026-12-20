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

from . import look
from .look import *  # noqa: F401,F403  colours, sizes, helpers
from .cards.kit import Kit
from .cards.hand import HandCard
from .cards.reminders import RemCard
from .cards.later import LaterCard
from .cards.claude import ClaudeCard
from .cards.song import SongCard
from .cards.talk import TalkCard
from .cards.today import TodayCard
from .cards.shelf import ShelfCard
from .cards.settings import SetCard
from .cards.capture import CaptureCard
from .cards.inbox import InboxCard
from .cards.week import WeekCard
from .cards.frost import FrostLayer
from .cards.party import PartyLayer




class NotchWindow(Kit, HandCard, RemCard, LaterCard, ClaudeCard, SongCard, TalkCard, TodayCard, ShelfCard, SetCard, CaptureCard, InboxCard, WeekCard, FrostLayer, PartyLayer, QWidget):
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
        self.rem_tab = "now"               # Short term, Reminders or When free tab (Dec 20)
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

    # ---- confetti at each new billion tokens (Marcus Dec 6) -------------
    PARTY_FILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "confetti.json"
    PARTY_COLOURS = ("#FF453A", "#FF9F0A", "#FFD60A", "#30D158", "#64D2FF", "#0A84FF", "#BF5AF2", "#FF375F")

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
        """Run what a card button does. "copy:b3" looks up "copy:" with arg "b3",
        a plain name like "gear" looks up itself. Not in the table, it is a song
        control (play, next and so on) for app.py."""
        head, colon, arg = name.partition(":")
        fn = CLICKS.get(head + colon)
        if fn:
            fn(self, arg)
        else:
            self.control.emit(name)

    def click_undo(self, _):
        if self.undo_active():
            self.handoff.emit("undo", self.undo_info[0])
        self.undo_info = None
        self.update()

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
    # ---- settings card, the gear on the song card flips to it (Marcus Dec 6) ----
    def faces(self):
        """Card pages in order, the ones turned off in Settings left out."""
        on = self.cfg.get("faces")
        return tuple(f for f in FACES if f == "song" or on is None or f in on)

    def text(self, p, r, s):
        fm = QFontMetricsF(p.font())
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(s or "", Qt.ElideRight, r.width()))



# Click table (Dec 18 cleanup, was a 95 line if chain). Key is the button name
# up to and including ":" (the rest is passed as arg), or the whole name.
CLICKS = {
    # Settings and card pages
    "set:": lambda w, a: w.on_set(a),
    "gear": lambda w, a: w.flip("set"),
    "face:": lambda w, a: w.flip(a),
    # Handoffs (cards/hand.py)
    "sec:": lambda w, a: w.click_sec(a),
    "handall": lambda w, a: w.click_handall(),
    "copy:": lambda w, a: w.click_blurb(a, "copy", "Copied"),
    "hstart:": lambda w, a: w.click_blurb(a, "start", "Started"),
    "hopen:": lambda w, a: w.click_hopen(a),
    "pasteback": lambda w, a: w.handoff.emit("paste", ""),
    "start:": lambda w, a: w.act.emit("start", a),
    "undo": NotchWindow.click_undo,
    # Today (cards/today.py)
    "journal:": lambda w, a: w.act.emit("journal", a),
    "night": lambda w, a: w.click_night(),
    "file:": lambda w, a: w.click_file(int(a)),
    "brain": lambda w, a: w.act.emit("brain", ""),
    "agenda": lambda w, a: w.act.emit("calendar", ""),
    # Song card sound outputs (cards/song.py)
    "out": lambda w, a: w.click_out(),
    "dev:": lambda w, a: w.output.emit(a),
    # Reminders (cards/reminders.py)
    "rtick:": lambda w, a: w.click_rem("tick", int(a)),
    "rsnooze:": lambda w, a: w.click_rem("snooze", int(a)),
    "rstart:": lambda w, a: w.click_rem("start", int(a)),
    "ropen:": lambda w, a: w.click_ropen(int(a)),
    "rundo": lambda w, a: w.click_rundo(),
    "rtab:": lambda w, a: w.click_rtab(a),
    # Shelf (cards/shelf.py)
    "shelfx:": lambda w, a: w.click_shelfx(int(a)),
    # Later card (Dec 6)
    "ledit:": lambda w, a: w.later.emit("edit", a),
    "lcancel:": lambda w, a: w.later.emit("cancel", a),
    "lnow:": lambda w, a: w.later.emit("now", a),
    "lopen:": lambda w, a: w.later.emit("open", a),
    "lclear:": lambda w, a: w.later.emit("clear", a),
}
