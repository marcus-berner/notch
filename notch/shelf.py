"""File shelf (Dec 8). Drag files from Explorer onto the notch to hold them,
drag them back out to drop them anywhere.

The shelf only keeps a list of paths in %LOCALAPPDATA%\\notch\\shelf.json. It
never moves, copies or deletes a file. Taking an item off the shelf only drops
its line from that list. A file that is gone shows greyed until removed.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger("notch")
FILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "shelf.json"
MAX = 12


def _key(path):
    return os.path.normcase(os.path.normpath(str(path)))


def load(path=None) -> list[dict]:
    """Items in the order they were added, [] when the file is missing or broken."""
    try:
        raw = json.loads(Path(path or FILE).read_text("utf-8"))
    except Exception:
        return []
    items = raw.get("items") if isinstance(raw, dict) else raw
    out, seen = [], set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not it.get("path"):
            continue
        k = _key(it["path"])
        if k in seen:
            continue
        seen.add(k)
        out.append({"path": str(it["path"]), "name": str(it.get("name") or Path(it["path"]).name),
                    "added": float(it.get("added") or 0)})
    return out[:MAX]


def save(items, path=None):
    """Writes the list through a temp file, so a crash never leaves half a file."""
    p = Path(path or FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"items": [{"path": i["path"], "name": i["name"], "added": i["added"]}
                                         for i in items]}, indent=1), "utf-8")
    os.replace(tmp, p)


def add(items, paths, limit=MAX, now=None):
    """New list plus (added, already there, no room) counts. Order is kept,
    new ones go at the end. Never more than limit items."""
    out = list(items)
    have = {_key(i["path"]) for i in out}
    added = dup = full = 0
    for raw in paths:
        if not raw:
            continue
        p = str(Path(raw))
        k = _key(p)
        if k in have:
            dup += 1
            continue
        if len(out) >= limit:
            full += 1
            continue
        out.append({"path": p, "name": Path(p).name or p, "added": now or time.time()})
        have.add(k)
        added += 1
    return out, (added, dup, full)


def remove(items, path):
    """The list without that path. Only the reference goes, never the file."""
    k = _key(path)
    return [i for i in items if _key(i["path"]) != k]


def with_status(items):
    """Copies of the items with "missing" and "folder" filled in for the card."""
    out = []
    for i in items:
        p = Path(i["path"])
        out.append(dict(i, missing=not p.exists(), folder=p.is_dir()))
    return out


def add_message(counts):
    added, dup, full = counts
    if full and not added:
        return f"Shelf is full, {MAX} max"
    parts = []
    if added:
        parts.append(f"{added} on the shelf" if added > 1 else "On the shelf")
    if full:
        parts.append(f"{full} did not fit")
    if dup and not added and not full:
        parts.append("Already on the shelf")
    return ", ".join(parts) or "Nothing to add"


class Shelf(QObject):
    changed = Signal(list)       # items with missing and folder flags

    def __init__(self, path=None):
        super().__init__()
        self.path = Path(path or FILE)
        self.items = load(self.path)
        self.last = None
        self.timer = QTimer(self)    # a file deleted or renamed elsewhere greys out
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

    def refresh(self, force=False):
        st = with_status(self.items)
        sig = [(i["path"], i["missing"]) for i in st]
        if force or sig != self.last:
            self.last = sig
            self.changed.emit(st)

    def add(self, paths):
        self.items, counts = add(self.items, paths)
        if counts[0]:
            self._save()
            log.info("shelf added %d", counts[0])
        self.refresh(force=True)
        return add_message(counts)

    def remove(self, path):
        self.items = remove(self.items, path)
        self._save()
        log.info("shelf removed one, %d left", len(self.items))
        self.refresh(force=True)

    def _save(self):
        try:
            save(self.items, self.path)
        except OSError:
            log.exception("shelf save")
