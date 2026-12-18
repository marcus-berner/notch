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

from . import areas as area_cfg

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "handoffs"
USED = DIR / "used"
_AREAS = area_cfg.load()          # from capture_config.json (Dec 8)
AREAS = tuple(a.key for a in _AREAS)
NAMES = {a.key: a.name for a in _AREAS}


def area_name(a):
    return NAMES.get(a) or area_cfg.default_name(a)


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

    def paste_back(self, text):
        """Put a copied blurb back (Marcus Dec 14). Copy it, read it somewhere,
        click Paste back. A used blurb with the same text returns to the card.
        Any other text that starts with /start <area> is saved as a new blurb.
        Returns the toast line, "" when nothing fit."""
        norm = lambda s: " ".join((s or "").split())
        want = norm(text)
        if not want:
            return ""
        try:
            used = sorted(USED.glob("*.json"), reverse=True)     # newest first
        except Exception:
            used = []
        for f in used:
            try:
                d = json.loads(f.read_text("utf-8"))
            except Exception:
                continue
            if norm(d.get("text")) == want:
                try:
                    os.replace(f, DIR / f.name)
                    self._log("pasted back", f.stem)
                    log.info("handoff pasted back %s", f.stem)
                except Exception:
                    log.exception("handoff paste back")
                    return ""
                self.read()
                return f"Back on the card, {area_name(d.get('area'))}, {d.get('title', '')}"
        lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
        first = lines[0].split() if lines else []
        if len(first) < 2 or first[0].lower() != "/start" or first[1].lower() not in AREAS:
            return ""
        area = first[1].lower()
        title = (lines[1] if len(lines) > 1 else "Handoff")[:60]
        hid = time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
        try:
            DIR.mkdir(parents=True, exist_ok=True)
            tmp = DIR / f"{hid}.tmp"
            tmp.write_text(json.dumps({"id": hid, "area": area, "title": title,
                                       "text": text.strip("\n"), "t": time.time()},
                                      ensure_ascii=False), "utf-8")
            os.replace(tmp, DIR / f"{hid}.json")
            self._log("pasted new", hid)
        except Exception:
            log.exception("handoff paste new")
            return ""
        self.read()
        return f"Saved as new, {area_name(area)}, {title}"

    def undo(self, hid):
        try:
            os.replace(USED / f"{hid}.json", DIR / f"{hid}.json")
            self._log("undo", hid)
            log.info("handoff undo %s", hid)
        except Exception:
            log.exception("handoff undo")
        self.read()
