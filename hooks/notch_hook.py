"""Claude Code hook for the notch. Writes one small file per terminal so the
notch can show working, done or needs you, plus the session limit %.

Called as:  python -I notch_hook.py <event>
Events: start, prompt, tool, needs, stop, end, statusline, ask
ask = PermissionRequest. Waits for Allow or Deny from the notch. Falls through
to the normal VS Code prompt if the notch is not running, Marcus picks
"VS Code", or 9 minutes pass. One ask file and one answer file per chat,
overwritten each time, never removed.
Never blocks Claude Code: any error is swallowed and it exits 0 fast."""
import json
import os
import re
import sys
import time
from pathlib import Path

DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
TERMS = DIR / "terminals"
ASKS, ANSWERS = DIR / "asks", DIR / "answers"
SKIP_ASK = {"AskUserQuestion", "ExitPlanMode"}   # questions stay in VS Code
WAIT = 540            # seconds, under the 600 s hook timeout
AREAS = ["Pega", "RCIG", "Career", "CFA", "Courses", "Events", "Life", "AI"]


def read_input():
    try:
        return json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except Exception:
        return {}


def find_area(text):
    m = re.match(r"\s*/start\s+(\w+)", text or "", re.I)
    if m:
        return m.group(1).capitalize() if m.group(1).upper() not in ("RCIG", "CFA", "AI") else m.group(1).upper()
    for a in AREAS:
        if re.search(r"\b" + re.escape(a) + r"\b", text or "", re.I):
            return a
    return None


INJECTED = r"browser_instruction|system-reminder|ide_selection|ide_opened_file|command-\w+|local-command-\w+"


def short(text, n=90):
    # drop blocks the app injects before his words (Chrome rules, IDE selection)
    t = re.sub(r"<(" + INJECTED + r")\b[^>]*>.*?</\1>", " ", text or "", flags=re.S)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"<[^>]+>", "", t).strip()
    t = re.sub(r"^/start\s+\w+[\s,.:-]*", "", t, flags=re.I).strip()
    return t[:n]


def detail(tool, inp):
    inp = inp or {}
    if tool in ("Bash", "PowerShell"):
        return inp.get("command", "")
    for k in ("file_path", "notebook_path", "url", "path", "pattern", "query"):
        if inp.get(k):
            v = str(inp[k])
            return f"{tool} {Path(v).name if k.endswith('path') else v}"
    return tool.replace("mcp__", "").replace("__", " ")


def chat_title(path):
    """The chat title VS Code shows. Claude writes it into the chat history as
    ai-title lines (custom-title when renamed). Reads only the end of the file."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 400_000))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return None
    ai = None
    for line in reversed(lines):
        if '"custom-title"' in line or '"ai-title"' in line:
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("type") == "custom-title" and d.get("customTitle"):
                return d["customTitle"]
            if d.get("type") == "ai-title" and d.get("aiTitle") and ai is None:
                ai = d["aiTitle"]
    return ai


def save(f, cur):
    cur["t"] = time.time()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur), "utf-8")
    os.replace(tmp, f)


def ask(data, f, cur):
    tool = data.get("tool_name", "")
    if tool in SKIP_ASK:
        return
    try:
        if time.time() - float((DIR / "notch.alive").read_text()) > 15:
            return                                   # notch not running
    except Exception:
        return
    ASKS.mkdir(parents=True, exist_ok=True)
    ANSWERS.mkdir(parents=True, exist_ok=True)
    sid = data.get("session_id", "x")
    rid = f"{sid}-{int(time.time() * 1000)}"
    what = short(detail(tool, data.get("tool_input")), 160)
    ask_f, ans_f = ASKS / f"{sid}.json", ANSWERS / f"{sid}.json"
    info = {"id": rid, "sid": sid, "area": cur.get("title") or cur.get("area") or "Claude", "task": cur.get("task", ""),
            "tool": tool, "detail": what, "t": time.time(), "open": True}
    ask_f.write_text(json.dumps(info), "utf-8")
    cur["status"], cur["why"] = "needs", what
    save(f, cur)
    choice = None
    end = time.time() + WAIT
    try:
        while time.time() < end:
            try:
                a = json.loads(ans_f.read_text("utf-8"))
                if a.get("id") == rid:
                    choice = a.get("choice")
                    break
            except Exception:
                pass
            time.sleep(0.2)
    finally:
        info["open"] = False
        ask_f.write_text(json.dumps(info), "utf-8")
    if choice in ("allow", "deny"):
        cur["status"] = "working"
        save(f, cur)
        dec = {"behavior": choice}
        if choice == "deny":
            dec["message"] = "Marcus said no from the notch."
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PermissionRequest", "decision": dec}}))


def main():
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    data = read_input()
    TERMS.mkdir(parents=True, exist_ok=True)

    if event == "statusline":
        five = ((data.get("rate_limits") or {}).get("five_hour") or {}).get("used_percentage")
        if five is not None:
            (DIR / "session.json").write_text(json.dumps({"pct": five, "t": time.time()}), "utf-8")
            sys.stdout.write(f"Session {round(five)}%")
        return

    sid = data.get("session_id") or "unknown"
    f = TERMS / f"{sid}.json"
    if event == "end":
        if f.exists():
            f.unlink()
        return

    try:
        cur = json.loads(f.read_text("utf-8"))
    except Exception:
        cur = {"area": None, "task": "", "status": "idle"}
    cur["cwd"] = data.get("cwd", cur.get("cwd", ""))

    if data.get("transcript_path") and event in ("prompt", "stop", "needs", "ask"):
        t = chat_title(data["transcript_path"])
        if t:
            cur["title"] = t
    if event == "ask":
        ask(data, f, cur)
        return
    if event == "start":
        cur["status"] = "idle"
    elif event == "prompt":
        prompt = data.get("prompt", "")
        if cur.get("area_auto") or not cur.get("area"):
            found = find_area(prompt)
            if found:
                cur["area"], cur["area_auto"] = found, False
        old = cur.get("task", "")
        if old.startswith("# Claude in Chrome") or old.startswith("<"):
            cur["task"] = ""                     # label from before the Dec 4 fix
        if len(short(prompt)) >= 12 and not cur.get("task"):
            cur["task"] = short(prompt)
        cur["status"] = "working"
    elif event == "tool":
        if cur.get("status") == "needs":
            cur["status"] = "working"
        else:
            return  # nothing changed, skip the write
    elif event == "needs":
        cur["status"] = "needs"
        cur["why"] = short(data.get("message", ""), 60)
    elif event == "stop":
        cur["status"] = "done"

    if not cur.get("area"):
        name = Path(cur.get("cwd") or ".").name
        cur["area"] = (name[:1].upper() + name[1:]) if name else "Claude"
        cur["area_auto"] = True
    cur["t"] = time.time()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur), "utf-8")
    os.replace(tmp, f)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
