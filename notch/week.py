"""Where did my week go (Dec 5). Notes the window in front every few seconds,
sorts the time into areas, and keeps a total per day.

Nothing leaves the laptop. Days are kept in %LOCALAPPDATA%\\notch\\week\\<date>.json
as seconds per area and per app, never window titles, so the files stay private.
Away time (no mouse or keys for 2 minutes) is not counted.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import threading
import time
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "week"
EVERY = 5            # seconds between looks
IDLE_AFTER = 120     # seconds with no input before time stops counting
SAVE_EVERY = 30

# extra buckets beside the Brain areas
EXTRA = ("comms", "break", "other")

# words in a window title that point at an area, on top of capture_config words
TITLE_RULES = [
    (r"\bpega\b|consulting delivery", "pega"),
    (r"\brcig\b|bootcamp|hackathon|networking night|sponsor", "rcig"),
    (r"linkedin|job search|resume|cover letter|interview|indeed|workday", "career"),
    (r"\bcfa\b|practical skills", "cfa"),
    (r"\beco ?\d{3}|\brsm ?\d{3}|quercus|acorn|courses year|lecture|problem set", "courses"),
    (r"events assistant|(?<!night )\bshift\b(?! ?\+)", "events"),   # not Night Shift (AI job) or shift+key
    (r"notch|tv-remote|brain-launcher|ai stack|claude|anthropic|github|obsidian|\bai\b", "ai"),
    (r"\blife\b|gmail setup|flight|porter|westjet|bank", "life"),
    (r"youtube|netflix|instagram|tiktok|reddit|disney\+|crave|twitch|x\.com", "break"),
    (r"outlook|gmail|inbox|teams|slack|whatsapp|messenger|imessage", "comms"),
]
APP_RULES = {
    "outlook.exe": "comms", "olk.exe": "comms", "ms-teams.exe": "comms", "teams.exe": "comms",
    "slack.exe": "comms", "whatsapp.exe": "comms", "spotify.exe": "break",
    "granola.exe": "comms",
}
SKIP_APPS = {"lockapp.exe", "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe"}

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds() -> float:
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return (kernel32.GetTickCount() - li.dwTime) / 1000.0


def front_window() -> tuple[str, str]:
    """(app exe name, window title) of the window in front."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    h = kernel32.OpenProcess(0x1000, False, pid.value)       # query limited information
    if h:
        size = wintypes.DWORD(520)
        pb = ctypes.create_unicode_buffer(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, pb, ctypes.byref(size)):
            exe = Path(pb.value).name.lower()
        kernel32.CloseHandle(h)
    return exe, buf.value


def classify(exe: str, title: str, area_words: dict | None = None) -> str | None:
    """Area for one look, None when it should not count (lock screen, start menu)."""
    if exe in SKIP_APPS or (not exe and not title):
        return None
    low = title.lower()
    for pat, area in TITLE_RULES:
        if re.search(pat, low):
            return area
    for area, words in (area_words or {}).items():
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
            return area
    if exe in APP_RULES:
        return APP_RULES[exe]
    return "other"


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())        # Monday


class Week(QObject):
    changed = Signal(dict)       # {"days": [{date, areas{}}x7], "total": {}, "today": {}}

    def __init__(self, area_words: dict | None = None):
        super().__init__()
        self.area_words = area_words or {}
        DIR.mkdir(parents=True, exist_ok=True)
        self.day = date.today()
        self.data = self._load(self.day)
        self.last_save = time.monotonic()
        self.current = None            # area right now, for the card
        self.lock = threading.Lock()   # the loop thread writes, the card reads
        threading.Thread(target=self._loop, daemon=True).start()

    def _path(self, d: date) -> Path:
        return DIR / f"{d.isoformat()}.json"

    def _load(self, d: date) -> dict:
        try:
            return json.loads(self._path(d).read_text("utf-8"))
        except Exception:
            return {"areas": {}, "apps": {}}

    def _save(self):
        tmp = self._path(self.day).with_suffix(".tmp")
        with self.lock:
            text = json.dumps(self.data)
        tmp.write_text(text, "utf-8")
        os.replace(tmp, self._path(self.day))

    def _loop(self):
        last = time.monotonic()
        while True:
            time.sleep(EVERY)
            now = time.monotonic()
            step = min(now - last, EVERY * 3)         # a sleep or lock does not count
            last = now
            try:
                if date.today() != self.day:
                    self._save()
                    self.day, self.data = date.today(), {"areas": {}, "apps": {}}
                if idle_seconds() > IDLE_AFTER:
                    self.current = None
                    continue
                exe, title = front_window()
                area = classify(exe, title, self.area_words)
                self.current = area
                if not area:
                    continue
                with self.lock:
                    a = self.data["areas"]
                    a[area] = a.get(area, 0) + step
                    if exe:
                        ap = self.data["apps"]
                        ap[exe] = ap.get(exe, 0) + step
                if now - self.last_save > SAVE_EVERY:
                    self._save()
                    self.last_save = now
                    self.changed.emit(self.summary())
            except Exception as e:
                log.warning("week: %s", e)

    def summary(self) -> dict:
        start = week_start(date.today())
        days = []
        total: dict[str, float] = {}
        for i in range(7):
            d = start + timedelta(days=i)
            if d == self.day:
                with self.lock:
                    areas = dict(self.data["areas"])
            else:
                areas = self._load(d)["areas"] if d < self.day else {}
            days.append({"date": d.isoformat(), "areas": dict(areas)})
            for k, v in areas.items():
                total[k] = total.get(k, 0) + v
        last = {}
        for i in range(7):                       # last week, for the change line
            d = start - timedelta(days=7 - i)
            for k, v in self._load(d)["areas"].items():
                last[k] = last.get(k, 0) + v
        return {"days": days, "total": total, "last_total": sum(last.values()),
                "today": dict(days[(self.day - start).days]["areas"]) if 0 <= (self.day - start).days < 7 else {},
                "now": self.current}

    def flush(self):
        try:
            self._save()
        except Exception:
            pass


def hours(sec: float) -> str:
    h = sec / 3600
    if h >= 10:
        return f"{h:.0f}h"
    if h >= 1:
        return f"{h:.1f}h".replace(".0h", "h")
    return f"{sec / 60:.0f}m"
