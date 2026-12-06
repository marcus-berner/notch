"""Handoff blurbs from /wrap and /checkpoint (hooks/handoff.py writes them).

Waiting blurbs are files in %LOCALAPPDATA%\\notch\\handoffs. Copying one moves
its file to handoffs\\used and adds a line to used.log, so nothing is ever lost.
Undo moves it back."""
import json
import logging
import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "handoffs"
USED = DIR / "used"
AREAS = ("pega", "rcig", "career", "cfa", "courses", "events", "life", "ai")
NAMES = {"pega": "Pega", "rcig": "RCIG", "career": "Career", "cfa": "CFA",
         "courses": "Courses", "events": "Events", "life": "Life", "ai": "AI"}


def area_name(a):
    return NAMES.get(a, a.title())


class Handoffs(QObject):
    changed = Signal(list)    # waiting blurbs, oldest first

    def __init__(self):
        super().__init__()
        self.sig = None
        t = QTimer(self)
        t.timeout.connect(self.read)
        t.start(1000)
        self.read()

    def read(self):
        items = []
        try:
            files = sorted(DIR.glob("*.json"))
        except Exception:
            files = []
        sig = [(f.name, f.stat().st_mtime) for f in files]
        if sig == self.sig:
            return
        self.sig = sig
        for f in files:
            try:
                d = json.loads(f.read_text("utf-8"))
            except Exception:
                continue
            if d.get("area") not in AREAS or not d.get("text"):
                continue
            d["id"] = f.stem
            items.append(d)
        items.sort(key=lambda d: d.get("t", 0))
        self.changed.emit(items)

    def _log(self, what, hid):
        try:
            USED.mkdir(parents=True, exist_ok=True)
            with open(USED / "used.log", "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": time.time(), "what": what, "id": hid}) + "\n")
        except Exception:
            log.exception("handoff log")

    def use(self, hid):
        """Copied, so it leaves the card. The file moves to used, never deleted."""
        try:
            USED.mkdir(parents=True, exist_ok=True)
            os.replace(DIR / f"{hid}.json", USED / f"{hid}.json")
            self._log("used", hid)
            log.info("handoff used %s", hid)
        except Exception:
            log.exception("handoff use")
        self.read()

    def undo(self, hid):
        try:
            os.replace(USED / f"{hid}.json", DIR / f"{hid}.json")
            self._log("undo", hid)
            log.info("handoff undo %s", hid)
        except Exception:
            log.exception("handoff undo")
        self.read()
