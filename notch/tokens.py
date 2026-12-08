"""Token counter (Dec 5). Adds up every Claude Code token from the chat logs in
~/.claude/projects (input, output, cache write and cache read, like ccusage),
and what those tokens would cost at API prices.

Claude deletes old chat logs, so the totals live in their own ledger,
%LOCALAPPDATA%/notch/tokens2.json, kept forever (tokens.json was the first
version, totals only). Each run reads only the new bytes of each log. The same
reply can show up more than once (streaming and resumed chats), so each reply
is counted once by message id plus request id.

Run by itself to print the totals:  python -I -m notch.tokens"""
import hashlib
import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path

log = logging.getLogger("notch")
DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
LEDGER = DIR / "tokens2.json"


def claude_dirs():
    """Claude Code's folders. CLAUDE_CONFIG_DIR (one or more, comma separated) moves
    it, else ~/.claude. The terminal, VS Code and the desktop app's Code tab all
    write there. Both are read when the variable is set (Dec 8)."""
    out = []
    for d in (os.environ.get("CLAUDE_CONFIG_DIR") or "").split(","):
        if d.strip():
            out.append(Path(os.path.expandvars(os.path.expanduser(d.strip()))))
    out.append(Path.home() / ".claude")
    seen, uniq = set(), []
    for d in out:
        k = str(d).lower()
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq


LOG_DIRS = [d / "projects" for d in claude_dirs()]
LOGS = LOG_DIRS[-1]          # ~/.claude/projects, kept for old callers

# API list prices per million tokens, input and output (claude-api skill, cached
# Nov 3 2026). Cache write is 1.25x input, cache read 0.05x input on the 5.x
# models (Opus 5.5 $0.20, Sonnet 5.5 $0.10). Unknown models price as Opus.
PRICES = {"fable": (8.0, 40.0), "mythos": (8.0, 40.0), "opus": (4.0, 20.0),
          "sonnet": (2.0, 10.0), "haiku": (0.10, 0.50)}


def price(model, u):
    m = (model or "").lower()
    inp, out = next((v for k, v in PRICES.items() if k in m), PRICES["opus"])
    return (int(u.get("input_tokens") or 0) * inp
            + int(u.get("output_tokens") or 0) * out
            + int(u.get("cache_creation_input_tokens") or 0) * inp * 1.25
            + int(u.get("cache_read_input_tokens") or 0) * inp * 0.05) / 1e6


def _load():
    try:
        return json.loads(LEDGER.read_text("utf-8"))
    except Exception:
        return {"days": {}, "files": {}, "seen": []}


def _save(led):
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(led), "utf-8")
    os.replace(tmp, LEDGER)


def scan():
    """Reads new log lines into the ledger. Returns the ledger.
    days[YYYY-MM-DD] = {"t": tokens, "c": dollars, "o": output tokens}"""
    led = _load()
    seen = set(led.get("seen", []))
    days, files = led.setdefault("days", {}), led.setdefault("files", {})
    changed = False
    files_found = [f for d in LOG_DIRS if d.is_dir() for f in d.rglob("*.jsonl")]
    for f in files_found:
        key = str(f)
        try:
            size = f.stat().st_size
        except OSError:
            continue
        start = files.get(key, 0)
        if size < start:          # file was rewritten, read it again (dupes are skipped)
            start = 0
        if size == start:
            continue
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                chunk = fh.read()
        except OSError:
            continue
        end = chunk.rfind(b"\n") + 1          # stop at the last full line
        for raw in chunk[:end].splitlines():
            if b'"usage"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except Exception:
                continue
            m = d.get("message") or {}
            u = m.get("usage") if isinstance(m, dict) else None
            if not u or d.get("type") != "assistant":
                continue
            h = hashlib.md5(f"{m.get('id')}:{d.get('requestId')}".encode()).hexdigest()[:12]
            if h in seen:
                continue
            seen.add(h)
            n = sum(int(u.get(k) or 0) for k in (
                "input_tokens", "output_tokens",
                "cache_creation_input_tokens", "cache_read_input_tokens"))
            try:
                day = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone().date().isoformat()
            except Exception:
                day = date.today().isoformat()
            row = days.setdefault(day, {"t": 0, "c": 0.0, "o": 0})
            row["t"] += n
            row["c"] = round(row["c"] + price(m.get("model"), u), 4)
            row["o"] += int(u.get("output_tokens") or 0)
        files[key] = start + end
        changed = True
    if changed:
        led["seen"] = list(seen)
        led["t"] = time.time()
        _save(led)
    return led


def totals(led=None):
    """Everything the notch and the recap show."""
    led = led or _load()
    days = led.get("days", {})
    today = date.today()
    month = today.replace(day=1).isoformat()
    week0 = today - timedelta(days=today.weekday())
    last0 = week0 - timedelta(days=7)
    same_point = last0 + timedelta(days=today.weekday())     # last week up to the same weekday

    def total(pred, k="t"):
        return sum(v[k] for d, v in days.items() if pred(d))

    return {
        "all": total(lambda d: True),
        "month": total(lambda d: d >= month),
        "week": total(lambda d: d >= week0.isoformat()),
        "last_week": total(lambda d: last0.isoformat() <= d < week0.isoformat()),
        "last_week_so_far": total(lambda d: last0.isoformat() <= d <= same_point.isoformat()),
        "today": days.get(today.isoformat(), {}).get("t", 0),
        "cost": total(lambda d: True, "c"),
        "out": total(lambda d: True, "o"),
        "since": min(days) if days else None,
        "daily": {d: v["t"] for d, v in days.items()},
    }


def short(n):
    """1234567 to 1.2M."""
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            v = n / size
            return f"{v:.2f}{unit}" if v < 10 and unit == "B" else (f"{v:.1f}{unit}" if v < 100 else f"{v:.0f}{unit}")
    return str(int(n))


def money(x):
    return f"${x / 1000:.1f}K" if x >= 10_000 else f"${x:,.0f}"


def recap_line():
    """One plain line for the 8:01 am recap email."""
    t = totals(scan())
    if not t["all"]:
        return ""
    prev = t["last_week_so_far"]
    trend = ""
    if prev:
        pct = round((t["week"] - prev) / prev * 100)
        trend = f", {'up' if pct >= 0 else 'down'} {abs(pct)} percent on last week at this point"
    return (f"Claude tokens, {short(t['week'])} this week{trend}. "
            f"{short(t['all'])} all time, worth about {money(t['cost'])} at API prices.")


if __name__ == "__main__":
    t0 = time.time()
    t = totals(scan())
    t.pop("daily")
    print({k: (short(v) if isinstance(v, int) else v) for k, v in t.items()}, f"{time.time() - t0:.1f}s")
    print(recap_line())


try:
    import threading
    from PySide6.QtCore import QObject, Signal

    class Tokens(QObject):
        """Rescans in the background and sends the totals. Every 15 s so the
        odometer moves while a chat is working (a rescan with nothing new is
        about 0.1 s)."""
        changed = Signal(dict)
        EVERY = 15

        def __init__(self):
            super().__init__()
            threading.Thread(target=self._loop, daemon=True).start()

        def _loop(self):
            while True:
                try:
                    t = totals(scan())
                    # no Claude Code tokens yet (chat app only), send nothing so the
                    # token strip and stats card stay hidden (Dec 8)
                    self.changed.emit(t if t["all"] else {})
                except Exception:
                    log.exception("tokens")
                time.sleep(self.EVERY)
except ImportError:      # plain python without PySide6, the CLI still works
    pass
