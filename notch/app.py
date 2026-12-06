"""Starts the notch, the tray icon and its menu."""
import json
import logging
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QLockFile, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QFontDatabase, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .capture.controller import Capture
from .capture.hotkey import Hotkey
from .capture.keys import KeyCatcher
from .claude import Claude
from .inbox import Inbox
from .week import Week
from .dictation import Dictation
from .handoffs import Handoffs
from .reminders import Reminders
from .sound import Sound
from .tokens import Tokens
from .today import Today, brain_note, set_night
from .mail import Mail
from .media import Media, Volume
from .state import City, NotchState, Terminal, Track, load_sample
from .weather import Weather
from . import ui
from .ui import NotchWindow, squircle

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.json"
STARTUP = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup\Notch.lnk"

logging.basicConfig(filename=ROOT / "notch.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("notch")
logging.getLogger("faster_whisper").setLevel(logging.WARNING)   # no line per caption
logging.getLogger("httpx").setLevel(logging.WARNING)


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def set_startup(on: bool):
    if on:
        pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        target = ROOT / "run.pyw"
        ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{STARTUP}');"
              f"$s.TargetPath='{pyw}';$s.Arguments='\"{target}\"';"
              f"$s.WorkingDirectory='{ROOT}';$s.Save()")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       creationflags=0x08000000, check=False)
    elif STARTUP.exists():
        STARTUP.unlink()


def tray_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillPath(squircle(QRectF(4, 20, 56, 24), 12), QColor("#000"))
    p.setPen(QColor(255, 255, 255, 120))
    p.drawPath(squircle(QRectF(4, 20, 56, 24), 12))
    p.setBrush(QColor("#30D158"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(44, 28, 8, 8))
    p.end()
    return QIcon(pm)


class App:
    def __init__(self):
        self.qt = QApplication(sys.argv)
        self.qt.setQuitOnLastWindowClosed(False)
        self.cfg = load_config()
        for f in (ROOT / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))
        self.state = NotchState()
        self.win = NotchWindow(self.state)
        self.media = Media()
        self.media.changed.connect(self.on_media)
        self.win.control.connect(self.on_control)
        self.vol = Volume()
        self.win.volume.connect(self.vol.set)
        self.win.opened.connect(lambda: self.state.update(volume=self.vol.get()))
        self.dict = Dictation(() if self.cfg.get("dictate_anywhere") else ("code.exe",))
        self.dict.started.connect(lambda _: self.state.update(dictating=True, locked=False, caption=""))
        self.dict.locked.connect(lambda: self.state.update(locked=True))
        self.dict.caption.connect(lambda t: self.state.update(caption=t))
        self.dict.finished.connect(self.on_dictated)
        self.dict.has_ask = lambda: bool(self.state.d.asks)
        self.dict.hotkey.connect(self.answer_first)
        self.win.answer.connect(self.answer_first)
        self.weather = Weather()
        self.weather.changed.connect(self.on_weather)
        self.claude = Claude()
        self.claude.changed.connect(lambda ts, pct: self.state.update(terminals=ts, session_pct=pct))
        self.win.seen.connect(self.claude.mark_seen)
        self.claude.asks_changed.connect(lambda a: self.state.update(asks=a))
        self.claude.last = self.claude.last_asks = None
        self.claude.read()
        self.hand = Handoffs()
        self.hand.changed.connect(lambda items: self.state.update(handoffs=items))
        self.hand.sig = None              # first read happened before the connect
        self.hand.read()
        self.win.handoff.connect(self.on_handoff)
        self.sound = Sound()
        self.sound.changed.connect(lambda s: self.state.update(sound=s))
        self.win.output.connect(self.sound.pick)
        self.win.jump.connect(self.jump_to_chat)
        self.tokens = Tokens()
        self.tokens.changed.connect(lambda t: self.state.update(tokens=t))
        self.today = Today(self.cfg)
        self.today.changed.connect(lambda t: self.state.update(today=t))
        self.mail = Mail()
        self.mail.changed.connect(lambda m: self.state.update(mails=m))
        # Reminders card next to Handoffs, plus the due count on the pill (Dec 6)
        self.rems = Reminders()
        self.rems.changed.connect(lambda r: self.state.update(reminders=r))
        self.rems.done.connect(self.win.rem_done)
        self.win.rem.connect(self.rems.act)
        self.rems.refresh()               # the first read ran before the connect
        self.win.act.connect(self.on_act)
        # Brain capture card, Alt+Space anywhere (Marcus Dec 5)
        self.cap = Capture(log=log.info)
        self.win.cap = self.cap
        self.inbox = Inbox()                   # Inbox swipe, type inbox in the card (Dec 5)
        self.keys = KeyCatcher(self.cap, self.inbox)
        self.keys.changed.connect(self.win.relayout)
        self.inbox.changed.connect(self.win.relayout)
        self.win.inbox, self.win.keys = self.inbox, self.keys
        # Where did my week go, 4th card face (Dec 5)
        self.week = Week({a: s.get("words", []) for a, s in self.cap.cfg["areas"].items()})
        self.week.changed.connect(lambda w: self.state.update(week=w))
        self.state.update(week=self.week.summary())
        self.qt.aboutToQuit.connect(self.week.flush)
        self.cap_hk = Hotkey(self.cap.cfg.get("hotkey", "alt+space"))
        self.cap_hk.pressed.connect(lambda: self.keys.toggle(self.win.pos()))
        self.cap_hk.failed.connect(lambda m: log.warning("capture hotkey: %s", m))
        self.cap_hk.start()
        self.qt.aboutToQuit.connect(self.cap_hk.stop)
        self.place()
        self.win.show()
        self.mirrored = False
        self.mirror_timer = QTimer()
        self.mirror_timer.timeout.connect(self.check_mirror)
        self.mirror_timer.start(3000)
        self.build_tray()
        self.qt.screenAdded.connect(lambda _: (self.place(), self.build_menu()))
        self.qt.screenRemoved.connect(lambda _: (self.place(), self.build_menu()))
        self.qt.primaryScreenChanged.connect(lambda _: (self.place(), self.build_menu()))

    # ---- screens --------------------------------------------------------
    def screens(self):
        return self.qt.screens()

    def place(self):
        name = self.cfg.get("screen", "main")
        scr = next((s for s in self.screens() if s.name() == name), self.qt.primaryScreen())
        self.win.place_on(scr)

    def pick_screen(self, name):
        self.cfg["screen"] = name
        save_config(self.cfg)
        self.place()

    # ---- tray -----------------------------------------------------------
    def build_tray(self):
        self.tray = QSystemTrayIcon(tray_icon())
        self.tray.setToolTip("Notch")
        self.build_menu()
        self.tray.show()

    def build_menu(self):
        m = QMenu()
        sm = m.addMenu("Screen")
        grp = QActionGroup(sm)
        cur = self.cfg.get("screen", "main")
        a = QAction("Main display (follows Windows)", sm, checkable=True)
        a.setChecked(cur == "main" or cur not in [s.name() for s in self.screens()])
        a.triggered.connect(lambda _=False: self.pick_screen("main"))
        grp.addAction(a)
        sm.addAction(a)
        sm.addSeparator()
        for i, s in enumerate(self.screens(), 1):
            g = s.geometry()
            main = " (main)" if s == self.qt.primaryScreen() else ""
            a = QAction(f"Screen {i}, {g.width()}x{g.height()}{main}", sm, checkable=True)
            a.setChecked(s.name() == cur)
            a.triggered.connect(lambda _=False, n=s.name(): self.pick_screen(n))
            grp.addAction(a)
            sm.addAction(a)

        pv = m.addMenu("Preview states")
        a = pv.addAction("Terminal needs you")
        a.triggered.connect(self.preview_needs)
        a = pv.addAction("Dictation captions")
        a.triggered.connect(self.preview_talk)
        a = pv.addAction("Sample terminals")
        a.triggered.connect(lambda: load_sample(self.state))
        a = pv.addAction("Back to normal")
        a.triggered.connect(self.back_to_normal)

        da = QAction("Dictate in any app (off = VS Code only)", m, checkable=True)
        da.setChecked(bool(self.cfg.get("dictate_anywhere")))
        da.triggered.connect(self.set_anywhere)
        m.addAction(da)

        pa = QAction("Paste when done (off = clipboard only)", m, checkable=True)
        pa.setChecked(bool(self.cfg.get("paste", True)))
        pa.triggered.connect(self.set_paste)
        m.addAction(pa)

        st = QAction("Start with Windows", m, checkable=True)
        st.setChecked(STARTUP.exists())
        st.triggered.connect(set_startup)
        m.addAction(st)
        m.addSeparator()
        m.addAction("Quit Notch").triggered.connect(self.qt.quit)
        self.menu = m
        self.tray.setContextMenu(m)

    # ---- previews (step 1 only) -----------------------------------------
    def preview_needs(self):
        ts = list(self.state.d.terminals) or [Terminal("demo", "Pega", "", "working")]
        ts[0] = Terminal(ts[0].id, ts[0].area, "Permission to edit a file", "needs")
        self.state.update(terminals=ts)

    def preview_talk(self):
        words = ("so the plan for tomorrow is to send the client the tools "
                 "and then book the interview prep before the weekend").split()
        self.state.update(dictating=True, caption="")
        self._i = 0

        def more():
            if not self.state.d.dictating:
                return
            if self._i >= len(words):
                QTimer.singleShot(1500, lambda: self.state.update(dictating=False, caption=""))
                return
            self._i += 1
            self.state.update(caption=" ".join(words[: self._i]))
            QTimer.singleShot(260, more)

        more()

    def back_to_normal(self):
        self.state.update(dictating=False, caption="")
        self.claude.last = None
        self.claude.read()

    # ---- live data --------------------------------------------------------
    def on_media(self, m):
        if not m:
            self.state.update(track=Track())
            return
        img = QImage.fromData(m["art"]) if m["art"] else None
        self.state.update(track=Track(m["title"], m["artist"], m["playing"], img,
                                      shuffle=m["shuffle"], repeat=m["repeat"],
                                      can_shuffle=m["can_shuffle"], can_repeat=m["can_repeat"]))

    def new_chat(self, prompt):
        """New Claude chat in VS Code with the prompt typed in (Dec 5)."""
        os.startfile("vscode://anthropic.claude-code/open?prompt=" + urllib.parse.quote(prompt))

    def on_act(self, kind, arg):
        """Taps from the Start row, the Today card and the reply bubble (Dec 5)."""
        try:
            log.info("act %s %s", kind, arg if kind != "file" else Path(arg).name)
            if kind == "start":
                self.new_chat(f"/start {arg}")
            elif kind == "journal":
                self.new_chat(f"/{arg}-journal")
            elif kind == "night":
                set_night(arg == "on")
                QTimer.singleShot(8000, self.today.refresh)
            elif kind == "file":
                os.startfile(arg)
            elif kind == "brain":
                armed = not self.state.d.brain_armed
                self.dict.apps = set() if armed else (
                    () if self.cfg.get("dictate_anywhere") else {"code.exe"})
                self.state.update(brain_armed=armed)
            elif kind == "caprow":
                self.cap.open_row(int(arg))
                self.keys.close_card()
            elif kind == "mail":
                a = next((x for x in self.mail.alerts if x["msgid"] == arg), {})
                os.startfile(a.get("url") or "https://mail.google.com/mail/u/0/#search/rfc822msgid%3A"
                             + urllib.parse.quote(arg))
                self.mail.dismiss(arg)
        except Exception:
            log.exception("act %s", kind)

    def jump_to_chat(self, sid):
        """Bring VS Code up on that chat. The Claude extension's own link
        reveals the tab if it is open, or reopens the chat (Dec 5)."""
        if not sid:
            return
        try:
            os.startfile("vscode://anthropic.claude-code/open?session=" + urllib.parse.quote(sid))
            self.claude.mark_seen(sid)
            log.info("jump to chat %s", sid)
        except Exception:
            log.exception("jump to chat")

    def answer_first(self, choice):
        asks = self.state.d.asks
        if asks:
            self.claude.answer(asks[0], choice)
            self.state.update(asks=asks[1:])

    def check_mirror(self):
        """Hide the whole notch while the screen is mirrored (duplicate to a TV or
        projector). Screen share and recordings are handled in the window itself."""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            paths, modes = wintypes.UINT(), wintypes.UINT()
            u.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes))  # active paths
            mirrored = paths.value > u.GetSystemMetrics(80)    # more outputs than desktops
        except Exception:
            mirrored = False
        if mirrored != self.mirrored:
            self.mirrored = mirrored
            log.info("mirroring %s", mirrored)
            self.win.setVisible(not mirrored)

    def on_control(self, name):
        if name == "spotify":
            os.startfile("spotify:")    # opens or brings up the Spotify app (Marcus Dec 4)
            log.info("open Spotify")
            return
        self.media.control(name)

    def on_handoff(self, what, hid):
        """Copy a blurb whole (the /start line is in it) and take it off the card,
        or put it back on Undo."""
        if what == "copy":
            b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
            if b:
                self.qt.clipboard().setText(b["text"])
                self.hand.use(hid)
        elif what == "undo":
            self.hand.undo(hid)

    def set_anywhere(self, on):
        self.cfg["dictate_anywhere"] = bool(on)
        save_config(self.cfg)
        self.dict.apps = set() if on else {"code.exe"}

    def on_dictated(self, text):
        """Text goes to the clipboard, then pastes where the cursor is, like Granola
        and Wispr Flow (step 6, Marcus Dec 4). Tray switch "Paste when done"."""
        if not text:
            self.state.update(dictating=False, locked=False, caption="")
            return
        if self.state.d.brain_armed:
            # Speak to the Brain, the words go to the inbox, never pasted (Dec 5)
            self.dict.apps = set() if self.cfg.get("dictate_anywhere") else {"code.exe"}
            try:
                brain_note(text)
                cap = text + "   (saved for the Brain)"
            except Exception:
                log.exception("brain note")
                cap = "Could not save the note"
            self.state.update(brain_armed=False, caption=cap, locked=False)
            QTimer.singleShot(2500, lambda: self.state.update(dictating=False, caption=""))
            return
        self.qt.clipboard().setText(text)
        log.info("dictated %d words", len(text.split()))
        paste = self.cfg.get("paste", True)
        if paste:
            QTimer.singleShot(80, self.send_paste)
        self.state.update(caption=text + ("   (pasted)" if paste else "   (copied)"), locked=False)
        QTimer.singleShot(2500, lambda: self.state.d.caption.endswith(("(copied)", "(pasted)"))
                          and self.state.update(dictating=False, caption=""))

    def send_paste(self):
        """Ctrl+V into whatever app has the cursor."""
        import ctypes
        k = ctypes.windll.user32.keybd_event
        g = ctypes.windll.user32.GetAsyncKeyState
        for vk in (0x5B, 0x5C, 0x12):            # let go of Win or Alt if still down
            if g(vk) & 0x8000:
                k(vk, 0, 2, 0)
        k(0x11, 0, 0, 0)
        k(0x56, 0, 0, 0)
        k(0x56, 0, 2, 0)
        k(0x11, 0, 2, 0)

    def set_paste(self, on):
        self.cfg["paste"] = bool(on)
        save_config(self.cfg)

    def on_weather(self, cities):
        self.state.update(cities=[City(c["name"], c["temp"], c["desc"], c["icon"], c["day"])
                                  for c in cities])

    def run(self):
        return self.qt.exec()


def main():
    lock = QLockFile(str(ROOT / ".notch.lock"))
    if not lock.tryLock(100):
        return 0  # already running
    try:
        return App().run()
    except Exception:
        log.exception("crash")
        raise
