"""Runs one Send later job (Dec 6). Started by the notch as its own process.

    later_run.py <job id>                    the first run, at the picked time
    later_run.py <job id> --reply <file>     Marcus answered the result email

Waits while the chat is busy (checks every minute), then runs Claude in the
Marcus folder the same way the morning recap does (claude.exe -p, acceptEdits,
an allowed tools list). New chats run on Opus, an existing chat keeps its
model. Emails Marcus the result from his own Gmail to himself, so he can reply.

Sending rule (how-i-work.md). Nothing goes to anyone but Marcus. The first run
has no send tools. Only a reply run, started by his own reply from his own
Gmail address on that thread, gets the Gmail send tools, and only for what
his reply asks. The block_deletes hook in the Marcus folder still applies.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import smtplib
import subprocess
import sys
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from notch import later as L          # noqa: E402

# lower case c, the same folder name VS Code uses, so --resume finds its chats
def _notes_dir() -> str:
    """Folder the job runs in. NOTES_DIR env, else notes_dir in capture_config.json, else Marcus's folder."""
    if os.environ.get("NOTES_DIR"):
        return os.environ["NOTES_DIR"]
    cfg = {}
    try:
        cfg = json.loads((ROOT / "capture_config.json").read_text(encoding="utf-8"))
        if cfg.get("notes_dir"):
            return os.path.expandvars(os.path.expanduser(cfg["notes_dir"]))
    except (OSError, ValueError):
        pass
    mine = r"c:\Users\user\Marcus"
    if not os.path.isdir(mine) and cfg.get("brain_dir"):    # anyone else, their notes folder (Dec 8)
        return os.path.expandvars(os.path.expanduser(cfg["brain_dir"]))
    return mine


MARCUS = _notes_dir()
CLAUDE = Path(os.environ["USERPROFILE"]) / ".local" / "bin" / "claude.exe"
if not CLAUDE.exists():                     # npm installs put claude on PATH instead
    CLAUDE = Path(shutil.which("claude") or CLAUDE)
OPUS = os.environ.get("NOTCH_LATER_MODEL", "claude-opus-5-5")   # env only for tests
LOGS = L.JOBS / "logs"
TIMEOUT = 2 * 3600

READ_TOOLS = ("Read,Edit,Write,Glob,Grep,Bash,PowerShell,WebSearch,WebFetch,"
              "mcp__claude_ai_Gmail__search_threads,mcp__claude_ai_Gmail__get_thread,"
              "mcp__claude_ai_Gmail__get_message,mcp__claude_ai_Gmail__list_drafts,"
              "mcp__claude_ai_Gmail__create_draft,mcp__claude_ai_Gmail__update_draft,"
              "mcp__claude_ai_Granola__get_meetings,mcp__claude_ai_Granola__search_meetings,"
              "mcp__claude_ai_Google_Drive__search_files,mcp__claude_ai_Google_Drive__read_file_content,"
              "mcp__claude_ai_Google_Docs__read_doc")
SEND_TOOLS = ("mcp__claude_ai_Gmail__send_message,mcp__claude_ai_Gmail__reply,"
              "mcp__claude_ai_Gmail__forward")

FIRST = """Send later run. Marcus typed this in the notch on {created} and set it to run {when}.

His message:
{text}

Rules for this run.
1. Nobody is watching, so do not ask questions. Make the best call, mark gaps as [TBD] and say what you assumed.
2. Follow CLAUDE.md and the Brain filing rules like any chat in this folder.
3. Never send any email, message or invite to anyone but Marcus. Gmail drafts are fine. If the job needs something sent to someone else, make the draft and say who it goes to. Marcus approves by replying to the result email.
4. End with a short summary for Marcus, plain short lines, the first line is the outcome. It goes to him by email."""

REPLY = """Marcus replied to the Send later result email for this chat. His reply, from his own Gmail address on that thread:

{text}

Do what his reply asks. His reply counts as his explicit ask (how-i-work.md), so if it asks you to send something, send only that, to the people it names. Never delete files. Do not ask questions, nobody is watching. End with a short summary for Marcus, plain short lines, the first line is the outcome."""


def env():
    out = {}
    try:
        for line in (ROOT / ".env").read_text("utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    except Exception:
        pass
    return out


def log(jid, msg):
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / f"{jid}.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def wait_free(job) -> bool:
    """Waits while the chat is working. False when the job got cancelled."""
    marked = False
    while True:
        j = L.load(job["id"]) or {}
        if j.get("status") == "cancelled":
            return False
        if not L.busy(job.get("session") or job.get("chat")):
            return True
        if not marked:
            L.update(job["id"], status="busy")
            log(job["id"], "chat busy, waiting")
            marked = True
        time.sleep(60)


def run_claude(job, prompt, sends: bool):
    cmd = [str(CLAUDE), "-p", "--output-format", "json", "--permission-mode", "acceptEdits",
           "--allowedTools=" + READ_TOOLS + ("," + SEND_TOOLS if sends else "")]
    if not sends:
        cmd.append("--disallowedTools=" + SEND_TOOLS)
    sid = job.get("session")
    if sid:
        cmd += ["--resume", sid]           # an existing chat keeps its own model
    else:
        cmd += ["--model", OPUS]           # new chats on Opus (Marcus Dec 6)
    log(job["id"], "run " + ("resume " + sid if sid else "new chat") + (" with send tools" if sends else ""))
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=MARCUS, timeout=TIMEOUT, creationflags=L.NO_WINDOW)
    raw = (p.stdout or "").strip()
    with open(LOGS / f"{job['id']}.log", "a", encoding="utf-8") as f:
        f.write(raw[-20000:] + "\n" + (p.stderr or "")[-4000:] + f"\nexit {p.returncode}\n")
    try:
        d = json.loads(raw.splitlines()[-1] if raw else "{}")
    except Exception:
        d = {}
    ok = p.returncode == 0 and not d.get("is_error")
    text = d.get("result") or (p.stderr or raw or "No output").strip()[-1500:]
    return ok, text.strip(), d.get("session_id") or sid or ""


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _inline(s: str) -> str:
    """Escapes one line, then turns `code`, **bold**, *italic* and [text](url) into HTML."""
    codes = []

    def keep(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"
    s = re.sub(r"`([^`]+)`", keep, s)
    s = _esc(s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: '<span style="font-family:Consolas,monospace">'
                  + _esc(codes[int(m.group(1))]) + "</span>", s)


def md_to_html(md: str) -> str:
    """Small markdown to simple HTML for the result email (Dec 7). Headings,
    - and 1. lists, ``` blocks, --- lines, paragraphs, plus _inline."""
    out, lst, para, fence = [], "", [], None

    def flush():
        nonlocal lst
        if para:
            out.append("<p style=\"margin:0 0 10px\">" + "<br>".join(para) + "</p>")
            para.clear()
        if lst:
            out.append(f"</{lst}>")
            lst = ""
    for line in md.replace("\r\n", "\n").split("\n"):
        if fence is not None:
            if line.strip().startswith("```"):
                out.append('<pre style="font-family:Consolas,monospace;font-size:10pt;'
                           'background:#f4f4f4;padding:8px">' + _esc("\n".join(fence)) + "</pre>")
                fence = None
            else:
                fence.append(line)
            continue
        t = line.strip()
        if t.startswith("```"):
            flush()
            fence = []
            continue
        if not t:
            flush()
            continue
        m = re.match(r"(#{1,6})\s+(.*)", t)
        if m:
            flush()
            out.append(f"<p style=\"margin:12px 0 6px\"><b>{_inline(m.group(2))}</b></p>")
            continue
        if re.fullmatch(r"[-*_]{3,}", t):
            flush()
            out.append("<hr>")
            continue
        m = re.match(r"(?:[-*+]|(\d+)[.)])\s+(.*)", t)
        if m:
            kind = "ol" if m.group(1) else "ul"
            if para:
                flush()
            if lst != kind:
                if lst:
                    out.append(f"</{lst}>")
                out.append(f'<{kind} style="margin:0 0 10px;padding-left:22px">')
                lst = kind
            out.append(f"<li>{_inline(m.group(2))}</li>")
            continue
        if lst:
            flush()
        para.append(_inline(t))
    if fence is not None:
        out.append("<pre>" + _esc("\n".join(fence)) + "</pre>")
    flush()
    return "\n".join(out)


def md_to_plain(md: str) -> str:
    """Plain text part, markdown marks taken out, bullets kept as dashes."""
    s = re.sub(r"^```.*$", "", md, flags=re.M)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r"\1 (\2)", s)
    s = re.sub(r"^#{1,6}\s+", "", s, flags=re.M)
    return s


def send_mail(job, body, ok, reply_to=""):
    """From Marcus's Gmail to himself, on one thread per job. Sending to
    himself is always fine (how-i-work.md, Dec 6)."""
    e = env()
    user, pw = e.get("GMAIL_USER"), (e.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    if not (user and pw):
        log(job["id"], "no Gmail in .env, email skipped")
        return ""
    msg = EmailMessage()
    subj = f"Later, {job['title']} [L-{job['id']}]"
    msg["Subject"] = ("Re: " + subj) if reply_to else subj
    msg["From"] = msg["To"] = user
    mid = make_msgid(domain="notch.local")
    msg["Message-ID"] = mid
    refs = [r for r in (job.get("mail_ids") or []) if r]
    if reply_to:
        refs.append(reply_to)
    if refs:
        msg["In-Reply-To"] = refs[-1]
        msg["References"] = " ".join(refs)
    chat = f"vscode://anthropic.claude-code/open?session={job.get('session', '')}"
    plain = (f"{'Done' if ok else 'Did not finish'}, {job['title']}\n\n{md_to_plain(body)}\n\n"
             f"Open the chat {chat}\n\nReply to this email to keep going in the same chat. "
             f"Your reply counts as asking, so it can send to others if you say so.\n")
    msg.set_content(plain)
    msg.add_alternative(
        f'<div style="font-family:\'Times New Roman\';font-size:12pt">'
        f"<b>{'Done' if ok else 'Did not finish'}</b>, {_esc(job['title'])}<br><br>{md_to_html(body)}<br>"
        f'<a href="{chat}">Open the chat</a><br><br>'
        f"Reply to this email to keep going in the same chat.</div>", subtype="html")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
            s.login(user, pw)
            s.send_message(msg)
        log(job["id"], "emailed Marcus")
        return mid
    except Exception as ex:
        log(job["id"], f"email failed {ex}")
        return ""


def main():
    jid = sys.argv[1]
    reply_file = sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--reply" else ""
    job = L.load(jid)
    if not job or job.get("status") == "cancelled":
        return
    try:
        if reply_file:
            info = json.loads(Path(reply_file).read_text("utf-8"))
            prompt, sends = REPLY.format(text=info.get("text", "").strip()), True
        else:
            when = L.fmt_when(datetime.fromisoformat(job["when"]))
            prompt = FIRST.format(created=job["created"].replace("T", " "), when=when, text=job["text"])
            sends = False
        if not wait_free(job):
            log(jid, "cancelled while waiting")
            return
        L.update(jid, status="running", started=datetime.now().isoformat(timespec="seconds"))
        ok, text, sid = run_claude(job, prompt, sends)
        job = L.update(jid, status="done" if ok else "failed", result=text[:4000], session=sid,
                       finished=datetime.now().isoformat(timespec="seconds"))
        mid = send_mail(job, text, ok, reply_to=(info.get("msgid", "") if reply_file else ""))
        if mid:
            L.update(jid, mail_ids=(job.get("mail_ids") or []) + [mid])
    except Exception as ex:
        log(jid, f"runner error {ex!r}")
        L.update(jid, status="failed", result=f"Runner error {ex}",
                 finished=datetime.now().isoformat(timespec="seconds"))


if __name__ == "__main__":
    main()
