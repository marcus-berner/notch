"""Your own word list for dictation, like Wispr Flow's dictionary (Marcus Dec 10).

One file, %LOCALAPPDATA%\\notch\\words.json:
    {"words": ["Living room", "Club"], "fixes": {"living": "Living room", "are see i g": "Club"}}

words  go into the hint Groq and the local model read, so they spell them right.
fixes  are swapped in after the text comes back, whole words, any case.

Add from Alt+Space:
    word Living room             adds the word, and fixes "living" to "Living room"
    word cumbee = Living room    adds a fix only, heard on the left, wanted on the right
"""
import json
import os
import re
from pathlib import Path

FILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "words.json"
HINT_MAX = 700          # characters, Whisper reads about 224 tokens of hint at most

# Whisper says these on silence or noise. Dropped when little speech was heard (Dec 10)
GHOSTS = {"thank you", "thank you very much", "thank you so much", "thanks", "thanks for watching",
          "thank you for watching", "thank you so much for watching", "please subscribe",
          "you", "bye", "bye bye", "so", "um", "uh", "hmm", "okay", "ok", "oh",
          "subtitles by the amaraorg community", "transcribed by", ""}


def load(path=None) -> dict:
    p = Path(path) if path else FILE
    try:
        d = json.loads(p.read_text("utf-8"))
    except Exception:
        d = {}
    words = [str(w).strip() for w in d.get("words", []) if str(w).strip()]
    fixes = {str(k).strip(): str(v).strip() for k, v in (d.get("fixes") or {}).items() if str(k).strip()}
    return {"words": words, "fixes": fixes}


def save(d: dict, path=None):
    p = Path(path) if path else FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False), "utf-8")
    os.replace(tmp, p)


def parse(rest: str):
    """What follows "word" in Alt+Space. Returns (word, heard) or None.
    word Living room -> ("Living room", "living"), word cumbee = Living room -> ("Living room", "cumbee")."""
    rest = rest.strip()
    if "=" in rest:
        heard, _, want = rest.partition("=")
        heard, want = heard.strip(), want.strip()
        return (want, heard) if heard and want else None
    if not rest or len(rest.split()) > 3 or rest.split()[0].lower() in ("doc", "document", "file", "docs"):
        return None                        # "word doc for Sam" is a task, not a word
    return rest, (rest.lower() if rest != rest.lower() else "")


def add(word: str, heard: str = "", path=None) -> str:
    """Adds a word (and a fix when heard differs). Returns a short message."""
    d = load(path)
    word = word.strip()
    if word.lower() not in {w.lower() for w in d["words"]}:
        d["words"].insert(0, word)        # newest first, so the hint keeps it
    if heard and heard != word:
        d["fixes"][heard] = word
    save(d, path)
    return f"Dictation will spell {word}" + (f", not {heard}" if heard and heard.lower() != word.lower() else "")


def hint(base: str, d: dict | None = None) -> str:
    d = load() if d is None else d
    extra = ", ".join(w for w in d["words"] if w.lower() not in base.lower())
    out = (extra + ", " + base) if extra else base     # his words first, they matter most
    return out[:HINT_MAX].rsplit(",", 1)[0] + "." if len(out) > HINT_MAX else out


def fix(text: str, d: dict | None = None) -> str:
    d = load() if d is None else d
    for heard in sorted(d["fixes"], key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(heard) + r"(?!\w)", d["fixes"][heard], text, flags=re.I)
    return text


def ghost(text: str) -> bool:
    """True when the whole text is one of Whisper's silence phrases."""
    return re.sub(r"[^a-z ]", "", text.lower()).strip() in GHOSTS
