"""Sort a dumped Alt+Space line into the right list (Marcus Dec 20).

Alt+Space is a pure dump, no kind word and no area typed. Each line is sorted into
    now       Short term.md, small things for the next hour or so
    task      Tasks.md under its area, bigger open work
    reminder  Reminders.md on a date
    free      When free.md, someday items for when he is bored or free
    idea      today's note, Thoughts
    log       today's note, Log, something that already happened

Claude Haiku sorts it (claude.exe -p on his own plan, about 2 seconds, run off the UI
thread). The word rules below are the fallback when Haiku is slow, off or answers
badly, and they give the live guess shown while typing.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

from .parse import Plan, pull_area, pull_date, pull_time, tidy

SORTS = ("now", "task", "reminder", "free", "idea", "log")
MODEL = os.environ.get("NOTCH_SORT_MODEL", "claude-haiku-5-5")
TIMEOUT = 25            # seconds, the line is filed by the rules after that
NO_WINDOW = 0x08000000

FREE_RE = re.compile(r"\b(someday|some day|when (?:i'?m )?(?:free|bored)|eventually|one day|at some point|"
                     r"after exams|learn|explore|look into|watch|read up|try out|would be cool)\b", re.I)
IDEA_RE = re.compile(r"^(?:idea|what if|maybe|could|thought|it would be)\b", re.I)
LOG_RE = re.compile(r"^(?:sent|did|done|finished|met|called|talked|had|went|got|booked|paid|submitted)\b", re.I)
REMIND_RE = re.compile(r"\b(?:remind|reminder|don'?t forget)\b", re.I)


def claude_exe() -> str:
    p = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".local" / "bin" / "claude.exe"
    return str(p) if p.exists() else (shutil.which("claude") or str(p))


def rules(raw: str, areas: dict, today: date) -> Plan:
    """Best guess from words alone. Never returns search."""
    text = raw.strip()
    t, rest = pull_time(text)
    due, rest = pull_date(rest, today)
    if due or REMIND_RE.search(text):
        kind = "reminder"
    elif IDEA_RE.search(text):
        kind = "idea"
    elif LOG_RE.search(text):
        kind = "log"
    elif FREE_RE.search(text):
        kind = "free"
    else:
        kind = "now"
    if kind != "reminder":
        rest, t, due = text, None, None
    else:
        rest = REMIND_RE.sub("", rest)
        rest = re.sub(r"^\s*(?:me\s+)?(?:to\s+)?", "", rest, flags=re.I)
    area, rest, how = pull_area(rest, areas)
    plan = Plan(kind, tidy(rest), area=area, area_from=how, due=due, time=t, raw=raw)
    plan.dump, plan.sorted_by = True, "rules"
    if kind == "reminder" and not plan.due:
        plan.due = today + timedelta(days=1)
        plan.notes.append("no date typed, set to tomorrow")
    return plan


def prompt(raw: str, areas: dict, today: date) -> str:
    area_lines = "\n".join(f"- {k}: {', '.join(v.get('words', [])[:10])}" for k, v in areas.items())
    return f"""Sort one line Marcus typed into his quick capture box. Today is {today:%A} {today.isoformat()}.

Kinds
- now: a small thing to do today or in the next few hours
- task: bigger open work, more than one sitting, or due weeks away
- reminder: something to be told about on a set date (give the date)
- free: someday, when bored or free, learning, exploring, no urgency
- idea: a thought or idea, not a to do
- log: something that already happened

Rules
- A small action tied to a date (check in, follow up, call, email on a day) is a reminder, not a task.
- A task is only for work that takes more than one sitting, like a deck, a guide or a module.
- Someday, when free, when bored, one day, eventually, after exams: always free, even if it sounds like an idea.
- No date and doable today in under an hour: now.

Areas, pick the best one by these words
{area_lines}

Answer with one JSON object and nothing else.
{{"kind": "...", "area": "...", "text": "the line in his own words, tidied, without the date words", "date": "YYYY-MM-DD or null"}}

Line: {raw.strip()}"""


def ask_haiku(text: str) -> str:
    """Run Haiku on his Claude plan. Returns its text, "" on any failure."""
    if os.environ.get("NOTCH_SORTER", "").lower() == "off":
        return ""
    try:
        p = subprocess.run([claude_exe(), "-p", "--model", MODEL, "--tools", "", "--no-session-persistence",
                            "--output-format", "text"], input=text, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TIMEOUT, cwd=tempfile.gettempdir(),
                           creationflags=NO_WINDOW if os.name == "nt" else 0)
        return (p.stdout or "").strip() if p.returncode == 0 else ""
    except Exception:
        return ""


def read_answer(answer: str, raw: str, areas: dict, today: date) -> Plan | None:
    """Turn Haiku's JSON into a Plan, None when it makes no sense."""
    m = re.search(r"\{.*\}", answer or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    kind = str(d.get("kind", "")).lower().strip()
    text = tidy(str(d.get("text") or ""))
    if kind not in SORTS or not text:
        return None
    guess = rules(raw, areas, today)
    area = str(d.get("area") or "").lower().strip()
    # his own area words win when one matches, Haiku picks only when none do (Dec 20)
    pick = guess.area if guess.area else (area if area in areas else None)
    plan = Plan(kind, text, area=pick, area_from="guessed" if pick else "none", raw=raw)
    try:
        plan.due = date.fromisoformat(str(d.get("date"))) if d.get("date") else None
    except ValueError:
        plan.due = None
    if plan.due and plan.due < today:
        plan.due = None
    if kind == "reminder":
        plan.time = guess.time
        if not plan.due:
            plan.due = guess.due or today + timedelta(days=1)
    elif kind != "task":
        plan.due = None
    plan.dump, plan.sorted_by = True, "haiku"
    return plan


def sort(raw: str, areas: dict, today: date | None = None, ask=ask_haiku) -> Plan:
    """Haiku first, rules when Haiku gives nothing usable."""
    today = today or date.today()
    plan = read_answer(ask(prompt(raw, areas, today)), raw, areas, today)
    return plan or rules(raw, areas, today)
