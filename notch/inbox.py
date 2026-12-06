"""Inbox swipe (Dec 5). Gmail inbox one email at a time inside the notch card.

Left archives, Right keeps for later, T makes a reply task in the Brain and
archives, Enter opens the thread in Gmail, Z undoes the last move.

IMAP with the app password in .env (same as mail.py). Archive in Gmail means
taking the \\Inbox label off, so every move can be put back with Z.
All network work runs on one worker thread so the card never stalls.
"""
from __future__ import annotations

import email
import email.utils
import html
import imaplib
import logging
import queue
import re
import threading
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from .mail import decode, env, thread_url

log = logging.getLogger("notch")
FETCH = 60            # newest emails loaded per open


def plain_text(msg) -> str:
    """First readable text of an email, whitespace squashed."""
    part = None
    if msg.is_multipart():
        for p in msg.walk():
            if p.get_content_type() == "text/plain" and not p.get_filename():
                part = p
                break
        if part is None:
            for p in msg.walk():
                if p.get_content_type() == "text/html":
                    part = p
                    break
    else:
        part = msg
    if part is None:
        return ""
    try:
        raw = part.get_payload(decode=True) or b""
        text = raw.decode(part.get_content_charset() or "utf-8", "replace")
    except Exception:
        return ""
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"(?m)^>.*$", " ", text)                 # quoted replies
    text = re.split(r"\nOn .{5,80}wrote:", text)[0]
    return re.sub(r"\s+", " ", text).strip()[:400]


class Inbox(QObject):
    changed = Signal()          # list or status changed, redraw

    def __init__(self):
        super().__init__()
        self.items: list[dict] = []
        self.i = 0                    # current email
        self.status = ""              # Loading, Offline, error text
        self.loading = False
        self.done_count = 0           # archived this session
        self.undo_stack: list[tuple] = []
        self.last_dir = 1             # slide direction for the card, 1 archive, -1 keep or undo
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    @property
    def ready(self):
        e = env()
        return bool(e.get("GMAIL_USER") and e.get("GMAIL_APP_PASSWORD"))

    def current(self) -> dict | None:
        return self.items[self.i] if 0 <= self.i < len(self.items) else None

    def left(self) -> int:
        return max(0, len(self.items) - self.i)

    # ---------- commands from the card ----------
    def load(self):
        if not self.ready:
            self.status = "Gmail is not set up in the notch .env"
            self.changed.emit()
            return
        self.loading, self.status = True, "Loading your inbox"
        self.items, self.i, self.done_count = [], 0, 0
        self.changed.emit()
        self.q.put(("load", None))

    def archive(self) -> dict | None:
        it = self.current()
        if not it:
            return None
        self.q.put(("archive", it))
        self.undo_stack.append(("archive", it, self.i))
        self.done_count += 1
        self.i += 1
        self.changed.emit()
        return it

    def keep(self):
        it = self.current()
        if it:
            self.undo_stack.append(("keep", it, self.i))
            self.i += 1
            self.changed.emit()

    def undo(self) -> tuple | None:
        if not self.undo_stack:
            return None
        act = self.undo_stack.pop()
        kind, it, at = act[0], act[1], act[2]
        if kind in ("archive", "task"):
            self.q.put(("unarchive", it))
            self.done_count = max(0, self.done_count - 1)
        self.i = at
        self.changed.emit()
        return act

    # ---------- network, one thread ----------
    def _conn(self):
        e = env()
        m = imaplib.IMAP4_SSL("imap.gmail.com")
        m.login(e["GMAIL_USER"], e["GMAIL_APP_PASSWORD"].replace(" ", ""))
        return m, e["GMAIL_USER"]

    def _worker(self):
        while True:
            cmd, it = self.q.get()
            try:
                if cmd == "load":
                    self._load()
                elif cmd == "archive":
                    self._label(it, add=False)
                elif cmd == "unarchive":
                    self._label(it, add=True)
            except Exception as ex:
                log.warning("inbox %s: %s", cmd, ex)
                self.status = "Gmail did not answer, try again"
                self.loading = False
                self.changed.emit()

    def _load(self):
        m, user = self._conn()
        try:
            m.select("INBOX", readonly=True)
            _, data = m.uid("search", None, "ALL")
            uids = (data[0].split() if data and data[0] else [])[-FETCH:]
            items = []
            for uid in reversed(uids):              # newest first
                _, msg = m.uid("fetch", uid, "(X-GM-MSGID X-GM-THRID FLAGS BODY.PEEK[]<0.24000>)")
                if not msg or not isinstance(msg[0], tuple):
                    continue
                head, body = msg[0][0], msg[0][1]
                h = email.message_from_bytes(body)
                name, addr = email.utils.parseaddr(decode(h.get("From")))
                gid = re.search(rb"X-GM-MSGID (\d+)", head)
                try:
                    when = email.utils.parsedate_to_datetime(h.get("Date")).astimezone()
                except Exception:
                    when = None
                items.append({
                    "uid": uid.decode(), "gid": gid.group(1).decode() if gid else "",
                    "who": name or addr, "addr": addr, "subject": decode(h.get("Subject")) or "(no subject)",
                    "snippet": plain_text(h), "when": when, "unread": b"\\Seen" not in head,
                    "url": thread_url(user, head),
                })
            self.items, self.i = items, 0
            self.status = "" if items else "Inbox zero"
        finally:
            self.loading = False
            try:
                m.logout()
            except Exception:
                pass
            self.changed.emit()

    def _label(self, it, add: bool):
        """Take the \\Inbox label off (archive) or put it back (undo), by Gmail id."""
        m, _ = self._conn()
        try:
            m.select('"[Gmail]/All Mail"')
            _, data = m.uid("search", None, f"X-GM-MSGID {it['gid']}")
            uids = data[0].split() if data and data[0] else []
            for u in uids:
                m.uid("store", u, "+X-GM-LABELS" if add else "-X-GM-LABELS", "(\\Inbox)")
                if not add:
                    m.uid("store", u, "+FLAGS", "(\\Seen)")
            log.info("inbox %s %s", "back" if add else "archived", it["subject"][:40])
        finally:
            try:
                m.logout()
            except Exception:
                pass


def when_text(d: datetime | None) -> str:
    if not d:
        return ""
    now = datetime.now().astimezone()
    if d.date() == now.date():
        return d.strftime("%I:%M %p").lstrip("0").lower()
    if (now.date() - d.date()).days < 7:
        return d.strftime("%a")
    return f"{d:%b} {d.day}"
