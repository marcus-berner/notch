"""Send a handoff blurb to the notch Handoffs card.

/wrap and /checkpoint call this. The blurb text comes on stdin.

    python -I "<projects>/notch/hooks/handoff.py" work "Project plan call" <<'EOF'
    ...blurb...
    EOF

The blurb is always saved to %LOCALAPPDATA%\\notch\\handoffs. If the notch is
not running, it also goes on the clipboard and Sticky Notes opens (the old
step), and the script says so. Standard library only, any Python works.

One card per job (Marcus, Dec 8). If the area already has waiting blurbs the
script does not save. It prints them so the caller can merge what is still
open into the new blurb, then rerun with
    --replaces ID[,ID]   the new blurb covers these, they move to used
    --keep               the other waiting ones are different jobs, keep them
Cleanup without a new blurb
    handoff.py --list [area]      waiting blurbs with their age, 5+ days flagged STALE
    handoff.py --retire ID[,ID]   move done or stale blurbs to used
Retired blurbs go to handoffs/used with a used.log line, never deleted.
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


def waiting(area=None):
    """Waiting blurbs, oldest first, optionally one area."""
    out = []
    for f in sorted((DIR / "handoffs").glob("*.json")):
        try:
            d = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        d["id"] = f.stem
        if area is None or d.get("area") == area.strip().lower():
            out.append(d)
    return sorted(out, key=lambda d: d.get("t", 0))


def show(items):
    now = time.time()
    for d in items:
        days = (now - d.get("t", now)) / 86400
        age = f"{days:.0f} days old" if days >= 1 else f"{days * 24:.0f} hours old"
        stale = ", STALE, check it is still open" if days >= 5 else ""
        print(f"\n--- {d['id']} | {d.get('area')} | {d.get('title')} | {age}{stale}")
        print(d.get("text", "").strip())


def retire(ids, why):
    folder = DIR / "handoffs"
    used = folder / "used"
    used.mkdir(parents=True, exist_ok=True)
    done = []
    for hid in [i.strip() for i in ids if i.strip()]:
        try:
            os.replace(folder / f"{hid}.json", used / f"{hid}.json")
        except FileNotFoundError:
            print(f"not waiting, skipped {hid}")
            continue
        with open(used / "used.log", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), "what": why, "id": hid}) + "\n")
        done.append(hid)
    return done


def main():
    args = sys.argv[1:]
    if args[:1] == ["--list"]:
        items = waiting(args[1] if len(args) > 1 else None)
        print(f"{len(items)} waiting")
        show(items)
        return
    if args[:1] == ["--retire"]:
        if len(args) < 2:
            raise SystemExit("give the ids, comma separated")
        done = retire(",".join(args[1:]).split(","), "retired")
        print(f"retired {len(done)}, moved to handoffs/used")
        return
    replaces, keep, rest = [], False, []
    i = 0
    while i < len(args):
        if args[i] == "--replaces" and i + 1 < len(args):
            replaces += args[i + 1].split(",")
            i += 2
            continue
        if args[i] == "--keep":
            keep = True
        else:
            rest.append(args[i])
        i += 1
    if len(rest) < 2:
        raise SystemExit(__doc__)
    area, title = rest[0], " ".join(rest[1:])
    sys.stdin.reconfigure(encoding="utf-8")
    text = sys.stdin.read()
    if not text.strip():
        raise SystemExit("no blurb text on stdin")
    others = [d for d in waiting(area) if d["id"] not in [r.strip() for r in replaces]]
    if others and not keep:
        print(f"NOT SAVED. {area} already has {len(others)} waiting handoff(s), shown below.")
        print("Merge whatever is still open into your blurb and drop what is done or stale.")
        print("Then rerun with --replaces ID[,ID] for the ones it covers, plus --keep if the rest are other jobs.")
        show(others)
        raise SystemExit(2)
    hid, full = save(area, title, text)
    if replaces:
        done = retire(replaces, f"replaced by {hid}")
        print(f"replaced {len(done)} older handoff(s), moved to handoffs/used")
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
