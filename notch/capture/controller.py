"""Brain capture inside the notch. Holds the typed line and what it means.

No drawing and no Qt widgets here. ui.py asks this object what to show
and passes key presses to it. That keeps it testable and keeps ui.py small.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .. import areas as area_cfg
from .brain import Brain, Match
from .parse import Plan, fmt_day, parse, pull_date, tidy

ROOT = Path(__file__).resolve().parents[2]
CONFIG = area_cfg.config_path()   # capture_config.json, the example on a fresh clone (areas.py)
NO_WINDOW = 0x08000000

KIND = {                      # label, colour (Apple system colours the notch already uses)
    "task":     ("Task", "#0A84FF"),
    "reminder": ("Reminder", "#FF9F0A"),
    "log":      ("Log", "#30D158"),
    "idea":     ("Idea", "#BF5AF2"),
    "now":      ("Short term", "#FFD60A"),
    "free":     ("When free", "#64D2FF"),
    "search":   ("Search", "#8E8E93"),
}


@dataclass
class Chip:
    text: str
    colour: str               # hex
    strong: bool = False


def open_in_editor(path, line=None):
    target = f"{path}:{line}" if line else str(path)
    subprocess.Popen(["cmd", "/c", "code", "-g", target], creationflags=NO_WINDOW)


class Capture:
    def __init__(self, log=print):
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg["brain_dir"] = os.path.expandvars(os.path.expanduser(cfg["brain_dir"]))
        self.cfg = cfg
        self.brain = Brain(cfg)
        self.areas = list(cfg["areas"])
        self.log = log
        self.active = False
        self.mode = "capture"
        self.last = None          # (path, line) of the last filed line, for undo
        self.setting_cb = None    # app.py, saves a countdown or weather city (Dec 6)
        self.city_slot = 1        # which weather city "city <name>" replaces
        self.later_cb = None      # app.py, schedules a Send later job (Dec 6)
        self.chats_fn = lambda: []    # app.py, open terminals as (session id, title, status)
        self.editing = None       # Send later job id being edited
        self.sorted_cb = None     # app.py, told "Short term, ..." once a dump line is filed (Dec 20)
        self.reset()

    # ---------- state ----------
    def reset(self):
        self.text = ""
        self.cursor = 0
        self.anchor = None        # selection start, None when nothing is selected (Dec 8)
        self.area_override = None
        self.plan: Plan = parse("", self.brain.areas)
        self.dupe: Match | None = None
        self.hits: list[Match] = []
        self.sel = 0
        self.flash = ""           # "Filed to Tasks, Work" after Enter
        self.error = ""
        self.later_pick = 0       # quick time picked, Left Right (Send later, Dec 6)
        self.later_chat = 0       # chat picked, Up Down, 0 is New chat

    def open(self):
        self.reset()
        self.editing = None
        self.active = True
        self.mode = "capture"     # capture or inbox

    # ---------- Send later (Dec 6, design B) ----------
    def is_later(self) -> bool:
        if not self.later_cb:              # Send later is off since Dec 20 (Marcus)
            return False
        t = self.text.lstrip().lower()
        return t == "later" or t.startswith("later ")

    def later_chats(self) -> list[tuple[str, str, str]]:
        try:
            ts = list(self.chats_fn() or [])
        except Exception:
            ts = []
        return [("new", "New chat", "")] + ts

    def later_info(self, now=None) -> dict:
        """Message, time and chat the later line would schedule right now."""
        from datetime import datetime
        from ..later import PICKS, fmt_when, quick_time, typed_time
        now = now or datetime.now()
        msg = self.text.lstrip()[5:].strip()
        typed, rest = typed_time(msg, now)
        pick = len(PICKS) - 1 if typed else min(self.later_pick, len(PICKS) - 1)
        when = typed if typed else quick_time(pick, now)
        chats = self.later_chats()
        ci = min(self.later_chat, len(chats) - 1)
        times = [quick_time(i, now) for i in range(len(PICKS))]
        labels = [fmt_when(t, now) if t else "" for t in times]
        if typed:
            labels[-1] = fmt_when(typed, now)
        return {"msg": rest if typed else msg, "when": when, "pick": pick, "typed": bool(typed),
                "labels": labels, "chats": chats, "chat": ci,
                "when_text": fmt_when(when, now) if when else ""}

    def later_move(self, step):
        from ..later import PICKS
        if self.later_info()["typed"]:
            return                     # a typed time wins, delete it to pick again
        self.later_pick = (self.later_pick + step) % (len(PICKS) - 1)   # Type a time is for typing

    def later_chat_move(self, step):
        n = len(self.later_chats())
        self.later_chat = (self.later_chat + step) % n

    def edit_later(self, job):
        """Edit on the Later card, the line comes back with its words and time."""
        self.open()
        self.editing = job["id"]
        sid = job.get("session") or job.get("chat")
        chats = self.later_chats()
        self.later_chat = next((i for i, c in enumerate(chats) if c[0] == sid), 0)
        from datetime import datetime
        when = datetime.fromisoformat(job["when"])
        t = f"{when:%b} {when.day} {when.hour % 12 or 12}:{when.minute:02d} {'am' if when.hour < 12 else 'pm'}"
        self.prefill(f"later {job['text']} {t}")
        self.later_info()   # warms the parse

    def later_submit(self) -> str:
        info = self.later_info()
        if not info["msg"]:
            self.error = "Type what Claude should do, after the word later"
            return ""
        if not info["when"]:
            self.error = "Type a time, like fri 3pm or in 2 hours"
            return ""
        sid, name, _ = info["chats"][info["chat"]]
        try:
            self.later_cb(info["msg"], info["when"], sid, name, self.editing)
        except Exception as e:
            self.log(f"send later failed: {e}")
            self.error = "Could not schedule it"
            return ""
        self.flash = f"Sends {info['when_text']}, {name if sid == 'new' else 'in ' + name}"[:60]
        self.editing = None
        return "flash"

    def prefill(self, s: str):
        """Open with words already typed, the Settings card uses it (Dec 6)."""
        self.text, self.cursor, self.anchor = s, len(s), None
        self._changed()

    def setting_cmd(self):
        """"countdown <name> <date>" or "city <name>", typed for the Settings card.
        Returns (kind, data) or None."""
        t = self.text.strip()
        first, _, rest = t.partition(" ")
        if first.lower() == "countdown" and self.setting_cb:
            d, label = pull_date(rest, date.today())
            return "countdown", {"label": tidy(label), "date": d}
        if first.lower() == "city" and self.setting_cb:
            return "city", {"name": rest.strip(), "slot": self.city_slot}
        if first.lower() == "word":              # dictation word list (Dec 10)
            from .. import words
            got = words.parse(rest)
            if got:
                return "word", {"word": got[0], "heard": got[1]}
        return None

    def task_line(self, text: str, hint: str = ""):
        """File a task from another card (inbox). Area guessed from the words."""
        from .parse import Plan, pull_area
        area, _, how = pull_area(f"{text} {hint}", self.brain.areas)
        plan = Plan("task", text, area=area, area_from=how)
        res = self.brain.file(plan)
        if res.ok:
            self.log(f"capture filed task from inbox: {res.line}")
        return res

    def close(self):
        self.active = False

    # ---------- what the notch shows ----------
    def chips(self) -> list[Chip]:
        cmd = self.setting_cmd()
        if cmd:
            name = {"countdown": "Countdown", "city": "Weather", "word": "Dictation word"}[cmd[0]]
            out = [Chip(name, "#BF5AF2", True)]
            if cmd[0] == "word":
                out.append(Chip(cmd[1]["word"], "#D1D1D6"))
            if cmd[0] == "countdown" and cmd[1]["date"]:
                out.append(Chip(fmt_day(cmd[1]["date"]), "#D1D1D6"))
            return out
        p = self.plan
        label, col = KIND[p.kind]
        if p.kind == "search":
            return [Chip(label, col, True)] if self.text.strip() else []
        out = [Chip(label + ("?" if p.dump else ""), col, True)]
        if p.kind != "idea":
            area = p.area or self.cfg.get("default_area")
            out.append(Chip(area + ("" if p.area_from == "typed" else "?"), "#D1D1D6"))
        if p.due:
            out.append(Chip(fmt_day(p.due) + (f", {p.time}" if p.time else ""), "#D1D1D6"))
        return out

    def preview(self) -> str:
        if self.setting_cmd() or self.plan.kind == "search" or not self.plan.text:
            return ""
        line, _ = self.brain.render(self.plan)
        return line

    def where(self) -> str:
        if self.setting_cmd() or self.plan.kind == "search":
            return ""
        return self.brain.render(self.plan)[1]

    def is_undo(self) -> bool:
        return self.text.strip().lower() == "undo"

    def hint(self) -> str:
        if self.error:
            return self.error
        cmd = self.setting_cmd()
        if cmd and cmd[0] == "countdown":
            if not cmd[1]["label"]:
                return "Type a name and a date, like Flight home dec 16"
            if not cmd[1]["date"]:
                return "Add a date, like dec 16 or fri"
            return f"Enter adds the countdown {cmd[1]['label']}, {fmt_day(cmd[1]['date'])}"
        if cmd:
            if not cmd[1]["name"]:
                return "Type a city, like Vancouver"
            return f"Enter sets weather city {cmd[1]['slot'] + 1} to {cmd[1]['name']}"
        if self.is_undo():
            return ("Enter takes back " + self.last[1][:60]) if self.last else "Nothing filed yet to take back"
        if self.text.strip().lower() in ("inbox", "mail", "email"):
            return "Enter opens your Gmail inbox, one email at a time"
        if not self.text.strip():
            return "Dump anything, Haiku sorts it"
        if self.dupe:
            return "Already in Tasks. Enter opens it, Shift+Enter adds anyway"
        if self.plan.kind == "search":
            return "Enter opens it in VS Code" if self.hits else "No matches yet"
        if self.plan.dump:
            return "Enter files it, Haiku picks the list"
        return "Enter files it · Tab changes the area"

    def rows(self) -> list[Match]:
        if self.is_undo() or self.setting_cmd():
            return []
        if self.plan.kind == "search":
            return self.hits
        return [self.dupe] if self.dupe else []

    # ---------- typing ----------
    def _changed(self, keep_area=False):
        if not keep_area:
            self.area_override = None
        self.error = ""
        if self.is_later():                 # Send later line, no Brain search per key
            self.plan = parse("", self.brain.areas)
            self.dupe, self.hits, self.sel = None, [], 0
            return
        self.plan = parse(self.text, self.brain.areas)
        if self.area_override and self.plan.kind != "search":
            self.plan.area, self.plan.area_from = self.area_override, "typed"
        self.dupe = self.brain.find_duplicate(self.plan)
        self.hits = (self.brain.search(self.plan.text)
                     if self.plan.kind == "search" and len(self.text.strip()) > 1 and not self.setting_cmd() else [])
        self.sel = 0

    # selection (Marcus Dec 8, select words and fix the middle of a line).
    # anchor is where the selection started, the cursor is the other end.
    def selection(self) -> tuple[int, int] | None:
        a = getattr(self, "anchor", None)
        if a is None or a == self.cursor:
            return None
        return (min(a, self.cursor), max(a, self.cursor))

    def selected_text(self) -> str:
        s = self.selection()
        return self.text[s[0]:s[1]] if s else ""

    def _drop_selection(self) -> bool:
        """Delete the selected words. True when something was selected."""
        s = self.selection()
        self.anchor = None
        if not s:
            return False
        self.text = self.text[:s[0]] + self.text[s[1]:]
        self.cursor = s[0]
        return True

    def insert(self, s: str):
        s = s.replace("\r", " ").replace("\n", " ")
        self._drop_selection()                      # typing replaces the selection
        self.text = self.text[:self.cursor] + s + self.text[self.cursor:]
        self.cursor += len(s)
        self._changed()

    def word_start(self, i: int) -> int:
        while i > 0 and self.text[i - 1] == " ":
            i -= 1
        while i > 0 and self.text[i - 1] != " ":
            i -= 1
        return i

    def word_end(self, i: int) -> int:
        n = len(self.text)
        while i < n and self.text[i] == " ":
            i += 1
        while i < n and self.text[i] != " ":
            i += 1
        return i

    def backspace(self, word=False):
        if self._drop_selection():
            self._changed()
            return
        if self.cursor == 0:
            return
        start = self.word_start(self.cursor) if word else self.cursor - 1
        self.text = self.text[:start] + self.text[self.cursor:]
        self.cursor = start
        self._changed()

    def delete(self, word=False):
        if self._drop_selection():
            self._changed()
            return
        if self.cursor < len(self.text):
            end = self.word_end(self.cursor) if word else self.cursor + 1
            self.text = self.text[:self.cursor] + self.text[end:]
            self._changed()

    def move(self, step: int, home=False, end=False, select=False, word=False):
        """Arrow keys. select (Shift) grows the selection, word (Ctrl) jumps a word.
        Without Shift, Left or Right on a selection lands on its edge."""
        s = self.selection()
        if select:
            if getattr(self, "anchor", None) is None:
                self.anchor = self.cursor
        else:
            self.anchor = None
            if s and not (home or end or word):
                self.cursor = s[0] if step < 0 else s[1]
                return
        if home:
            self.cursor = 0
        elif end:
            self.cursor = len(self.text)
        elif word:
            self.cursor = self.word_start(self.cursor) if step < 0 else self.word_end(self.cursor)
        else:
            self.cursor = max(0, min(len(self.text), self.cursor + step))

    def select_all(self):
        self.anchor, self.cursor = 0, len(self.text)

    def place(self, i: int, select=False):
        """Mouse. A click puts the cursor at i, a drag (select) grows the selection."""
        i = max(0, min(len(self.text), i))
        if select:
            if getattr(self, "anchor", None) is None:
                self.anchor = self.cursor
        else:
            self.anchor = None
        self.cursor = i

    def select_word(self, i: int):
        """Double click selects the word under the mouse."""
        i = max(0, min(len(self.text), i))
        if i < len(self.text) and self.text[i] == " ":
            self.anchor, self.cursor = i, i
            return
        a = i
        while a > 0 and self.text[a - 1] != " ":
            a -= 1
        b = i
        while b < len(self.text) and self.text[b] != " ":
            b += 1
        self.anchor, self.cursor = a, b

    def cut(self) -> str:
        t = self.selected_text()
        if t:
            self._drop_selection()
            self._changed()
        return t

    def select_row(self, step: int):
        n = len(self.rows())
        if n:
            self.sel = (self.sel + step) % n

    def cycle_area(self):
        if self.plan.kind in ("search", "idea") or not self.areas:
            return
        cur = self.area_override or self.plan.area or self.cfg.get("default_area", self.areas[0])
        i = self.areas.index(cur) if cur in self.areas else -1
        self.area_override = self.areas[(i + 1) % len(self.areas)]
        self._changed(keep_area=True)

    # ---------- Enter ----------
    def submit(self, force=False) -> str:
        """Returns "close", "flash" or "" (stay open)."""
        if self.is_later():
            return self.later_submit()
        rows = self.rows()
        cmd = self.setting_cmd()
        if cmd:
            kind, data = cmd
            if kind == "countdown" and not (data["label"] and data["date"]):
                return ""
            if kind == "city" and not data["name"]:
                return ""
            try:
                if kind == "word":
                    from .. import words
                    msg = words.add(data["word"], data["heard"])
                    self.log(f"capture word {data['word']!r} heard {data['heard']!r}")
                else:
                    msg = self.setting_cb(kind, data)
            except Exception as e:
                self.log(f"setting from capture failed: {e}")
                msg = None
            if not msg:
                self.error = "Could not find that city" if kind == "city" else "Could not save it"
                return ""
            self.flash = msg
            return "flash"
        if self.is_undo():
            return self.take_back()
        if self.text.strip().lower() in ("inbox", "mail", "email"):
            return "inbox"
        if self.plan.kind == "search":
            if rows:
                self.open_row(self.sel)
                return "close"
            return ""
        if self.dupe and not force:
            self.open_row(0)
            return "close"
        if self.plan.dump:                 # Haiku sorts it off the UI thread (Dec 20)
            threading.Thread(target=self.sort_and_file, args=(self.text, self.area_override),
                             daemon=True).start()
            self.flash = "Got it, sorting"
            return "flash"
        res = self.brain.file(self.plan, date.today())
        self.log(f"capture {'filed' if res.ok else 'failed'} {self.plan.kind}: {res.line or res.message}")
        if not res.ok:
            self.error = res.message
            return ""
        self.flash = res.message
        self.last = (res.path, res.line)
        return "flash"

    def sort_and_file(self, raw: str, area=None, today=None, ask=None):
        """Sort a dump line (Haiku, rules as the fallback) and file it. Runs on a thread."""
        from . import sort
        today = today or date.today()
        try:
            plan = sort.sort(raw, self.brain.areas, today, **({"ask": ask} if ask else {}))
        except Exception as e:
            self.log(f"capture sort failed, using rules: {e}")
            plan = sort.rules(raw, self.brain.areas, today)
        if area:                            # Tab picked an area, that wins
            plan.area, plan.area_from = area, "typed"
        res = self.brain.file(plan, today)
        self.log(f"capture sorted by {plan.sorted_by} as {plan.kind}: {res.line or res.message}")
        if res.ok:
            self.last = (res.path, res.line)
        if self.sorted_cb:
            try:
                self.sorted_cb(res.message if res.ok else "Could not file it, see the notch log")
            except Exception:
                pass
        return res

    @staticmethod
    def remove_line(path, line) -> bool:
        lines = path.read_text(encoding="utf-8").splitlines()
        for i in range(len(lines) - 1, -1, -1):
            if lines[i] == line:
                lines.pop(i)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return True
        return False

    def take_back(self) -> str:
        """Undo the last line this card filed, if it is still there word for word."""
        if not self.last:
            return ""
        path, line = self.last
        lines = path.read_text(encoding="utf-8").splitlines()
        for i in range(len(lines) - 1, -1, -1):
            if lines[i] == line:
                lines.pop(i)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                self.log(f"capture took back: {line}")
                self.last = None
                self.flash = "Took it back"
                return "flash"
        self.error = "That line changed since, open the file to fix it"
        return ""

    def open_row(self, i: int):
        rows = self.rows()
        if i < len(rows):
            open_in_editor(rows[i].path, rows[i].line_no)
