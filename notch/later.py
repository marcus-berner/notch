"""Send later (Dec 6, Marcus picked design B). Type "later" plus a message in the
Alt+Space card, pick a time from 6 quick picks or type one, pick the chat.

At that time scripts/later_run.py runs Claude in the Marcus folder (claude -p,
like the morning recap). It waits while the chat is busy, emails Marcus the
result, and his own reply on that email thread runs the chat again.

One file per job in %LOCALAPPDATA%\\notch\\later, so the notch and a runner
never write the same file at the same moment in normal use. Never deleted,
a cancelled job stays with status "cancelled".

Pure helpers at the top (no Qt) so tests can call them.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
JOBS = DIR / "later"
TERMS = DIR / "terminals"
RUNNER = ROOT / "scripts" / "later_run.py"
PYW = ROOT / ".venv" / "Scripts" / "pythonw.exe"
BUSY_STALE = 2 * 3600        # a "working" file older than this is left over, not busy
NO_WINDOW = 0x08000000
DETACHED = 0x00000008

# the 6 quick picks, in the order the row shows them (design B)
PICKS = ["In 1 hour", "Tmrw morning", "Tmrw after reset", "Tmrw evening", "Next weekday", "Type a time"]
MORNING, EVENING, WEEKDAY_AT = (8, 0), (19, 0), (9, 0)
RESET = (9, 0)               # weekly usage reset, Mon 9 am since Dec 7 2026, picks 5 min after


# ---------- times ----------
def _at(d: date, hm) -> datetime:
    return datetime(d.year, d.month, d.day, hm[0], hm[1])


def quick_time(i: int, now: datetime, reset=RESET) -> datetime | None:
    """When quick pick i fires. Type a time returns None, the typed words decide."""
    tmrw = now.date() + timedelta(days=1)
    if i == 0:
        return (now + timedelta(hours=1)).replace(second=0, microsecond=0)
    if i == 1:
        return _at(tmrw, MORNING)
    if i == 2:
        return _at(tmrw, reset) + timedelta(minutes=5)
    if i == 3:
        return _at(tmrw, EVENING)
    if i == 4:
        d = tmrw
        while d.weekday() >= 5:
            d += timedelta(days=1)
        return _at(d, WEEKDAY_AT)
    return None


def _hm(t: str) -> tuple[int, int]:
    """'3 pm' or '3:30 am' from parse.pull_time to (15, 0)."""
    m = re.match(r"(\d{1,2})(?::(\d{2}))? (am|pm)", t)
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    return (h % 12 + (12 if ap == "pm" else 0), mi)


def typed_time(text: str, now: datetime) -> tuple[datetime | None, str]:
    """A time typed in the message, like "fri 3pm" or "in 2 hours". Returns the
    time and the message with the time words taken out. Reuses the capture
    card's own date and time readers."""
    from .capture.parse import pull_date, pull_time
    m = re.search(r"\bin (\d{1,2}) ?(min|mins|minutes|hour|hours|hr|hrs)\b", text, flags=re.I)
    if m:
        n = int(m.group(1))
        mins = n if m.group(2).lower().startswith("m") else n * 60
        rest = (text[:m.start()] + text[m.end():])
        return (now + timedelta(minutes=mins)).replace(second=0, microsecond=0), _tidy(rest)
    t, rest = pull_time(text)
    d, rest = pull_date(rest, now.date())
    if not t and not d:
        return None, text.strip()
    hm = _hm(t) if t else MORNING
    if not d:                      # only a time, today if still ahead, else tomorrow
        d = now.date()
        if _at(d, hm) <= now:
            d += timedelta(days=1)
    when = _at(d, hm)
    if "tonight" in text.lower() and not t:
        when = _at(d, EVENING)
    return when, _tidy(rest)


def _tidy(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip(" ,.-")
    s = re.sub(r"^(at|on|by)\s+", "", s, flags=re.I)
    s = re.sub(r"\s+(at|on|by)$", "", s, flags=re.I)
    return s


def fmt_when(when: datetime, now: datetime | None = None) -> str:
    """Mon 9:05 am, or today 3 pm, the Brain's plain style."""
    now = now or datetime.now()
    t = f"{when.hour % 12 or 12}" + (f":{when.minute:02d}" if when.minute else "") + (" am" if when.hour < 12 else " pm")
    if when.date() == now.date():
        return f"today {t}"
    if when.date() - now.date() < timedelta(days=7):
        return f"{when:%a} {t}"
    return f"{when:%a} {when:%b} {when.day}, {t}"


def title_of(text: str, n: int = 48) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    t = t[:1].upper() + t[1:]
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


# ---------- chats ----------
def busy(sid: str, now: float | None = None) -> bool:
    """True while that chat is working or waiting on a permission ask."""
    if not sid or sid == "new":
        return False
    now = now or time.time()
    try:
        d = json.loads((TERMS / f"{sid}.json").read_text("utf-8"))
    except Exception:
        return False
    return d.get("status") in ("working", "needs") and now - d.get("t", 0) < BUSY_STALE


# ---------- jobs ----------
def path_of(jid: str) -> Path:
    return JOBS / f"{jid}.json"


def load(jid: str) -> dict | None:
    try:
        return json.loads(path_of(jid).read_text("utf-8"))
    except Exception:
        return None


def save(job: dict):
    JOBS.mkdir(parents=True, exist_ok=True)
    tmp = path_of(job["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(job, indent=1), "utf-8")
    os.replace(tmp, path_of(job["id"]))


def update(jid: str, **kw) -> dict | None:
    job = load(jid)
    if job is None:
        return None
    job.update(kw)
    save(job)
    return job


def all_jobs() -> list[dict]:
    out = []
    for f in JOBS.glob("*.json") if JOBS.exists() else []:
        try:
            out.append(json.loads(f.read_text("utf-8")))
        except Exception:
            continue
    return out


def new_job(text: str, when: datetime, chat: str = "new", chat_name: str = "New chat") -> dict:
    job = {"id": uuid.uuid4().hex[:8], "text": text.strip(), "title": title_of(text),
           "when": when.isoformat(timespec="minutes"), "chat": chat or "new", "chat_name": chat_name,
           "status": "waiting", "created": datetime.now().isoformat(timespec="seconds"),
           "session": "" if chat in ("", "new", None) else chat, "result": "", "replies": 0}
    save(job)
    return job


def due(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    return [j for j in all_jobs() if j.get("status") == "waiting"
            and datetime.fromisoformat(j["when"]) <= now]


def lists(now: datetime | None = None) -> dict:
    """What the Later card shows. Waiting soonest first, Done newest first."""
    now = now or datetime.now()
    js = all_jobs()
    live = ("waiting", "starting", "busy", "running", "replying")
    wait = sorted([j for j in js if j.get("status") in live], key=lambda j: j["when"])
    done = sorted([j for j in js if j.get("status") in ("done", "failed")],
                  key=lambda j: j.get("finished", ""), reverse=True)
    return {"waiting": wait, "done": done[:6], "count": len(wait), "now": now.isoformat()}


def launch(jid: str, *extra: str):
    """Start the runner as its own process, so a notch restart never cuts a run."""
    exe = str(PYW if PYW.exists() else sys.executable)
    subprocess.Popen([exe, "-I", str(RUNNER), jid, *extra], cwd=str(ROOT),
                     creationflags=NO_WINDOW | DETACHED, close_fds=True)


# ---------- the notch side (Qt) ----------
try:
    from PySide6.QtCore import QObject, QTimer, Signal
except Exception:          # tests without Qt
    QObject = object


if QObject is not object:
    class Later(QObject):
        changed = Signal(dict)       # lists() for the card
        finished = Signal(dict)      # a job just finished, for the blue bubble

        def __init__(self, log=print):
            super().__init__()
            self.log = log
            self.status = {}          # id to last seen status, to spot a fresh finish
            self.sig = None
            t = QTimer(self)
            t.timeout.connect(self.tick)
            t.start(15000)
            QTimer.singleShot(3000, self.tick)       # catch up on anything missed while off

        def tick(self):
            try:
                for j in due():
                    update(j["id"], status="starting")
                    self.log(f"later run {j['id']} {j['title']}")
                    launch(j["id"])
                data = lists()
                for j in data["done"]:
                    old = self.status.get(j["id"])
                    if old and old != j["status"]:
                        self.finished.emit(j)
                for j in data["waiting"] + data["done"]:
                    self.status[j["id"]] = j["status"]
                sig = json.dumps([(j["id"], j["status"], j["when"]) for j in data["waiting"] + data["done"]])
                if sig != self.sig:
                    self.sig = sig
                    self.changed.emit(data)
            except Exception as e:
                self.log(f"later tick failed: {e}")

        def add(self, text, when, chat="new", chat_name="New chat"):
            j = new_job(text, when, chat, chat_name)
            self.log(f"later added {j['id']} for {j['when']} in {chat_name}")
            self.tick()
            return j

        def act(self, kind, jid):
            """cancel, now (run now) or reply runs. Edit is handled by the card."""
            j = load(jid)
            if not j:
                return
            if kind == "cancel" and j["status"] in ("waiting", "busy"):
                update(jid, status="cancelled")
            elif kind == "clear" and j["status"] in ("done", "failed"):
                update(jid, status="cleared")    # off the Done list, the file stays (Marcus Dec 10)
            elif kind == "now" and j["status"] == "waiting":
                update(jid, when=datetime.now().isoformat(timespec="minutes"))
            self.log(f"later {kind} {jid}")
            self.tick()

        def reply(self, info):
            """Marcus replied by email to a finished run. Only his own address gets
            here (mail.py checks it). Runs the same chat with his words."""
            j = load(info["id"])
            if not info.get("text"):
                self.log(f"later reply with no words for {info['id']}, skipped")
                return
            if not j or j["status"] not in ("done", "failed") or not j.get("session"):
                self.log(f"later reply ignored for {info['id']}")
                return
            (JOBS / "replies").mkdir(parents=True, exist_ok=True)
            n = j.get("replies", 0) + 1
            f = JOBS / "replies" / f"{j['id']}-{n}.json"
            f.write_text(json.dumps(info), "utf-8")
            update(j["id"], status="replying", replies=n)
            self.log(f"later reply {j['id']} #{n}")
            launch(j["id"], "--reply", str(f))
            self.tick()
