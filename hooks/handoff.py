"""Send a handoff blurb to the notch Handoffs card.

/wrap and /checkpoint call this. The blurb text comes on stdin.

    python -I "<projects>/notch/hooks/handoff.py" work "Project plan call" <<'EOF'
    ...blurb...
    EOF

The blurb is always saved to %LOCALAPPDATA%\\notch\\handoffs. If the notch is
not running, it also goes on the clipboard and Sticky Notes opens (the old
step), and the script says so. Standard library only, any Python works.
"""
import ctypes
import json
import os
import sys
import time
from pathlib import Path

DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch"
ROOT = Path(__file__).resolve().parent.parent
STICKY = r"shell:AppsFolder\Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe!App"


def area_names():
    """{key: name} for your areas from capture_config.json (Dec 8), {} when there is none."""
    p = os.environ.get("NOTCH_CAPTURE_CONFIG") or ROOT / "capture_config.json"
    try:
        areas = json.loads(Path(p).read_text("utf-8")).get("areas") or {}
    except Exception:
        return {}
    return {str(k).lower(): ((v or {}).get("name") if isinstance(v, dict) else None)
            or (str(k).upper() if len(str(k)) <= 2 else str(k).title()) for k in areas for v in [areas[k]]}


def notch_alive():
    try:
        return time.time() - float((DIR / "notch.alive").read_text()) < 15
    except Exception:
        return False


def set_clipboard(text):
    """Unicode text to the Windows clipboard, no window."""
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"
    for _ in range(10):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(k.GlobalLock(h), data, len(data))
        k.GlobalUnlock(h)
        return bool(u.SetClipboardData(13, h))
    finally:
        u.CloseClipboard()


def save(area, title, text, names=None):
    area = area.strip().lower()
    names = area_names() if names is None else names
    if names and area not in names:
        raise SystemExit(f"area must be one of {', '.join(names)}")
    if not area.replace("_", "").replace("-", "").isalnum():
        raise SystemExit("area must be one word, like work")
    text = text.strip("\n")
    if not text.lstrip().lower().startswith("/start"):
        text = f"/start {area}\n{text}"        # the copy always carries the /start line
    hid = time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    folder = DIR / "handoffs"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{hid}.tmp"
    tmp.write_text(json.dumps({"id": hid, "area": area, "title": title.strip(),
                               "text": text, "t": time.time()}, ensure_ascii=False), "utf-8")
    os.replace(tmp, folder / f"{hid}.json")
    return hid, text


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    area, title = sys.argv[1], " ".join(sys.argv[2:])
    sys.stdin.reconfigure(encoding="utf-8")
    text = sys.stdin.read()
    if not text.strip():
        raise SystemExit("no blurb text on stdin")
    hid, full = save(area, title, text)
    if notch_alive():
        name = area_names().get(area.lower()) or area.title()
        print(f"notch: saved to Handoffs, {name}, {title}")
        return
    ok = set_clipboard(full)
    try:
        os.startfile(STICKY)
        opened = True
    except Exception:
        opened = False
    print("notch off: blurb saved for later"
          + (", copied to clipboard" if ok else ", clipboard failed")
          + (", Sticky Notes opened. Tell the user to paste it into a new note." if opened
             else ", Sticky Notes did not open."))


if __name__ == "__main__":
    main()
