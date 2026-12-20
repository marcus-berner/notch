"""Reminders card (Dec 6). Today's reminders, past due ones, tasks due today and
the next 7 days, read from the Brain every 2 minutes.

Sources (Marcus folder, 01 Brain)
  Reminders.md   "- [ ] YYYY-MM-DD | what | context"
  Tasks.md       "- [ ] what (area, due Sun Dec 6, ...)"
  Short term.md  "- [ ] YYYY-MM-DD added | what | area"   (Dec 20, the Short term tab)
  When free.md   "- [ ] what (area, source)"             (read but not shown, long term stays off the notch)

Short term lines not ticked roll over, shown "from yesterday" (or "from Dec 18").

The 8:01 am recap ticks each reminder after it emails it, so reminders dated
today show even when ticked (Marcus picked this Dec 6). Ticking one of those
from the notch only hides it here, in %LOCALAPPDATA%\\notch\\reminders_hidden.json.

Writes (tick done, snooze to tomorrow, undo) change one line only. The file is
read again right before writing, the full line must match, and every other
byte of the file stays as it was. Other terminals edit these files too.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import areas as area_cfg

log = logging.getLogger("notch")
BRAIN = area_cfg.notes_dir() or Path(os.environ.get("BRAIN_DIR", Path.home() / "Brain"))   # brain_dir in capture_config.json (Dec 8)
REMINDERS = BRAIN / area_cfg.notes_file("reminders", "Reminders.md")
TASKS = BRAIN / area_cfg.notes_file("tasks", "Tasks.md")
SHORT = BRAIN / area_cfg.notes_file("short_term", "Short term.md")
FREE = BRAIN / area_cfg.notes_file("when_free", "When free.md")
HIDDEN = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "reminders_hidden.json"
EVERY = 120          # seconds between reads
AHEAD = 7            # days in Coming up

REM_RE = re.compile(r"^- \[( |x|X)\] (\d{4}-\d{2}-\d{2}) \| ([^|]*?)\s*(?:\||$)")
TASK_RE = re.compile(r"^- \[ \] (.+)$")
MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
DUE_RE = re.compile(r"\bdue (?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]* )?"
                    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})\b", re.I)


# ---- reading ---------------------------------------------------------------
def tail_group(line: str) -> tuple[str, str]:
    """Split "what (area, due ...)" into what and the last bracket group."""
    s = line.rstrip()
    if not s.endswith(")"):
        return s, ""
    depth = 0
    for i in range(len(s) - 1, -1, -1):
        depth += {")": 1, "(": -1}.get(s[i], 0)
        if depth == 0:
            return s[:i].rstrip(), s[i + 1:-1]
    return s, ""


def due_date(group: str, today: date) -> date | None:
    """First "due Mon Dec 6" in the bracket group. The year is whichever puts it
    closest to today, so a December list can hold January dates."""
    m = DUE_RE.search(group)
    if not m:
        return None
    mon, day = MONTHS[m.group(1).lower()], int(m.group(2))
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = date(y, mon, day)
        except ValueError:
            continue
        if best is None or abs((d - today).days) < abs((best - today).days):
            best = d
    return best


def parse_reminders(text: str, today: date, hidden: set[str] = frozenset()) -> dict:
    out = {"today": [], "past": [], "coming": []}
    for line in text.splitlines():
        m = REM_RE.match(line)
        if not m:
            continue
        try:
            d = date.fromisoformat(m.group(2))
        except ValueError:
            continue
        done = m.group(1) != " "
        parts = line.split("|", 2)
        item = {"kind": "rem", "line": line, "date": d.isoformat(), "what": m.group(3).strip(),
                "ctx": parts[2].strip() if len(parts) > 2 else "",
                "done": done, "file": "reminders"}
        if not item["what"]:
            continue
        if d == today:
            if line not in hidden:                 # shown ticked or not, the recap ticks them
                out["today"].append(item)
        elif d < today and not done:
            out["past"].append(item)
        elif today < d <= today + timedelta(days=AHEAD) and not done:
            out["coming"].append(item)
    for k in out:
        out[k].sort(key=lambda i: i["date"])
    return out


def parse_tasks(text: str, today: date) -> list[dict]:
    """Open tasks with a due date of today or earlier, soonest first."""
    items = []
    for line in text.splitlines():
        m = TASK_RE.match(line)
        if not m:
            continue
        what, group = tail_group(m.group(1))
        d = due_date(group, today)
        if not d or d > today:
            continue
        area = group.split(",")[0].strip().lower() if group else ""
        items.append({"kind": "task", "line": line, "date": d.isoformat(), "what": what,
                      "area": area, "ctx": group, "done": False, "file": "tasks"})
    items.sort(key=lambda i: i["date"])
    return items


def since(d: date, today: date) -> str:
    """Roll over tag for a Short term line, "" when added today."""
    if d >= today:
        return ""
    return "from yesterday" if d == today - timedelta(days=1) else f"from {d:%b} {d.day}"


def parse_short(text: str, today: date) -> list[dict]:
    """Open Short term lines, oldest first, so roll overs sit on top."""
    items = []
    for line in text.splitlines():
        m = REM_RE.match(line)
        if not m or m.group(1) != " ":
            continue
        try:
            d = date.fromisoformat(m.group(2))
        except ValueError:
            continue
        parts = line.split("|", 2)
        area = parts[2].strip().lower() if len(parts) > 2 else ""
        what = m.group(3).strip()
        if what:
            items.append({"kind": "now", "line": line, "date": d.isoformat(), "what": what, "area": area,
                          "ctx": "", "since": since(d, today), "done": False, "file": "now"})
    items.sort(key=lambda i: i["date"])
    return items


def parse_free(text: str) -> list[dict]:
    items = []
    for line in text.splitlines():
        m = TASK_RE.match(line)
        if not m:
            continue
        what, group = tail_group(m.group(1))
        area = group.split(",")[0].strip().lower() if group else ""
        items.append({"kind": "free", "line": line, "date": "", "what": what, "area": area,
                      "ctx": group, "done": False, "file": "free"})
    return items


def collect(rem_text: str, task_text: str, today: date, hidden: set[str] = frozenset(),
            short_text: str = "", free_text: str = "") -> dict:
    r = parse_reminders(rem_text, today, hidden)
    r["tasks"] = parse_tasks(task_text, today)
    r["now"] = parse_short(short_text, today)
    r["free"] = parse_free(free_text)
    # badge, everything due today or past due that is not done yet
    r["count"] = (sum(1 for i in r["today"] if not i["done"]) + len(r["past"]) + len(r["tasks"])
                  + len(r["now"]))          # Short term counts too, it is the Tasks card (Dec 20)
    r["today_iso"] = today.isoformat()
    return r


# ---- Start, a chat that does the reminder (Marcus Dec 8) ----------------------
DONE_SCRIPT = Path(__file__).resolve().parent.parent / "hooks" / "reminder_done.py"


def item_area(item: dict, cfg: dict) -> str:
    """The task's own area when it names one, else a guess from its words."""
    keys = {a.key for a in area_cfg.from_config(cfg)}
    if item.get("area") in keys:
        return item["area"]
    return area_cfg.guess_area(f'{item.get("what", "")} {item.get("ctx", "")}', cfg)


def starter_prompt(item: dict, area: str) -> str:
    """A prompt a fresh chat can act on. The reminder stays in the notch until
    he ticks it, or shows the chat proof and the chat closes it."""
    src = {"reminders": REMINDERS.name, "now": SHORT.name, "free": FREE.name}.get(item.get("file"), TASKS.name)
    head = (f"{area.upper() if len(area) <= 3 else area.title()} area. Load it like /start {area}, "
            f"skip the brief and go straight to this.") if area else "No area matched, pick the right one from the Brain."
    lines = [
        head,
        "",
        "Help me get this reminder from my notch done.",
        f"Reminder, {item.get('what', '')}",
        f"Due {item.get('date', '')}",
    ]
    if item.get("ctx"):
        lines.append(f"Context, {item['ctx']}")
    lines += [
        f"Brain line in 01 Brain/{src}",
        item.get("line", ""),
        "",
        "Do the work, or draft what I need to send (I send it myself). Ask only what you must.",
        "Leave the reminder open. It stays in the notch until I tick it there, or until I show you",
        "a screenshot that it is done. Then close it with",
        f'python -I "{DONE_SCRIPT.as_posix()}" "{item.get("what", "").replace(chr(34), "")[:80]}"',
    ]
    return "\n".join(lines)


# ---- writing, one line only --------------------------------------------------
class LineChanged(Exception):
    """The line is not in the file any more (another terminal changed it)."""


def swap_line(path: Path, old: str, new: str) -> None:
    """Replace one exact line. Reads the file fresh, keeps line endings and every
    other line as they are, writes through a temp file."""
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    try:
        i = lines.index(old)
    except ValueError:
        raise LineChanged(old) from None
    lines[i] = new
    tmp = path.with_suffix(path.suffix + ".notch-tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    # Windows refuses to replace a file another thread has open (the background
    # refresh reads these files), so retry briefly instead of failing the action.
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


def ticked(line: str) -> str:
    return line.replace("- [ ]", "- [x]", 1)


def snoozed(line: str, today: date) -> str:
    """Open again, dated tomorrow. Reopens a line the recap already ticked."""
    tomorrow = (today + timedelta(days=1)).isoformat()
    return re.sub(r"^- \[( |x|X)\] \d{4}-\d{2}-\d{2}", f"- [ ] {tomorrow}", line, count=1)


def snoozed_task(line: str, today: date) -> str:
    """Task due tomorrow. Swaps the last "due Sun Dec 6" in the line (the one in
    the bracket at the end) for tomorrow's date, same style."""
    hits = list(DUE_RE.finditer(line))
    if not hits:
        return line
    t = today + timedelta(days=1)
    m = hits[-1]
    return line[:m.start()] + f"due {t:%a %b} {t.day}" + line[m.end():]


# ---- the Qt side ---------------------------------------------------------------
class Reminders(QObject):
    changed = Signal(dict)
    done = Signal(str)          # short message for the card foot, "" on failure

    def __init__(self, reminders: Path = REMINDERS, tasks: Path = TASKS, hidden: Path = HIDDEN,
                 short: Path = SHORT, free: Path = FREE):
        super().__init__()
        self.paths = {"reminders": reminders, "tasks": tasks, "now": short, "free": free}
        self.hidden_path = hidden
        self.lock = threading.Lock()
        self.last = None          # (what, file, old line, new line or None for a hide)
        threading.Thread(target=self._loop, daemon=True).start()

    def _hidden(self) -> dict:
        try:
            return json.loads(self.hidden_path.read_text("utf-8"))
        except Exception:
            return {}

    def _save_hidden(self, h: dict) -> None:
        today = date.today().isoformat()
        h = {k: v for k, v in h.items() if v >= today}      # old days drop off
        self.hidden_path.parent.mkdir(parents=True, exist_ok=True)
        self.hidden_path.write_text(json.dumps(h), "utf-8")

    def read(self) -> dict:
        def get(p):
            try:
                return p.read_text("utf-8", errors="replace")
            except OSError:
                return ""
        today = date.today()
        hidden = {k for k, v in self._hidden().items() if v == today.isoformat()}
        return collect(get(self.paths["reminders"]), get(self.paths["tasks"]), today, hidden,
                       get(self.paths["now"]), get(self.paths["free"]))

    def refresh(self):
        threading.Thread(target=lambda: self.changed.emit(self.read()), daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.changed.emit(self.read())
            except Exception:
                log.exception("reminders")
            time.sleep(EVERY)

    # actions, run off the UI thread
    def act(self, what: str, item: dict):
        threading.Thread(target=self._act, args=(what, item), daemon=True).start()

    def _act(self, what, item):
        with self.lock:
            msg = ""
            try:
                if what == "undo":
                    msg = self._undo()
                elif what == "tick" and item.get("done"):     # recap ticked it, hide for today
                    h = self._hidden()
                    h[item["line"]] = date.today().isoformat()
                    self._save_hidden(h)
                    self.last = ("hide", item["file"], item["line"], None)
                    msg = "Done, " + item["what"]
                elif what == "tick":
                    new = ticked(item["line"])
                    swap_line(self.paths[item["file"]], item["line"], new)
                    self.last = ("tick", item["file"], item["line"], new)
                    msg = "Done, " + item["what"]
                elif what == "snooze":          # every row has Tomorrow (Marcus Dec 6)
                    f = item["file"]
                    new = (snoozed if f in ("reminders", "now") else snoozed_task)(item["line"], date.today())
                    if new == item["line"]:              # already set for tomorrow, nothing to write
                        self.done.emit("Already tomorrow, " + item["what"])
                        return
                    swap_line(self.paths[f], item["line"], new)
                    self.last = ("snooze", f, item["line"], new)
                    msg = "Tomorrow, " + item["what"]
                log.info("reminder %s %s", what, item.get("what", "")[:60])
            except LineChanged:
                log.warning("reminder %s, line changed", what)
                msg = ""
            except Exception:
                log.exception("reminder %s", what)
                msg = ""
            self.done.emit(msg)
        self.refresh()

    def _undo(self) -> str:
        if not self.last:
            return ""
        kind, file, old, new = self.last
        self.last = None
        if kind == "hide":
            h = self._hidden()
            h.pop(old, None)
            self._save_hidden(h)
        else:
            swap_line(self.paths[file], new, old)
        return "Undone"
