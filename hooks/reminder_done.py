"""Close one reminder or task from a chat, the same as Done on the notch (Dec 8).

The Start button on an opened reminder puts this line in the chat's prompt.
The chat runs it once you show proof that the thing is done.

    python -I "<projects>/notch/hooks/reminder_done.py" "Ask Claude support to move"

The words are matched against open lines in your reminders and tasks files
(brain_dir and files in capture_config.json). Exactly one line must match.
That line is ticked, one line only, every other byte stays. A reminder dated
today or earlier is also hidden from today's card, because the card keeps
today's reminders even when ticked. The notch picks it up on its next read,
within 2 minutes. Standard library only, any Python works.
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIDDEN = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "reminders_hidden.json"
REM_RE = re.compile(r"^- \[( |x|X)\] (\d{4}-\d{2}-\d{2}) \|")


def config():
    p = os.environ.get("NOTCH_CAPTURE_CONFIG") or ROOT / "capture_config.json"
    try:
        return json.loads(Path(p).read_text("utf-8"))
    except Exception:
        return {}


def files(cfg):
    d = cfg.get("brain_dir")
    brain = Path(os.path.expandvars(os.path.expanduser(d))) if d else Path(os.environ.get("BRAIN_DIR", Path.home() / "Brain"))
    names = cfg.get("files") or {}
    return [brain / (names.get("reminders") or "Reminders.md"), brain / (names.get("tasks") or "Tasks.md")]


def norm(s):
    return " ".join(s.replace('"', "").lower().split())


def find(words, paths):
    """[(path, line)] for every line that holds the words. Open lines, plus
    reminders dated today or earlier that the recap already ticked."""
    key, today, hits = norm(words), date.today().isoformat(), []
    for p in paths:
        try:
            text = p.read_text("utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            m = REM_RE.match(line)
            is_open = line.startswith("- [ ] ")
            if not (is_open or (m and m.group(2) <= today)):
                continue
            if key and key in norm(line):
                hits.append((p, line))
    return hits


def swap(path, old, new):
    text = path.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    lines[lines.index(old)] = new
    tmp = path.with_suffix(path.suffix + ".notch-tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    os.replace(tmp, path)


def hide(line):
    try:
        h = json.loads(HIDDEN.read_text("utf-8"))
    except Exception:
        h = {}
    today = date.today().isoformat()
    h = {k: v for k, v in h.items() if v >= today}
    h[line] = today
    HIDDEN.parent.mkdir(parents=True, exist_ok=True)
    HIDDEN.write_text(json.dumps(h), "utf-8")


def main(argv):
    if len(argv) < 2 or not argv[1].strip():
        print("Give the reminder's words, in quotes.")
        return 2
    hits = find(argv[1], files(config()))
    if not hits:
        print("No open line matches. It may be done already, check the Brain file.")
        return 1
    if len(hits) > 1:
        print("More than one line matches, use more words.")
        for _, line in hits:
            print("  " + line[:140])
        return 1
    path, line = hits[0]
    new = line.replace("- [ ]", "- [x]", 1) if line.startswith("- [ ] ") else line
    if new != line:
        swap(path, line, new)
    m = REM_RE.match(new)
    if m and m.group(2) <= date.today().isoformat():
        hide(new)
    print(f"Closed in {path.name}, the notch drops it within 2 minutes.")
    print("  " + new[:140])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
