"""Sound and mouse buzz when Claude needs you (Marcus Dec 11).

A terminal turning "needs you", or a new permission ask, plays a short chime
and, for the MX Master 4, writes buzz.signal. The NotchBuzz Logi plugin
(Projects\\notch-buzz) watches that file and fires the mouse haptic. Each is
its own switch on the Settings card (config "alert_sound", "alert_buzz").

Pure logic at the top (fresh), so tests need no sound or Qt.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
SIGNAL = DIR / "buzz.signal"
SOUND = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Media" / "Windows Notify Messaging.wav"
COOLDOWN = 3.0          # seconds, several chats asking at once ring once


def fresh(seen: set, terminals, asks) -> tuple[set, bool]:
    """(ids needing you now, True if any is new since last time)."""
    now = {f"t:{t.id}" for t in terminals if t.status == "needs"}
    now |= {f"a:{a.get('id')}" for a in asks or []}
    return now, bool(now - seen)


class Alerts:
    def __init__(self, cfg):
        self.cfg = cfg
        self.seen: set = set()
        self.terms, self.asks = [], []
        self.last = 0.0
        self.primed = False             # no ring for chats already waiting when the notch starts

    def on_terminals(self, terms):
        self.terms = terms
        self.check()

    def on_asks(self, asks):
        self.asks = asks
        self.check()

    def check(self):
        self.seen, new = fresh(self.seen, self.terms, self.asks)
        if not self.primed:
            self.primed = True
            return
        if new and time.monotonic() - self.last > COOLDOWN:
            self.last = time.monotonic()
            self.fire()

    def fire(self, test=False):
        if self.cfg.get("alert_sound", True) or test == "sound":
            try:
                import winsound
                winsound.PlaySound(str(SOUND), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except Exception:
                log.exception("alert sound")
        if self.cfg.get("alert_buzz", True) or test == "buzz":
            try:
                DIR.mkdir(parents=True, exist_ok=True)
                SIGNAL.write_text(str(time.time()), "utf-8")
            except Exception:
                log.exception("alert buzz")
        log.info("alert, claude needs you")
