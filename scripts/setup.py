"""Notch setup. Plain questions, then it writes capture_config.json.

    python scripts\\setup.py

install.ps1 runs it once. Run it again any time to change your notes folder or
your areas. Standard library only. Nothing is deleted: every file it changes is
copied to <name>.bak-<date and time> first.

It asks about
  1. your notes folder (it can make a starter one with Tasks.md, Reminders.md, Daily)
  2. your areas, the few parts of your life the notch sorts things into.
     Ask your Claude for them, or type them in yourself
  3. the Claude Code hooks, for live terminal status (only if you say yes)
  4. weather cities and start with Windows
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from notch import areas as A  # noqa: E402  (standard library only)

CONFIG = A.user_config()
APP_CONFIG = ROOT / "config.json"
EXAMPLE = ROOT / "capture_config.example.json"
HOOK = ROOT / "hooks" / "notch_hook.py"
STARTUP = Path(os.environ.get("APPDATA", str(Path.home()))) / r"Microsoft\Windows\Start Menu\Programs\Startup\Notch.lnk"
MIN_AREAS, MAX_AREAS = 1, 10

CLAUDE_PROMPT = """I'm setting up a small desktop app (a notch at the top of my screen) that sorts my
tasks, reminders and screen time into a few areas of my life and work.

From what you know about me (our past chats, memory, projects, anything I've
told you), suggest 3 to 8 areas that cover my life and work right now. If you
know little about me, make your best guess from common areas and I'll edit them.

Reply with ONLY one JSON code block in exactly this shape, no other text:

{"areas": [
  {"name": "Work", "key": "work", "words": ["client", "deck", "report", "meeting", "invoice"]},
  {"name": "Health", "key": "health", "words": ["gym", "run", "doctor", "sleep", "meal prep"]}
]}

Rules:
- name is 1 to 3 words, how I'd say it.
- key is one short lowercase word, letters and numbers only, all keys different.
- words are 5 to 10 lowercase keywords, project names or people's first names that
  would show up in my tasks or window titles for that area. No word in two areas."""

HOOK_EVENTS = [            # (event, matcher, argument, timeout), the same set the author uses
    ("SessionStart", None, "start", 5),
    ("UserPromptSubmit", None, "prompt", 5),
    ("Notification", "permission_prompt", "needs", 5),
    ("PreToolUse", "AskUserQuestion", "needs", 5),
    ("PostToolUse", None, "tool", 5),
    ("Stop", None, "stop", 5),
    ("SessionEnd", None, "end", 5),
    ("PermissionRequest", None, "ask", 600),
]


# ---------- small helpers ----------
def say(text=""):
    print(text)


def ask(q, default=""):
    tail = f" [{default}]" if default else ""
    try:
        a = input(f"{q}{tail}: ").strip()
    except EOFError:
        a = ""
    return a or default


def yes(q, default=True):
    a = ask(q + (" (Y/n)" if default else " (y/N)")).lower()
    return default if not a else a.startswith("y")


def stamp():
    return time.strftime("%Y-%m-%d-%H%M")


def backup(p: Path) -> Path | None:
    """Copy a file to <name>.bak-<stamp> before it changes. Never deletes."""
    if not p.exists():
        return None
    b = p.with_name(f"{p.name}.bak-{stamp()}")
    shutil.copy2(p, b)
    return b


def write_json(p: Path, data: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "", str(text).lower())
    return s[:16]


# ---------- areas: parsing what Claude sends back ----------
def find_json(text: str):
    """The first JSON object or list in pasted text. Code fences and chatter
    around it are fine. None when there is no JSON."""
    text = re.sub(r"```[a-zA-Z]*", "\n", text or "")
    text = text.replace("“", '"').replace("”", '"').replace("’", "'")
    i = 0
    while True:
        starts = [p for p in (text.find("{", i), text.find("[", i)) if p >= 0]
        if not starts:
            return None
        i = min(starts)
        end = _closing(text, i)
        if end is None:
            return None              # not complete yet, a paste may still be coming in
        try:
            obj = json.loads(text[i:end + 1])
            if isinstance(obj, (dict, list)):
                return obj
        except ValueError:
            pass
        i = end + 1                  # broken block, never fall into its insides


def _closing(text: str, i: int):
    """Index of the bracket that closes the one at i, strings skipped. None if open."""
    depth, in_str, esc = 0, False, False
    for j in range(i, len(text)):
        c = text[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
            if depth == 0:
                return j
    return None


def clean_areas(obj) -> list[dict]:
    """Any reasonable shape to [{"key", "name", "words"}]. Bad entries are dropped.
    Accepts {"areas": [...]}, a plain list, or {"key": {"name":..., "words":[...]}}."""
    if isinstance(obj, dict) and "areas" in obj:
        obj = obj["areas"]
    if isinstance(obj, dict) and ("words" in obj or "name" in obj) and not isinstance(obj.get("name"), dict):
        obj = [obj]                  # one area on its own
    items = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            v = v if isinstance(v, dict) else {"words": v if isinstance(v, list) else []}
            items.append(dict(v, key=v.get("key") or k))
    elif isinstance(obj, list):
        items = [x if isinstance(x, dict) else {"name": str(x)} for x in obj]
    out, seen = [], set()
    for it in items:
        name = str(it.get("name") or it.get("key") or "").strip()
        key = slug(it.get("key") or name)
        if not key or key in seen:
            continue
        seen.add(key)
        words = []
        for w in it.get("words") or it.get("keywords") or []:
            w = str(w).strip().lower()
            if w and w not in words:
                words.append(w)
        out.append({"key": key, "name": name[:30] or A.default_name(key), "words": words[:15]})
    return out[:MAX_AREAS]


def read_paste() -> list[dict]:
    """Reads pasted lines until the JSON is complete (or a line that says done)."""
    say("Paste Claude's answer here. It stops by itself once the JSON is complete")
    say("(or type done on its own line).")
    buf = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().lower() == "done":
            break
        buf.append(line)
        obj = find_json("\n".join(buf))
        if obj is not None and clean_areas(obj):
            break
    return clean_areas(find_json("\n".join(buf)))


def type_areas() -> list[dict]:
    say("Type one area at a time. Press Enter on an empty name when you are done.")
    out = []
    while len(out) < MAX_AREAS:
        name = ask(f"Area {len(out) + 1} name (like Work, School, Health)")
        if not name:
            break
        key = slug(ask("  Short key, one word", slug(name)))
        if not key or key in [a["key"] for a in out]:
            say("  That key is empty or taken, try again.")
            continue
        words = ask("  Keywords, comma separated (like client, deck, report)")
        out.append({"key": key, "name": name,
                    "words": [w.strip().lower() for w in words.split(",") if w.strip()]})
    return out


def show(areas: list[dict]):
    for i, a in enumerate(areas, 1):
        say(f"  {i}. {a['name']} ({a['key']})  {', '.join(a['words']) or 'no keywords'}")


def edit_areas(areas: list[dict]) -> list[dict]:
    """Let them fix the list. Plain commands, Enter keeps it."""
    while True:
        say()
        show(areas)
        say("Enter keeps these. Or type:  n 2 = rename 2,  w 2 = new keywords for 2,"
            "  d 2 = drop 2,  a = add one")
        c = ask(">").strip().lower()
        if not c:
            if len(areas) >= MIN_AREAS:
                return areas
            say("You need at least one area.")
            continue
        m = re.match(r"([nwd])\s*(\d+)$", c)
        if c == "a":
            areas += type_areas()[:MAX_AREAS - len(areas)]
        elif m and 1 <= int(m.group(2)) <= len(areas):
            i = int(m.group(2)) - 1
            if m.group(1) == "d":
                areas.pop(i)
            elif m.group(1) == "n":
                areas[i]["name"] = ask("New name", areas[i]["name"])
            else:
                w = ask("Keywords, comma separated", ", ".join(areas[i]["words"]))
                areas[i]["words"] = [x.strip().lower() for x in w.split(",") if x.strip()]
        elif c.startswith("`") or len(c) > 12:
            continue                 # the end of a paste (code fence, Claude's last line), skip it
        else:
            say("Did not get that.")


# ---------- config ----------
def build_config(old: dict, notes: Path, areas: list[dict]) -> dict:
    """New capture config. Keeps every other setting and the colours, letters and
    sections of areas that stay (so a rerun changes only what you changed)."""
    cfg = dict(old)
    cfg["brain_dir"] = str(notes).replace("\\", "/")
    cfg.setdefault("hotkey", "alt+space")
    cfg.setdefault("files", {"tasks": "Tasks.md", "reminders": "Reminders.md", "daily_dir": "Daily"})
    cfg.setdefault("search_skip", ["Archive", ".obsidian"])
    old_areas = old.get("areas") if isinstance(old.get("areas"), dict) else {}
    used = {str(v.get("color")).upper() for k, v in old_areas.items()
            if isinstance(v, dict) and v.get("color") and k in {a["key"] for a in areas}}
    free = [c for c in A.PALETTE if c.upper() not in used]
    new = {}
    for a in areas:
        prev = old_areas.get(a["key"]) if isinstance(old_areas.get(a["key"]), dict) else {}
        spec = dict(prev)
        spec["name"] = a["name"]
        spec["words"] = a["words"]
        spec.setdefault("section", f"## {a['name']}")
        if not spec.get("color"):
            spec["color"] = free.pop(0) if free else A.PALETTE[len(new) % len(A.PALETTE)]
        new[a["key"]] = spec
    cfg["areas"] = new
    keys = list(new)
    if cfg.get("area_order"):
        cfg["area_order"] = [k for k in cfg["area_order"] if k in new] + \
                            [k for k in keys if k not in cfg["area_order"]]
    if cfg.get("title_rules"):
        cfg["title_rules"] = [r for r in cfg["title_rules"]
                              if isinstance(r, list) and len(r) == 2 and r[1] in new]
    if cfg.get("default_area") not in new:
        cfg["default_area"] = "life" if "life" in new else keys[0]
    cfg.setdefault("source_tag", "via notch")
    cfg.setdefault("log_suffix", "")
    return cfg


def make_starter(notes: Path, cfg: dict):
    """Starter notes folder. Only makes what is missing, never overwrites."""
    files = cfg.get("files") or {}
    notes.mkdir(parents=True, exist_ok=True)
    (notes / files.get("daily_dir", "Daily")).mkdir(exist_ok=True)
    t = notes / files.get("tasks", "Tasks.md")
    if not t.exists():
        t.write_text("# Tasks\n\nOne task per line, like  - [ ] send the report (work, due Fri Dec 12)\n\n",
                     encoding="utf-8")
    r = notes / files.get("reminders", "Reminders.md")
    if not r.exists():
        r.write_text("# Reminders\n\nOne per line, like  - [ ] 2026-12-12 | call the dentist | health\n\n",
                     encoding="utf-8")


def ensure_headings(tasks: Path, sections: list[str]) -> list[str]:
    """Adds a "## Area" heading for every area that has none yet, at the end.
    Returns the headings it added. Existing lines are never changed."""
    text = tasks.read_text(encoding="utf-8") if tasks.exists() else "# Tasks\n"
    have = {ln.strip().lower() for ln in text.splitlines()}
    missing = []
    for s in sections:
        if s.strip().lower() not in have and s not in missing:
            missing.append(s)
    if missing:
        add = ("" if text.endswith("\n") else "\n") + "".join(f"\n{s}\n" for s in missing)
        if tasks.exists():
            backup(tasks)
        tasks.parent.mkdir(parents=True, exist_ok=True)
        with open(tasks, "a", encoding="utf-8") as fh:
            if not tasks.stat().st_size:
                fh.write(text)
            fh.write(add)
    return missing


# ---------- Claude Code hooks ----------
def claude_settings() -> Path:
    env = (os.environ.get("CLAUDE_CONFIG_DIR") or "").split(",")[0].strip()
    base = Path(os.path.expanduser(env)) if env else Path.home() / ".claude"
    return base / "settings.json"


def hook_command(arg: str, python: str | None = None) -> str:
    py = python or str(Path(sys.executable).with_name("python.exe"))
    return f'"{py}" -I "{HOOK.as_posix()}" {arg}'


def merge_hooks(settings: dict, python: str | None = None) -> tuple[dict, list[str]]:
    """Adds the notch hooks next to whatever is there. An event that already
    calls notch_hook.py is left alone. Returns (settings, events added)."""
    s = dict(settings)
    hooks = s.setdefault("hooks", {})
    added = []
    for event, matcher, arg, timeout in HOOK_EVENTS:
        groups = hooks.setdefault(event, [])
        has = any("notch_hook.py" in (h.get("command") or "")
                  for g in groups if isinstance(g, dict) for h in g.get("hooks", []) if isinstance(h, dict))
        if has:
            continue
        g = {"hooks": [{"type": "command", "command": hook_command(arg, python), "timeout": timeout}]}
        if matcher:
            g = {"matcher": matcher, **g}
        groups.append(g)
        added.append(event)
    if not s.get("statusLine"):       # never replaces a status line you already have
        s["statusLine"] = {"type": "command", "command": hook_command("statusline", python)}
        added.append("statusLine")
    return s, added


def add_hooks():
    p = claude_settings()
    try:
        cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        say(f"Could not read {p}, it is not valid JSON. Left it alone.")
        return
    new, added = merge_hooks(cur)
    if not added:
        say("The notch hooks are already there.")
        return
    b = backup(p)
    write_json(p, new)
    say(f"Added {len(added)} hooks to {p}" + (f" (old copy {b.name})" if b else ""))
    say("Restart any open Claude Code chats so they pick them up.")


# ---------- weather and startup ----------
def find_city(name):
    url = "https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=" + urllib.parse.quote(name)
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            res = (json.loads(r.read().decode("utf-8")).get("results") or [None])[0]
    except Exception:
        return None
    return [res["name"], round(res["latitude"], 4), round(res["longitude"], 4)] if res else None


def set_cities():
    try:
        app = json.loads(APP_CONFIG.read_text(encoding="utf-8")) if APP_CONFIG.exists() else {}
    except Exception:
        app = {}
    cities = []
    for i in (1, 2):
        name = ask(f"Weather city {i} (Enter to skip)")
        if not name:
            continue
        c = find_city(name)
        if c:
            cities.append(c)
            say(f"  Found {c[0]}")
        else:
            say("  Could not find that one, skipped.")
    if cities:
        backup(APP_CONFIG)
        app["cities"] = cities
        write_json(APP_CONFIG, app)


def set_startup():
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    target = ROOT / "run.pyw"
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{STARTUP}');"
          f"$s.TargetPath='{pyw}';$s.Arguments='\"{target}\"';"
          f"$s.WorkingDirectory='{ROOT}';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
    say("The notch now starts with Windows." if STARTUP.exists() else "Could not add the startup shortcut.")


# ---------- the questions ----------
def pick_areas(old: dict) -> list[dict]:
    current = [{"key": a.key, "name": a.name, "words": a.words} for a in A.from_config(old)] if old else []
    if current:
        say("Your areas now:")
        show(current)
        if not yes("Change them?", default=False):
            return current
    say()
    say("Areas are the few parts of your life the notch sorts things into, like Work,")
    say("School, Health. Tasks file under them and the week card shows time per area.")
    say("  a) Ask your Claude to suggest them (recommended)")
    say("  b) Type them in yourself")
    if ask("Pick a or b", "a").lower().startswith("b"):
        return edit_areas(type_areas())
    say()
    say("Copy everything between the lines into Claude (claude.ai, the desktop app or")
    say("Claude Code, wherever you use it), then paste its answer back here.")
    say("-" * 70)
    say(CLAUDE_PROMPT)
    say("-" * 70)
    while True:
        got = read_paste()
        if got:
            say(f"Got {len(got)} areas.")
            return edit_areas(got)
        say("Could not find areas in that. Try pasting again, or type b to enter them by hand.")
        if ask("Paste again or b", "paste").lower().startswith("b"):
            return edit_areas(type_areas())


def main():
    say("Notch setup. Press Enter to take the answer in [brackets].")
    say()
    old = A.load_config(CONFIG) if CONFIG.exists() else {}
    base = old or A.load_config(EXAMPLE)
    if not old:
        base.pop("areas", None)

    # 1. notes folder
    default = old.get("brain_dir") or str(Path.home() / "Notes")
    notes = Path(os.path.expandvars(os.path.expanduser(ask("Where is your notes folder", default))))
    if not (notes / (base.get("files") or {}).get("tasks", "Tasks.md")).exists():
        if yes(f"No Tasks.md there. Make a starter notes folder in {notes}?"):
            make_starter(notes, {"files": base.get("files") or {}})
            say("Made Tasks.md, Reminders.md and a Daily folder.")

    # 2. areas
    areas = pick_areas(old)
    if not areas:
        say("No areas, nothing written. Run this again when you are ready.")
        return 1
    cfg = build_config(base, notes, areas)

    # optional Today card folders, unset hides those rows (Dec 8)
    say()
    say("Two optional folders for the Today card. Press Enter to skip either one.")
    for key, q in (("journal_dir", "A journal folder with one <date>.md per day, for the AM and PM pills"),
                   ("work_dir", "A folder whose newest files show as Recent, like Documents")):
        v = ask(q, cfg.get(key) or "")
        cfg[key] = str(Path(os.path.expandvars(os.path.expanduser(v)))).replace("\\", "/") if v else ""
    b = backup(CONFIG)
    write_json(CONFIG, cfg)
    say(f"Saved {CONFIG.name}" + (f" (old copy {b.name})" if b else ""))
    tasks = notes / cfg["files"].get("tasks", "Tasks.md")
    added = ensure_headings(tasks, [s["section"] for s in cfg["areas"].values()])
    if added:
        say(f"Added {', '.join(h.lstrip('# ') for h in added)} to {tasks.name}.")

    # 3. hooks
    say()
    say("Do you use Claude Code (in a terminal, VS Code or the Claude desktop app's Code tab)?")
    if yes(f"Add the notch hooks to {claude_settings()} for live terminal status?", default=False):
        add_hooks()

    # 4. weather and startup
    say()
    if yes("Set your weather cities?", default=not old):
        set_cities()
    if not STARTUP.exists() and yes("Start the notch with Windows?", default=False):
        set_startup()
    say()
    say("All set. If the notch is running, quit it from the tray icon and start it again")
    say("so it picks up your areas:  .venv\\Scripts\\pythonw.exe run.pyw")
    say("Run  python scripts\\setup.py  again any time to change them.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped, nothing more was changed.")
        sys.exit(1)
