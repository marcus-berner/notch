"""Reply alert (Dec 5). Watches Gmail for a reply from anyone in the "Waiting on
others" list in 01 Brain/Now.md, and lights the notch up blue when one lands.

Gmail over IMAP with an app password, kept in Projects/notch/.env as
GMAIL_USER and GMAIL_APP_PASSWORD (never in the Brain). Read only, it never
marks mail read. Looks in All Mail so UofT mail that is auto marked read still
counts. Off until the two lines are in .env."""
import email
import email.header
import email.utils
import imaplib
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
ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
SEEN = DIR / "mail_seen.json"
NOW = (area_cfg.notes_dir() or Path(os.environ.get("BRAIN_DIR", Path.home() / "Brain"))) / "Now.md"   # brain_dir from capture_config.json (Dec 8)
EVERY = 300          # backup check, IDLE does the fast path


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


def waiting_names():
    """Names from the Waiting on others section, like "the client", "jordan",
    "sam lee". The part before the first comma, brackets and titles dropped."""
    names = []
    try:
        text = NOW.read_text("utf-8")
    except Exception:
        return names
    part = text.split("## Waiting on others", 1)
    if len(part) < 2:
        return names
    for line in part[1].split("\n## ", 1)[0].splitlines():
        if not line.startswith("- "):
            continue
        who = re.split(r"[(,.]", line[2:], 1)[0]
        for one in re.split(r"\s+and\s+", who):
            one = re.sub(r"^(prof|dr|mr|ms)\.?\s+", "", one.strip(), flags=re.I).strip().lower()
            if len(one) >= 3 and len(one.split()) <= 3 and one not in names:
                names.append(one)
    return names


def matches(name, low_name, low_addr):
    """Whole word match on the sender name, or the name joined up in the address."""
    return bool(re.search(r"\b" + re.escape(name) + r"\b", low_name)) or (
        len(name) >= 4 and name.replace(" ", "") in low_addr)


def thread_url(user, head):
    """Gmail's own link to the thread, the same one its web app uses, so a click
    lands on the email ready to reply. authuser picks the right Google account."""
    import urllib.parse
    t = re.search(rb"X-GM-THRID (\d+)", head or b"")
    if not t:
        return ""
    return ("https://mail.google.com/mail/?authuser=" + urllib.parse.quote(user)
            + "#all/thread-f:" + t.group(1).decode())


def decode(h):
    try:
        return str(email.header.make_header(email.header.decode_header(h or "")))
    except Exception:
        return h or ""


LATER_TAG = re.compile(r"\[L-([0-9a-f]{8})\]")


def reply_text(m, uid):
    """The new words of a reply, the quoted email below them cut off."""
    try:
        _, msg = m.uid("fetch", uid, "(BODY.PEEK[])")
        e = email.message_from_bytes(msg[0][1])
        body = ""
        for part in e.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                break
        if not body:
            for part in e.walk():
                if part.get_content_type() == "text/html":
                    html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                    html = re.split(r'(?i)<div class="gmail_quote|<blockquote|<hr|id="divRplyFwdMsg"|id="appendonsend"', html)[0]
                    body = re.sub(r"<br\s*/?>|</p>|</div>", "\n", html, flags=re.I)
                    body = re.sub(r"<[^>]+>", "", body)
                    break
        keep = []
        for line in body.splitlines():
            s = line.strip()
            if (s.startswith(">") or re.match(r"^On .+ wrote:$", s) or s.startswith("-----Original")
                    or s.startswith("________________") or re.match(r"^From: ", s)):
                break
            keep.append(line)
        return "\n".join(keep).strip()[:4000]
    except Exception as ex:
        log.warning("later reply body: %s", ex)
        return ""


class Mail(QObject):
    changed = Signal(list)     # alerts, newest first, dicts who, subject, msgid
    later_reply = Signal(dict)  # his reply on a Send later email, id, msgid, text (Dec 6)

    def __init__(self):
        super().__init__()
        self.alerts = []
        self.later_replies = []
        try:
            self.seen = set(json.loads(SEEN.read_text("utf-8")))
        except Exception:
            self.seen = None          # first run, everything there now counts as seen
        self.lock = threading.Lock()
        self.poke = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()
        threading.Thread(target=self._idle, daemon=True).start()

    @property
    def ready(self):
        e = env()
        return bool(e.get("GMAIL_USER") and e.get("GMAIL_APP_PASSWORD"))

    def _loop(self):
        """Checks when IDLE says new mail landed, and every EVERY seconds as a backup."""
        while True:
            if self.ready:
                try:
                    with self.lock:
                        self.check()
                except Exception as e:
                    log.warning("mail: %s", e)
            self.poke.wait(EVERY)
            self.poke.clear()

    def _idle(self):
        """Gmail push (IMAP IDLE). Holds one connection open and pokes the check
        loop the second a new mail lands, so alerts come in seconds, not minutes."""
        import select
        while True:
            if not self.ready:
                time.sleep(30)
                continue
            m = None
            try:
                e = env()
                m = imaplib.IMAP4_SSL("imap.gmail.com")
                m.login(e["GMAIL_USER"], e["GMAIL_APP_PASSWORD"].replace(" ", ""))
                m.select('"[Gmail]/All Mail"', readonly=True)
                while True:
                    tag = m._new_tag()
                    m.send(tag + b" IDLE\r\n")
                    if not m.readline().startswith(b"+"):
                        raise OSError("idle refused")
                    got, end = False, time.time() + 540   # Gmail drops IDLE near 10 min
                    while not got and time.time() < end:
                        if m.sock.pending() or select.select([m.sock], [], [], end - time.time())[0]:
                            line = m.readline()
                            if not line:
                                raise OSError("idle closed")
                            got = b"EXISTS" in line
                    m.send(b"DONE\r\n")
                    while not m.readline().startswith(tag):
                        pass
                    if got:
                        self.poke.set()
            except Exception as ex:
                log.warning("mail idle: %s", ex)
                time.sleep(30)
            finally:
                try:
                    m and m.logout()
                except Exception:
                    pass

    def check(self):
        e = env()
        me = e["GMAIL_USER"].lower()
        names = waiting_names()
        m = imaplib.IMAP4_SSL("imap.gmail.com")
        try:
            m.login(e["GMAIL_USER"], e["GMAIL_APP_PASSWORD"].replace(" ", ""))
            m.select('"[Gmail]/All Mail"', readonly=True)
            since = (date.today() - timedelta(days=1)).strftime("%d-%b-%Y")
            _, data = m.uid("search", None, f"SINCE {since}")
            uids = data[0].split() if data and data[0] else []
            first = self.seen is None
            seen = self.seen or set()
            new = []
            for uid in uids[-80:]:
                if uid.decode() in seen:
                    continue
                _, msg = m.uid("fetch", uid, "(X-GM-THRID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID)])")
                seen.add(uid.decode())
                if first or not msg or not msg[0]:
                    continue
                h = email.message_from_bytes(msg[0][1])
                name, addr = email.utils.parseaddr(decode(h.get("From")))
                low_name, low_addr = name.lower(), addr.lower()
                if low_addr == me:
                    subj = decode(h.get("Subject"))
                    later = LATER_TAG.search(subj)
                    mid = (h.get("Message-ID") or "").strip()
                    if later and subj.lower().startswith("re:") and not mid.endswith("@notch.local>"):
                        # his own reply on a Send later email runs that chat again (Dec 6).
                        # Only his own address gets here, the runner's mails are skipped
                        self.later_replies.append({"id": later.group(1), "msgid": mid,
                                                   "text": reply_text(m, uid)})
                        continue
                    # a mail to yourself titled "notch test..." tests the alert
                    hit = subj.lower().startswith("notch test")
                else:
                    hit = next((n for n in names if matches(n, low_name, low_addr)), None)
                if hit:
                    new.append({"who": name or addr, "subject": decode(h.get("Subject")),
                                "msgid": (h.get("Message-ID") or "").strip("<> "), "t": time.time(),
                                "url": thread_url(e["GMAIL_USER"], msg[0][0])})
            self.seen = seen
            DIR.mkdir(parents=True, exist_ok=True)
            SEEN.write_text(json.dumps(sorted(seen)[-2000:]), "utf-8")
        finally:
            try:
                m.logout()
            except Exception:
                pass
        while self.later_replies:
            self.later_reply.emit(self.later_replies.pop(0))
        if new:
            log.info("reply alert %d", len(new))
            self.alerts = new[::-1] + self.alerts
            self.changed.emit(list(self.alerts))

    def dismiss(self, msgid=None):
        self.alerts = [a for a in self.alerts if msgid and a["msgid"] != msgid]
        self.changed.emit(list(self.alerts))
