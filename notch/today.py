"""Today page data (Dec 5). Countdowns, journal status, night jobs on or off,
and the newest work files. Read in the background, sent to the window."""
import json
import logging
import os
import subprocess
import threading
import time
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import areas as area_cfg

log = logging.getLogger("notch")
# optional folders from capture_config.json (Dec 8). Unset means the row is hidden.
JOURNAL = area_cfg.config_dir("journal_dir")   # <date>.md entries, AM and PM journal pills
WORK = area_cfg.config_dir("work_dir")         # Recent files row
INBOX = area_cfg.config_dir("inbox_dir") or (area_cfg.notes_dir() or Path.home() / "Notes") / "Inbox"
WORK_TYPES = {".pptx", ".docx", ".xlsx", ".pdf", ".md", ".html", ".mp4"}
# Days to these, from config.json "countdowns" if set (Marcus Dec 5)
COUNTDOWNS = [
    {"label": "Final exam", "date": "2026-12-12"},
    {"label": "Flight", "date": "2026-12-16"},
]
NIGHT_TASK = "Marcus Nightly"
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "night_jobs.ps1"


class Today(QObject):
    changed = Signal(dict)
    EVERY = 60

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        threading.Thread(target=self._loop, daemon=True).start()

    def refresh(self):
        threading.Thread(target=lambda: self.changed.emit(self.read()), daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.changed.emit(self.read())
            except Exception:
                log.exception("today")
            time.sleep(self.EVERY)

    def read(self):
        return {"countdowns": self.countdowns(), "journal": self.journal(),
                "night_on": night_on(), "files": recent_files(),
                "night_row": SCRIPT.exists()}           # night jobs are an add-on, hidden without it

    def countdowns(self):
        out, today = [], date.today()
        for c in self.cfg.get("countdowns", COUNTDOWNS):
            try:
                days = (date.fromisoformat(c["date"]) - today).days
            except Exception:
                continue
            if days >= 0:
                out.append((c["label"], days))
        return sorted(out, key=lambda x: x[1])[:6]   # every big moment ahead, past ones drop off

    @staticmethod
    def journal():
        """AM is done once today's entry exists, PM once its PM transcript or a
        PM section does. Only checks file names and headings, never reads them out.
        None when no journal_dir is set, the card hides the pills."""
        if JOURNAL is None:
            return None
        d = date.today().isoformat()
        day = JOURNAL / f"{d}.md"
        am = day.exists()
        pm = (JOURNAL / f"{d} PM transcript.md").exists()
        if not pm and am:
            try:
                pm = any(l.startswith("#") and "pm" in l.lower()
                         for l in day.read_text("utf-8").splitlines())
            except Exception:
                pass
        return {"am": am, "pm": pm}


def night_on():
    """True when the 3 am Nightly job is set to run tonight."""
    try:
        out = subprocess.run(["schtasks", "/Query", "/TN", NIGHT_TASK, "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000).stdout
        return "Disabled" not in out
    except Exception:
        return None


def set_night(on):
    """Turn tonight's night jobs off (they come back at 6 am) or back on.
    Needs admin, so Windows asks once (UAC)."""
    import ctypes
    args = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{SCRIPT}" {"on" if on else "off"}'
    ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", args, None, 0)


def recent_files(n=3, days=7):
    """Newest work files in 02 Active, the decks, docs and PDFs Claude makes."""
    if WORK is None:
        return []
    cut, found = time.time() - days * 86400, []
    for root, dirs, files in os.walk(WORK):
        dirs[:] = [x for x in dirs if not x.startswith((".", "_", "Old")) and x != "node_modules"]
        for f in files:
            if f.startswith(("~$", ".")) or Path(f).suffix.lower() not in WORK_TYPES:
                continue
            fp = os.path.join(root, f)
            try:
                m = os.path.getmtime(fp)
            except OSError:
                continue
            if m > cut:
                found.append((m, fp))
    found.sort(reverse=True)
    return [(Path(fp).name, fp) for _, fp in found[:n]]


def brain_note(text):
    """Speak to the Brain. One line into the phone inbox, the 8:01 recap files it
    with the same rules as phone notes, so the Brain itself never gets messy."""
    INBOX.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    f = INBOX / f"{now:%Y-%m-%d %H%M} notch.md"
    line = "Note, " + " ".join(text.split()) + "\n"
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(line)
    return f
