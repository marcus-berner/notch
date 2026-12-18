"""Reads the files the Claude Code hook writes (hooks/notch_hook.py)."""
import json
import logging
import os
import threading
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .state import Terminal
from .tokens import claude_dirs

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
USAGE_EVERY = 180       # seconds between session % checks
USAGE_MAX_WAIT = 1800   # longest wait after repeated errors
STALE = 8 * 3600        # a terminal file untouched this long is left over, ignore it
SWEEP_AGE = 7 * 86400   # terminal files a week old move to terminals/old (Dec 18)
SWEEP_EVERY = 86400     # sweep at start, then once a day


def epoch(v):
    """Reset time as Unix seconds. /usage sends ISO text, the statusLine sends a
    number (seconds or milliseconds). None when missing or unreadable."""
    if v is None or v == "":
        return None
    try:
        n = float(v)
        return n / 1000 if n > 1e11 else n
    except (TypeError, ValueError):
        pass
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def read_usage(now, path=None):
    """(session pct, reset time, week pct) from session.json, Nones when stale
    or missing. A reset time already passed is dropped (Marcus Dec 8)."""
    try:
        s = json.loads((path or DIR / "session.json").read_text("utf-8"))
    except Exception:
        return None, None, None
    if now - s.get("t", 0) >= 6 * 3600:
        return None, None, None
    reset = epoch(s.get("reset"))         # the hook writes it raw, as the statusLine gave it
    if reset is not None and reset <= now:
        reset = None
    return s.get("pct"), reset, s.get("week")


def sweep_old(now, folder=None, age=SWEEP_AGE):
    """Move terminal files untouched for a week into terminals/old (Marcus Dec 18).
    They were already hidden after 8 h, this stops them piling up. Moved, never
    deleted. Returns how many moved."""
    folder = folder or DIR / "terminals"
    moved = 0
    try:
        files = list(folder.glob("*.json"))
    except Exception:
        return 0
    for f in files:
        try:
            if now - f.stat().st_mtime < age:
                continue
            (folder / "old").mkdir(exist_ok=True)
            os.replace(f, folder / "old" / f.name)
            moved += 1
        except Exception:
            log.exception("sweep %s", f.name)
    return moved


class Claude(QObject):
    changed = Signal(list, object, object)   # terminals, session pct, {reset, week} (Dec 8)
    asks_changed = Signal(list)      # open permission asks from the hook

    def __init__(self):
        super().__init__()
        self.prev = {}        # id to status, to spot a fresh "done"
        self.seen = {}        # id to seen flag
        self.last = None
        self.last_asks = None
        self.alive_at = 0.0
        self.code_open, self.code_at = True, 0.0
        self.swept_at = 0.0
        t = QTimer(self)
        t.timeout.connect(self.read)
        t.start(1000)
        self.read()
        threading.Thread(target=self._usage_loop, daemon=True).start()

    def _usage_loop(self):
        """Session % from the same place /usage reads, with the local Claude
        login (Marcus OK'd this Dec 4). VS Code never runs the statusLine, so
        this is the main source. Writes session.json like the hook does."""
        wait = USAGE_EVERY
        while True:
            cred = next((d / ".credentials.json" for d in claude_dirs()
                         if (d / ".credentials.json").exists()), None)
            if cred is None:             # no Claude Code login on this PC, nothing to ask (Dec 8)
                time.sleep(USAGE_MAX_WAIT)
                continue
            try:
                o = json.loads(cred.read_text("utf-8")).get("claudeAiOauth", {})
                r = urllib.request.Request(
                    "https://api.anthropic.com/api/oauth/usage",
                    headers={"Authorization": "Bearer " + o["accessToken"],
                             "anthropic-beta": "oauth-2025-04-20", "User-Agent": "notch"})
                d = json.loads(urllib.request.urlopen(r, timeout=15).read())
                five, week = d.get("five_hour") or {}, d.get("seven_day") or {}
                pct = five.get("utilization")
                if pct is not None:
                    (DIR / "session.json").write_text(json.dumps({
                        "pct": pct, "reset": epoch(five.get("resets_at")),
                        "week": week.get("utilization"), "t": time.time(), "src": "usage"}), "utf-8")
                wait = USAGE_EVERY
            except Exception as e:
                # back off on errors (429 after many restarts, 401 till the login refreshes),
                # doubling up to 30 min, and take the server's Retry-After when it sends one
                wait = min(wait * 2, USAGE_MAX_WAIT)
                after = getattr(e, "headers", None) and e.headers.get("Retry-After")
                if after and after.isdigit():
                    wait = max(wait, min(int(after), USAGE_MAX_WAIT))
                log.warning("session usage: %s, next try in %d min", e, wait // 60)
            time.sleep(wait)

    def read(self):
        terms = []
        now = time.time()
        if now - self.alive_at > 4:          # tells the hook the notch is up
            self.alive_at = now
            try:
                DIR.mkdir(parents=True, exist_ok=True)
                (DIR / "notch.alive").write_text(str(now))
            except Exception:
                log.exception("alive")
        self.read_asks(now)
        if now - self.swept_at > SWEEP_EVERY:
            self.swept_at = now
            n = sweep_old(now)
            if n:
                log.info("swept %d week old terminal file(s) to terminals/old", n)
        if now - self.code_at > 5:
            self.code_at = now
            self.code_open = self.claude_running() or self.recent_hook(now)
        try:
            for f in sorted((DIR / "terminals").glob("*.json")):
                try:
                    d = json.loads(f.read_text("utf-8"))
                except Exception:
                    continue
                if now - d.get("t", 0) > STALE:
                    continue
                if d.get("status") == "idle" and not d.get("task"):
                    continue                     # opened but never used, not worth a row
                tid, st = f.stem, d.get("status", "idle")
                if st == "done" and self.prev.get(tid) != "done":
                    self.seen[tid] = False      # just finished, blue until hovered
                self.prev[tid] = st
                task = d.get("why") if st == "needs" and d.get("why") else d.get("task", "")
                name = d.get("title") or d.get("area") or "Claude"   # chat title first (Dec 4)
                terms.append(Terminal(tid, name, task or "", st,
                                      self.seen.get(tid, True), int(d.get("tokens") or 0)))
        except Exception:
            log.exception("claude read")
        pct, reset, week = read_usage(now)
        if not self.code_open:               # rows only while VS Code or Claude is open,
            terms = []                       # usage and tokens stay up with 0 terminals (Marcus Dec 10)
        usage = {"reset": reset, "week": week}
        sig = ([(t.id, t.area, t.task, t.status, t.seen, t.size) for t in terms], pct, reset, week)
        if sig != self.last:
            self.last = sig
            self.changed.emit(terms, pct, usage)

    @staticmethod
    def recent_hook(now, within=90):
        """A hook wrote in the last 90 s, so Claude Code runs somewhere the
        process check cannot see (npm install in a terminal runs as node.exe)."""
        try:
            return any(now - f.stat().st_mtime < within for f in (DIR / "terminals").glob("*.json"))
        except Exception:
            return False

    @staticmethod
    def claude_running():
        try:
            import psutil
            # VS Code, Cursor, Windsurf, the Claude desktop app and the native claude CLI
            names = {"code.exe", "claude.exe", "cursor.exe", "windsurf.exe"}
            return any((p.info["name"] or "").lower() in names
                       for p in psutil.process_iter(["name"]))
        except Exception:
            return True

    def read_asks(self, now):
        asks = []
        for f in (DIR / "asks").glob("*.json"):
            try:
                a = json.loads(f.read_text("utf-8"))
            except Exception:
                continue
            if a.get("open") and now - a.get("t", 0) < 600:
                asks.append(a)
        asks.sort(key=lambda a: a.get("t", 0))
        sig = [a["id"] for a in asks]
        if sig != self.last_asks:
            self.last_asks = sig
            self.asks_changed.emit(asks)

    def answer(self, ask, choice):
        """choice is allow, deny or vscode (show the normal prompt instead)."""
        try:
            (DIR / "answers").mkdir(parents=True, exist_ok=True)
            (DIR / "answers" / f"{ask['sid']}.json").write_text(
                json.dumps({"id": ask["id"], "choice": choice}), "utf-8")
            log.info("permission %s %s", choice, ask.get("tool"))
        except Exception:
            log.exception("answer")

    def mark_seen(self, tid):
        self.seen[tid] = True
