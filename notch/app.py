"""Starts the notch, the tray icon and its menu."""
import json
import logging
import os
import subprocess
import sys
import threading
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
from .later import Later, load as load_job, title_of, update as update_job
from .week import Week
from .dictation import Dictation
from .handoffs import Handoffs
from .reminders import Reminders, item_area, starter_prompt
from .sound import Sound
from .tokens import Tokens
from .today import Today, brain_note, set_night
from .mail import Mail
from .media import Media, Volume
from .micmute import MicMute, hotkey_combo, pretty
from .shelf import Shelf
from .agenda import Agenda
from .state import City, NotchState, Terminal, Track, load_sample
from .weather import Weather, find_city
from . import areas as area_cfg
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


# pythonw has no console, so a Python error in a Qt slot, a paint or a thread
# used to vanish without a trace. Log them all (Dec 7, the notch went invisible
# after a Send later reply run with nothing in this log).
def _log_error(t, v, tb):
    log.error("uncaught error", exc_info=(t, v, tb))


sys.excepthook = _log_error
threading.excepthook = lambda a: log.error("uncaught error in thread %s", a.thread and a.thread.name,
                                           exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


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


def run_setup():
    """scripts/setup.py in its own console window, it asks a few plain questions."""
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    cmd = [str(py if py.exists() else "python"), str(ROOT / "scripts" / "setup.py")]
    try:
        subprocess.Popen(cmd, cwd=str(ROOT), creationflags=0x00000010)   # new console
    except Exception:
        log.exception("run setup")


def windows_light():
    """True when Windows apps are set to light mode."""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
    except Exception:
        return False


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


def open_outlook():
    """New Outlook (olk.exe), the app he reads Gmail and UofT mail in. Falls back
    to classic Outlook if the new one will not start (Marcus Dec 7)."""
    try:
        subprocess.Popen(["explorer.exe",
                          r"shell:AppsFolder\Microsoft.OutlookForWindows_8wekyb3d8bbwe!Microsoft.OutlookforWindows"])
    except Exception:
        log.exception("open outlook")
        os.startfile("outlook.exe")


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
        self.weather = Weather(self.cfg.get("cities"))
        self.weather.changed.connect(self.on_weather)
        self.claude = Claude()
        self.claude.changed.connect(lambda ts, pct, u: self.state.update(terminals=ts, session_pct=pct,
                                                                          usage=u))
        self.win.seen.connect(self.claude.mark_seen)
        self.claude.asks_changed.connect(lambda a: self.state.update(asks=a))
        from .alert import Alerts                  # chime and mouse buzz when Claude needs you (Dec 11)
        self.alerts = Alerts(self.cfg)
        self.claude.changed.connect(lambda ts, pct, u: self.alerts.on_terminals(ts))
        self.claude.asks_changed.connect(self.alerts.on_asks)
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
        self.win.rem.connect(self.on_rem)
        self.rems.refresh()               # the first read ran before the connect
        self.win.act.connect(self.on_act)
        # Brain capture card, Alt+Space anywhere (Marcus Dec 5)
        self.cap = Capture(log=log.info)
        self.win.cap = self.cap
        # a dump line sorted on a thread, the signal hops to the UI thread (Dec 20)
        self.cap.sorted_cb = lambda msg: (self.rems.done.emit(msg), self.rems.refresh())
        self.inbox = Inbox()                   # Inbox swipe, type inbox in the card (Dec 5)
        self.keys = KeyCatcher(self.cap, self.inbox)
        self.keys.changed.connect(self.win.relayout)
        self.inbox.changed.connect(self.win.relayout)
        self.win.inbox, self.win.keys = self.inbox, self.keys
        # Where did my week go, 4th card face (Dec 5)
        self.week = Week(area_cfg.area_words(self.cap.cfg),
                         area_cfg.title_rules(self.cap.cfg))   # both from capture_config.json (Dec 8)
        self.week.changed.connect(lambda w: self.state.update(week=w))
        self.state.update(week=self.week.summary())
        self.qt.aboutToQuit.connect(self.week.flush)
        # Send later, type later in the card, Later card page (Marcus Dec 6)
        self.later = Later(log=log.info)
        self.later.changed.connect(lambda d: self.state.update(later=d))
        self.later.finished.connect(self.on_later_done)
        self.mail.later_reply.connect(self.later.reply)
        self.win.later.connect(self.on_later)
        # Later card and the "later" line removed Dec 20 (Marcus), later_cb left unset so
        # Alt+Space never schedules. The engine stays for old jobs and replies.
        self.cap.chats_fn = lambda: [(t.id, t.area, t.status) for t in self.state.d.terminals]
        self.cap_hk = Hotkey(self.cap.cfg.get("hotkey", "alt+space"))
        self.cap_hk.pressed.connect(lambda: self.keys.toggle(self.win.pos()))
        self.cap_hk.failed.connect(lambda m: log.warning("capture hotkey: %s", m))
        self.cap_hk.start()
        self.qt.aboutToQuit.connect(self.cap_hk.stop)
        # Mic mute key, Ctrl+Alt+M mutes the default mic for every app (Dec 8)
        self.mic = MicMute()
        self.mic.changed.connect(lambda m: self.state.update(mic_muted=m))
        self.mic.toggled.connect(self.mic_toggled)
        self.mic.start()                            # own thread, checks every 3 s and catches a mute from Windows too
        self.qt.aboutToQuit.connect(self.mic.stop)
        self.dict.blocked = lambda: bool(self.state.d.mic_muted)
        self.dict.refused.connect(self.win.mic_refused)
        combo = hotkey_combo(self.cap.cfg, self.cap.cfg.get("hotkey", "alt+space"))
        self.mic_hk = None
        if combo:
            self.win.mic_key = pretty(combo)
            self.mic_hk = Hotkey(combo)
            self.mic_hk.pressed.connect(self.toggle_mic)
            self.mic_hk.failed.connect(lambda m: log.warning("mic mute hotkey: %s", m))
            self.mic_hk.start()
            self.qt.aboutToQuit.connect(self.mic_hk.stop)
        # Shelf card, files dragged onto the notch, held by reference only (Dec 8)
        self.shelf = Shelf()
        self.shelf.changed.connect(lambda items: self.state.update(shelf=items))
        self.shelf.refresh(force=True)
        self.win.shelf.connect(self.on_shelf)
        # Next calendar event on the Today card, only with calendar_file set (Dec 8)
        self.cal_file = area_cfg.config_dir("calendar_file")
        self.agenda = Agenda(self.cal_file)
        self.agenda.changed.connect(lambda ev: self.state.update(agenda=ev))
        # Settings card, gear on the song card (Marcus Dec 6)
        self.win.cfg = self.cfg
        self.win.screen_label = self.screen_label
        self.win.startup_on = STARTUP.exists
        self.win.setting.connect(self.on_setting)
        self.cap.setting_cb = self.on_cap_setting
        self.apply_theme()
        self.theme_timer = QTimer()                 # Auto follows Windows light or dark
        self.theme_timer.timeout.connect(self.apply_theme)
        self.theme_timer.start(30000)
        self.place()
        self.win.show()
        self.mirrored = False
        self.mirror_timer = QTimer()
        self.mirror_timer.timeout.connect(self.check_mirror)
        self.mirror_timer.start(3000)
        self.beat_timer = QTimer()                  # freeze guard heartbeat (Dec 8)
        self.beat_timer.timeout.connect(self.heartbeat)
        self.beat_timer.start(2000)
        self.heartbeat()
        self.build_tray()
        if not area_cfg.has_config():         # fresh install, no setup yet (Dec 8)
            log.warning("no capture_config.json, running on the example until setup")
            QTimer.singleShot(1500, lambda: self.tray.showMessage(
                "Notch needs a quick setup",
                "Right-click this icon and pick Run setup, or run  python scripts\\setup.py  in the notch folder.",
                QSystemTrayIcon.Information, 15000))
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
        a = pv.addAction("Confetti")
        a.triggered.connect(lambda: self.win.celebrate(3))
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

        ga = QAction("Frosted glass look", m, checkable=True)   # Marcus Dec 8
        ga.setChecked(bool(self.cfg.get("glass", True)))
        ga.triggered.connect(self.set_glass)
        m.addAction(ga)

        if not area_cfg.has_config():          # only before setup, Marcus's menu stays the same
            m.addAction("Run setup (notes folder and areas)").triggered.connect(run_setup)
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
        ts = list(self.state.d.terminals) or [Terminal("demo", "Claude", "", "working")]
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

    def on_rem(self, what, item):
        """Reminder buttons. Start opens a chat with a prompt that can do the
        reminder, and copies the same prompt. The reminder stays (Marcus Dec 8)."""
        if what != "start":
            self.rems.act(what, item)
            return
        try:
            area = item_area(item, self.cap.cfg)
            prompt = starter_prompt(item, area)
            self.qt.clipboard().setText(prompt)
            self.new_chat(prompt)
            self.win.rem_done("Prompt copied, chat opening" + (f" on {area}" if area else ""))
            log.info("reminder start %s area %s", item.get("what", "")[:60], area or "none")
        except Exception:
            log.exception("reminder start")
            self.win.rem_done("Prompt failed, see the notch log")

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
                if a.get("later") and a.get("url"):      # Send later, opens that chat in VS Code
                    os.startfile(a["url"])
                else:                                     # a reply, opens the Outlook app (Marcus Dec 7)
                    open_outlook()
                self.mail.dismiss(arg)
            elif kind == "maildismiss":
                self.mail.dismiss(arg)
            elif kind == "compact":
                self.compact_chat(arg)
            elif kind == "calendar" and self.cal_file and self.cal_file.exists():
                os.startfile(str(self.cal_file))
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

    def compact_chat(self, sid):
        """Compact button on a red row (Marcus Dec 7, jump and paste). The Claude
        link ignores a prompt for a chat that is already open, so jump to the chat,
        then paste /compact into its box. He presses Enter. Pastes only when VS Code
        is in front, else /compact stays on the clipboard for him."""
        cb = self.qt.clipboard()
        old = cb.text()
        cb.setText("/compact")
        self.jump_to_chat(sid)

        def paste():
            from .dictation import foreground_app
            app = foreground_app()
            if app != "code.exe":
                log.info("compact %s, %s in front, left on clipboard", sid, app or "nothing")
                return
            self.send_paste()
            log.info("compact %s pasted", sid)
            QTimer.singleShot(1500, lambda: cb.text() == "/compact" and cb.setText(old))
        QTimer.singleShot(900, paste)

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
        if not mirrored:
            self.check_alive()

    def heartbeat(self):
        """Freeze guard (Dec 8). The notch froze twice with the app still
        running (Dec 7, and Dec 8 right after a 392 word dictation), so the
        crash watcher never saw it. Every 2 s the main thread touches
        .notch.beat. If it goes quiet for 20 s, faulthandler writes every
        thread's stack to crash.log (names the cause), and run.pyw restarts
        the notch at 30 s."""
        try:
            import faulthandler
            import time
            beat = Path(__file__).resolve().parent.parent / ".notch.beat"
            beat.write_text(str(time.time()))
            f = getattr(sys.modules.get("__main__"), "_CRASH", None)
            if f is not None:
                faulthandler.dump_traceback_later(20, file=f)   # re-arming cancels the last one
        except Exception:
            log.exception("heartbeat")

    def check_alive(self):
        """Watchdog (Dec 7). The notch once went invisible after a Send later
        reply run while the app kept running, cause not found. Every 3 s check
        the window is shown, on screen, topmost and animating, fix what is off
        and log what it was, so the next time names the cause."""
        try:
            import ctypes
            u, w = ctypes.windll.user32, self.win
            hwnd = int(w.winId())
            wrong = []
            if not w.isVisible() or not u.IsWindowVisible(hwnd):
                wrong.append("hidden")
                w.show()
            if u.IsIconic(hwnd):
                wrong.append("minimized")
                u.ShowWindow(hwnd, 4)                       # SW_SHOWNOACTIVATE
            scr = w.screen().geometry() if w.screen() else None
            if scr is not None and not scr.intersects(w.geometry()):
                wrong.append(f"off screen at {w.geometry().getRect()}")
                self.place()
            if not u.GetWindowLongW(hwnd, -20) & 0x8:       # WS_EX_TOPMOST
                wrong.append("not topmost")
                u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # TOPMOST, no size, move, activate
            if w.windowOpacity() < 0.99:
                wrong.append(f"opacity {w.windowOpacity():.2f}")
                w.setWindowOpacity(1.0)
            if not w.timer.isActive():
                wrong.append("animation timer stopped")
                w.timer.start(16)
            # Paint check (Dec 10). The notch stayed open, on top and full
            # opacity but drew nothing on screen. The tick calls update() at
            # least once a second (Dec 10, was 120 ms), so 15 s with no paint means the window is
            # stuck. Force a repaint, and at 30 s exit so run.pyw restarts it.
            import time as _t
            now = _t.monotonic()
            if now - getattr(self, "alive_last", now) > 10:   # just woke from sleep, start fresh
                w.painted_at = now
            self.alive_last = now
            quiet = now - getattr(w, "painted_at", now)
            if quiet > 30:
                log.warning("watchdog, no paint for %.0f s, restarting the notch", quiet)
                logging.shutdown()
                os._exit(3)                                 # the watcher sees a crash, restarts in 2 s
            if quiet > 15:
                wrong.append(f"no paint for {quiet:.0f} s")
                w.repaint()
            # the clock, dots and session % bubble always stays up (Marcus Dec 10)
            d = self.state.d
            if (d.session_pct is not None and not w.bub_on.t and not d.dictating
                    and not d.asks and not (w.cap and w.cap.active)):
                wrong.append("status bubble off")
                w.relayout()
            if wrong:
                log.warning("watchdog fixed %s (mails %d, mode %s/%s, shown %.2f)", ", ".join(wrong),
                            len(self.state.d.mails or []), w.pill.mode, w.bub.mode, w.shown.v)
                w.update()
        except Exception:
            log.exception("watchdog")

    def on_control(self, name):
        if name == "spotify":
            os.startfile("spotify:")    # opens or brings up the Spotify app (Marcus Dec 4)
            log.info("open Spotify")
            return
        self.media.control(name)

    def on_handoff(self, what, hid):
        """Copy a blurb whole (the /start line is in it), or Start a new chat with it
        typed in, and take it off the card. Undo puts it back."""
        if what == "copy":
            b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
            if b:
                self.qt.clipboard().setText(b["text"])
                self.hand.use(hid)
        elif what == "start":                       # Start, like a reminder's (Marcus Dec 18)
            b = next((b for b in self.state.d.handoffs if b.get("id") == hid), None)
            if b:
                self.qt.clipboard().setText(b["text"])
                self.new_chat(b["text"])
                self.hand.use(hid)
                log.info("handoff start %s %s", b.get("area"), b.get("title", "")[:60])
        elif what == "undo":
            self.hand.undo(hid)
        elif what == "paste":                       # Paste back (Marcus Dec 14)
            msg = self.hand.paste_back(self.qt.clipboard().text())
            self.win.show_toast(msg or "Clipboard is not a handoff", "ok" if msg else "warn")

    # ---- mic mute key and Shelf (Dec 8) ------------------------------------------
    def toggle_mic(self):
        self.mic.toggle()                           # answer comes back on mic.toggled

    def mic_toggled(self, new):
        if new is None:
            self.win.show_toast("No microphone found", "warn")
        else:
            self.win.show_toast("Mic muted" if new else "Mic on", "mic" if new else "micon")

    def on_shelf(self, kind, arg):
        """add (paths), remove or open (one path) from the Shelf card."""
        try:
            if kind == "add":
                msg = self.shelf.add(list(arg or []))
                self.win.show_toast(msg, "warn" if "full" in msg or "fit" in msg else "ok")
            elif kind == "remove":
                self.shelf.remove(arg)
            elif kind == "open" and os.path.exists(arg):
                log.info("shelf open %s", Path(arg).suffix)
                os.startfile(arg)
        except Exception:
            log.exception("shelf %s", kind)

    # ---- Send later (Dec 6) -------------------------------------------------
    def on_later_add(self, text, when, sid, name, editing=None):
        if editing and load_job(editing) and load_job(editing).get("status") == "waiting":
            session = "" if sid == "new" else sid
            update_job(editing, text=text, title=title_of(text), when=when.isoformat(timespec="minutes"),
                       chat=sid, chat_name=name, session=session)
            log.info("later edited %s", editing)
            self.later.tick()
            return
        self.later.add(text, when, sid, name)

    def on_later(self, kind, jid):
        """edit, cancel, now or open from the Later card."""
        if kind == "open":
            j = load_job(jid) or {}
            self.jump_to_chat(j.get("session", ""))
        elif kind == "edit":
            j = load_job(jid)
            if j:
                self.keys.open_card(self.win.pos())
                self.cap.edit_later(j)
                self.keys.changed.emit()
        else:
            self.later.act(kind, jid)

    def on_later_done(self, j):
        """Blue bubble, one tap opens that exact chat in VS Code."""
        import time as _t
        word = "Later done" if j.get("status") == "done" else "Later failed"
        url = ("vscode://anthropic.claude-code/open?session=" + urllib.parse.quote(j.get("session", ""))
               if j.get("session") else "")
        self.mail.alerts.insert(0, {"who": "Later", "later": word, "subject": j.get("title", ""),
                                    "msgid": f"later-{j['id']}-{j.get('replies', 0)}", "t": _t.time(), "url": url})
        self.mail.changed.emit(list(self.mail.alerts))

    # ---- settings card (Dec 6) ---------------------------------------------
    def apply_theme(self):
        mode = self.cfg.get("theme", "dark")
        light = mode == "light" or (mode == "auto" and windows_light())
        glass_on = bool(self.cfg.get("glass", True))      # frosted glass, Marcus Dec 8
        changed = ((light, self.cfg.get("pill_black", True), glass_on)
                   != (self.win.light, self.win.pill_black, self.win.glass))
        self.win.light, self.win.pill_black = light, self.cfg.get("pill_black", True)
        self.win.glass = glass_on
        ui.set_glass(glass_on)
        self.win.refresh_glass()          # cheap unless the wallpaper changed
        if changed:
            self.win.update()

    def set_glass(self, on):
        """Tray menu switch for the frosted glass look, saved to config.json."""
        self.cfg["glass"] = bool(on)
        save_config(self.cfg)
        self.apply_theme()

    def screen_label(self):
        cur = self.cfg.get("screen", "main")
        for i, s in enumerate(self.screens(), 1):
            if s.name() == cur:
                return f"Screen {i}"
        return "Main"

    def on_setting(self, kind, val):
        """One change from the Settings card. Saved to config.json at once."""
        log.info("setting %s %s", kind, val)
        cfg = self.cfg
        try:
            if kind == "theme":
                cfg["theme"] = val
            elif kind == "tile":
                if val == "pill":
                    cfg["pill_black"] = not cfg.get("pill_black", True)
                elif val == "autohide":
                    cfg["auto_hide"] = not cfg.get("auto_hide", True)
                elif val == "anyapp":
                    self.set_anywhere(not cfg.get("dictate_anywhere"))
                elif val == "paste":
                    self.set_paste(not cfg.get("paste", True))
                elif val == "startup":
                    set_startup(not STARTUP.exists())
                elif val in ("sound", "buzz"):            # Dec 11, a test ring when turned on
                    k = "alert_" + val
                    cfg[k] = not cfg.get(k, True)
                    if cfg[k]:
                        self.alerts.fire(test=val)
                elif val == "night":
                    on = (self.state.d.today or {}).get("night_on")
                    if on is not None:
                        self.on_act("night", "off" if on else "on")
            elif kind == "screen":
                names = ["main"] + [s.name() for s in self.screens()]
                cur = cfg.get("screen", "main")
                i = names.index(cur) if cur in names else 0
                self.pick_screen(names[(i + 1) % len(names)])
            elif kind == "hide":
                steps = [5, 10, 20, 30, 60]
                cur = cfg.get("hide_after", 10)
                cfg["hide_after"] = next((s for s in steps if s > cur), steps[0])
                cfg["auto_hide"] = True
            elif kind == "face":
                faces = cfg.get("faces") or ["hand", "rem", "today", "week", "shelf"]
                faces = [f for f in faces if f != val] if val in faces else faces + [val]
                cfg["faces"] = [f for f in ("hand", "rem", "today", "week", "shelf") if f in faces]
            elif kind == "cdrm":
                cds = self.win.set_countdowns()
                i = int(val)
                if i < len(cds):
                    cfg["countdowns"] = [c for c in cds if c is not cds[i]]
                    self.today.refresh()
            elif kind in ("cdadd", "city"):
                self.cap.city_slot = int(val) if kind == "city" else 1
                self.keys.open_card(self.win.pos())
                self.cap.prefill("countdown " if kind == "cdadd" else "city ")
                self.keys.changed.emit()
            save_config(cfg)
            self.apply_theme()
            self.build_menu()
            self.win.relayout()
        except Exception:
            log.exception("setting %s", kind)

    def on_cap_setting(self, kind, data):
        """A countdown or weather city typed in the Alt+Space card. Returns the
        line the card flashes."""
        if kind == "countdown":
            cds = self.win.set_countdowns()
            cds.append({"label": data["label"], "date": data["date"].isoformat()})
            self.cfg["countdowns"] = sorted(cds, key=lambda c: c["date"])
            save_config(self.cfg)
            self.today.refresh()
            return f"Countdown added, {data['label']}"
        if kind == "city":
            found = find_city(data["name"])
            if not found:
                return None
            cities = [list(c) for c in self.weather.cities]
            slot = min(data.get("slot", 1), len(cities) - 1)
            cities[slot] = list(found)
            self.cfg["cities"] = cities
            save_config(self.cfg)
            self.weather.set_cities(cities)
            return f"Weather city set to {found[0]}"
        return None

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
        n = len(text.split())                # "Pasted, 25 words", Marcus liked it (Dec 10)
        self.state.update(caption=f"{'Pasted' if paste else 'Copied'}, {n} word{'s' if n != 1 else ''}", locked=False)
        QTimer.singleShot(2500, lambda: self.state.d.caption.startswith(("Copied,", "Pasted,"))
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
