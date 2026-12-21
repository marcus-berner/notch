"""Read and write the notes folder.

Every write re-reads the file right before it changes it and adds ONE line,
so other apps or terminals editing the same file at the same time lose nothing.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .. import areas as area_cfg
from .parse import Plan, fmt_day, fmt_short

STOP = {"the", "a", "an", "and", "or", "to", "for", "of", "with", "on", "in", "at",
        "my", "me", "up", "set", "get", "about", "by", "from", "is", "it", "do"}


@dataclass
class Result:
    ok: bool
    message: str                 # short line the window shows
    path: Path | None = None
    line_no: int | None = None   # 1 based, for "open in editor"
    line: str = ""


@dataclass
class Match:
    path: Path
    line_no: int
    text: str
    score: float


class Brain:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.root = Path(cfg["brain_dir"])
        f = cfg["files"]
        self.tasks = self.root / f["tasks"]
        self.reminders = self.root / f["reminders"]
        self.short_term = self.root / f.get("short_term", "Short term.md")    # Dec 20
        self.when_free = self.root / f.get("when_free", "When free.md")
        self.daily_dir = self.root / f["daily_dir"]
        self.areas = cfg["areas"]
        self.names = {a.key: a.name for a in area_cfg.from_config(cfg)}   # log labels (Dec 8)
        self.source = cfg.get("source_tag", "source launcher")
        self._cache: dict[Path, tuple[float, list[str]]] = {}   # search reads each file once until it changes

    def _lines(self, p: Path) -> list[str]:
        m = p.stat().st_mtime
        hit = self._cache.get(p)
        if hit and hit[0] == m:
            return hit[1]
        lines = read_lines(p)
        self._cache[p] = (m, lines)
        return lines

    # ---------- what a plan will write ----------
    def render(self, plan: Plan, today: date | None = None) -> tuple[str, str]:
        """Return (line, where) without touching any file."""
        today = today or date.today()
        area = plan.area or self.cfg.get("default_area", "life")
        if plan.kind == "task":
            bits = [area]
            if plan.due:
                bits.append("due " + fmt_day(plan.due) + (f" {plan.time}" if plan.time else ""))
            bits.append(f"{self.source} {fmt_short(today)}")
            section = self.areas.get(area, {}).get("section", "")
            return f"- [ ] {plan.text} ({', '.join(bits)})", f"{self.tasks.name}, {section.lstrip('# ')}"
        if plan.kind == "reminder":
            what = plan.text + (f" at {plan.time}" if plan.time else "")
            return (f"- [ ] {plan.due.isoformat()} | {what} | {area}, added from the launcher {fmt_short(today)}",
                    self.reminders.name)
        if plan.kind == "now":
            return f"- [ ] {today.isoformat()} | {plan.text} | {area}", "Short term"
        if plan.kind == "free":
            return f"- [ ] {plan.text} ({area}, {self.source} {fmt_short(today)})", "When free"
        if plan.kind == "log":
            label = self.names.get(area) or area_cfg.default_name(area)
            return f"- {label}, {plan.text}{self.cfg.get('log_suffix', '')}", "Today's note, Log"
        if plan.kind == "idea":
            return f"- Maybe, {plan.text[:1].lower() + plan.text[1:]}", "Today's note, Thoughts"
        return "", ""

    # ---------- writing ----------
    def file(self, plan: Plan, today: date | None = None) -> Result:
        today = today or date.today()
        if not plan.text:
            return Result(False, "Nothing to file yet")
        line, where = self.render(plan, today)
        try:
            if plan.kind == "task":
                area = plan.area or self.cfg.get("default_area", "life")
                section = self.areas[area]["section"]
                n = insert_in_section(self.tasks, section, line)
                return Result(True, f"Filed to Tasks, {section.lstrip('# ')}", self.tasks, n, line)
            if plan.kind == "reminder":
                n = append_line(self.reminders, line)
                return Result(True, f"Reminder set, {fmt_day(plan.due)}" + (f" {plan.time}" if plan.time else ""),
                              self.reminders, n, line)
            if plan.kind == "now":
                n = append_line(self.short_term, line)
                return Result(True, "Short term, " + plan.text[:40], self.short_term, n, line)
            if plan.kind == "free":
                n = append_line(self.when_free, line)
                return Result(True, "When free, " + plan.text[:40], self.when_free, n, line)
            if plan.kind in ("log", "idea"):
                note = self.daily_note(today)
                section = "## Log" if plan.kind == "log" else "## Thoughts"
                n = insert_in_section(note, section, line)
                return Result(True, "Logged to today" if plan.kind == "log" else "Saved to Thoughts", note, n, line)
        except Exception as e:                       # keep the window alive, show why
            return Result(False, f"Could not file it, {e}")
        return Result(False, "Nothing to file")

    def daily_note(self, today: date) -> Path:
        p = self.daily_dir / f"{today.isoformat()}.md"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                f"# {today.isoformat()}\n\n## Log\nOne line at a time from any terminal. Add only, never rewrite. Say 'log this', the log skill writes here.\n\n"
                "## Done today\n\n## What changed\n\n## To do\n\n## Thoughts\n", encoding="utf-8")
        return p

    # ---------- duplicates ----------
    def open_tasks(self) -> list[tuple[int, str]]:
        if not self.tasks.exists():
            return []
        out = []
        for i, l in enumerate(read_lines(self.tasks), 1):
            if l.lstrip().startswith("- [ ]"):
                out.append((i, l.strip()))
        return out

    def find_duplicate(self, plan: Plan) -> Match | None:
        if plan.kind != "task" or len(words(plan.text)) < 2:
            return None
        mine = words(plan.text)
        best = None
        for n, l in self.open_tasks():
            body = re.sub(r"\(.*?\)\s*$", "", l[5:])       # drop the "(area, due ...)" tail
            theirs = words(body)
            if not theirs:
                continue
            overlap = len(mine & theirs) / len(mine)
            if overlap >= 0.6 and (best is None or overlap > best.score):
                best = Match(self.tasks, n, l, overlap)
        return best

    # ---------- search ----------
    def search(self, query: str, limit: int = 4) -> list[Match]:
        terms = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 1]
        if not terms:
            return []
        skip = set(self.cfg.get("search_skip", []))
        hits: list[Match] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")]
            for fn in filenames:
                if not fn.endswith(".md"):
                    continue
                p = Path(dirpath) / fn
                name_hit = sum(t in fn.lower() for t in terms)
                try:
                    lines = self._lines(p)
                except (OSError, UnicodeDecodeError):
                    continue
                for i, l in enumerate(lines, 1):
                    low = l.lower()
                    if all(t in low for t in terms):
                        score = 1.0 + name_hit + (0.5 if l.lstrip().startswith("- [ ]") else 0)
                        score -= min(len(l), 400) / 2000           # shorter lines read better
                        hits.append(Match(p, i, l.strip(), score))
        hits.sort(key=lambda m: (-m.score, m.path.name))
        per_file: dict[Path, int] = {}
        out = []
        for h in hits:                                  # at most 2 lines per file
            if per_file.get(h.path, 0) >= 2:
                continue
            per_file[h.path] = per_file.get(h.path, 0) + 1
            out.append(h)
            if len(out) >= limit:
                break
        return out


# ---------- file helpers ----------
def read_lines(p: Path) -> list[str]:
    return p.read_text(encoding="utf-8").splitlines()


def write_lines(p: Path, lines: list[str], newline_end: bool = True) -> None:
    tmp = p.with_suffix(p.suffix + ".launcher-tmp")
    tmp.write_text("\n".join(lines) + ("\n" if newline_end else ""), encoding="utf-8")
    os.replace(tmp, p)


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1}


def insert_in_section(p: Path, heading: str, line: str) -> int:
    """Add the line after the last filled line under the heading. Returns its line number."""
    lines = read_lines(p)
    try:
        start = next(i for i, l in enumerate(lines) if l.strip() == heading)
    except StopIteration:
        lines += ["", heading, line]
        write_lines(p, lines)
        return len(lines)
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## ") or lines[j].startswith("# "):
            end = j
            break
    last = start
    for j in range(start + 1, end):
        if lines[j].strip() and lines[j].strip() != "-":
            last = j
    lines.insert(last + 1, line)
    write_lines(p, lines)
    return last + 2


def append_line(p: Path, line: str) -> int:
    lines = read_lines(p) if p.exists() else []
    while lines and not lines[-1].strip():
        lines.pop()
    lines.append(line)
    write_lines(p, lines)
    return len(lines)
