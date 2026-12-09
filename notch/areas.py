"""Your areas, read from the "areas" block of capture_config.json (Dec 8).

Every card that shows an area (Handoffs, Start row, Week, capture chips) and
both hooks read the list from here, so nothing about anyone's areas lives in
the code. scripts/setup.py writes the block.

    "areas": {
      "work":  {"name": "Work", "color": "#0A84FF", "letter": "W",
                "words": ["client", "deck"], "section": "## Work"},
      "gym":   {"words": ["run", "lift"]}
    }

Only the key is needed. A missing name is the key in title case (two letter
keys in capitals, "ai" is AI), a missing section is "## <name>", a missing
colour comes from PALETTE, a missing letter is the first letter of the name
(two letters when another area starts the same way).

Optional top level keys:
  "area_order"    keys in the order the cards show them, default is the order above
  "title_rules"   [[regex, key], ...] window title rules for the week tracker, checked first
  "dictation_hint" words that help dictation spell names right

Standard library only, so the hooks and scripts can use the same rules.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Apple system colours, the ones the notch already uses, in a pleasant order
PALETTE = ("#0A84FF", "#30D158", "#FF9F0A", "#BF5AF2", "#FF375F", "#64D2FF",
           "#FFD60A", "#66D4CF", "#FF6482", "#AC8E68", "#5E5CE6", "#FF453A")
GREY = "#8E8E93"


@dataclass
class Area:
    key: str
    name: str
    color: str
    letter: str
    section: str
    words: list = field(default_factory=list)


def user_config() -> Path:
    """capture_config.json next to the app, or the file NOTCH_CAPTURE_CONFIG names."""
    env = os.environ.get("NOTCH_CAPTURE_CONFIG")
    return Path(env) if env else ROOT / "capture_config.json"


def config_path() -> Path:
    """The config to read. A fresh copy with no setup yet falls back to the example."""
    p = user_config()
    if not p.exists() and (ROOT / "capture_config.example.json").exists():
        return ROOT / "capture_config.example.json"
    return p


def has_config() -> bool:
    """False until scripts/setup.py (or the user) writes capture_config.json."""
    return user_config().exists()


def load_config(path: Path | None = None) -> dict:
    """The whole capture config, or {} when it is missing or broken. Never raises."""
    try:
        return json.loads(Path(path or config_path()).read_text(encoding="utf-8"))
    except Exception:
        return {}


def config_dir(key: str) -> Path | None:
    """A folder path from your capture_config.json, None when it is not set."""
    d = load_config(user_config()).get(key)
    return Path(os.path.expandvars(os.path.expanduser(d))) if d else None


def notes_dir() -> Path | None:
    """The notes folder from your capture_config.json, None before setup."""
    return config_dir("brain_dir")


def notes_file(kind: str, default: str) -> str:
    """File name for tasks or reminders from the config "files" block."""
    return (load_config(user_config()).get("files") or {}).get(kind) or default


def default_name(key: str) -> str:
    k = key.replace("_", " ").replace("-", " ").strip()
    return k.upper() if len(k) <= 2 else k.title()


def _letters(names: dict) -> dict:
    """One or two letters per area, two when the first letter is shared."""
    firsts = {}
    for k, n in names.items():
        firsts.setdefault((n[:1] or k[:1]).upper(), []).append(k)
    out = {}
    for k, n in names.items():
        n = n or k
        clash = len(firsts[(n[:1] or k[:1]).upper()]) > 1
        out[k] = (n[:1].upper() + n[1:2].lower()) if clash and len(n) > 1 else n[:1].upper()
    return out


def from_config(cfg: dict) -> list[Area]:
    """Areas in show order, every field filled in."""
    raw = cfg.get("areas") or {}
    if not isinstance(raw, dict):
        return []
    specs = {str(k).strip().lower(): (v if isinstance(v, dict) else {}) for k, v in raw.items() if str(k).strip()}
    order = [k for k in (cfg.get("area_order") or []) if k in specs]
    order += [k for k in specs if k not in order]
    names = {k: str(specs[k].get("name") or default_name(k)) for k in order}
    letters = _letters(names)
    taken = {str(s.get("color")).upper() for s in specs.values() if s.get("color")}
    free = [c for c in PALETTE if c.upper() not in taken] or list(PALETTE)
    out = []
    for i, k in enumerate(order):
        s = specs[k]
        color = s.get("color")
        if not color:
            color = free[0] if free else PALETTE[i % len(PALETTE)]
            if free:
                free.pop(0)
        words = [str(w).strip().lower() for w in (s.get("words") or []) if str(w).strip()]
        out.append(Area(k, names[k], str(color), str(s.get("letter") or letters[k]),
                        str(s.get("section") or f"## {names[k]}"), words))
    return out


def load(path: Path | None = None) -> list[Area]:
    return from_config(load_config(path))


def area_words(cfg: dict) -> dict:
    """Keywords per area, in the order the config file lists them (first match wins)."""
    by_key = {a.key: a.words for a in from_config(cfg)}
    raw = cfg.get("areas") if isinstance(cfg.get("areas"), dict) else {}
    keys = [str(k).strip().lower() for k in raw]
    return {k: by_key[k] for k in keys if k in by_key}


def guess_area(text: str, cfg: dict) -> str:
    """Best area key for a line of text, "" when nothing matches. An area's key
    or name counts as one of its words, first match in config order wins (Dec 8)."""
    import re
    low = (text or "").lower()
    for a in from_config(cfg):
        for w in [a.key, a.name.lower()] + a.words:
            if w and re.search(rf"\b{re.escape(w)}\b", low):
                return a.key
    return ""


def title_rules(cfg: dict) -> list[tuple[str, str]]:
    """Window title rules from the config, bad entries skipped."""
    keys = {a.key for a in from_config(cfg)}
    out = []
    for r in cfg.get("title_rules") or []:
        if isinstance(r, (list, tuple)) and len(r) == 2 and str(r[1]).lower() in keys:
            out.append((str(r[0]), str(r[1]).lower()))
    return out


def dictation_hint(cfg: dict | None = None) -> str:
    """Words that help dictation spell your names. Your own hint wins, else the area names."""
    cfg = load_config() if cfg is None else cfg
    if cfg.get("dictation_hint"):
        return str(cfg["dictation_hint"])
    names = [a.name for a in from_config(cfg)]
    return ", ".join(names + ["Claude", "VS Code"]) + "."
