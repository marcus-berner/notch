"""Send a handoff blurb to the notch Handoffs card.

The wrap skill and /checkpoint call this. The blurb text comes on stdin.

    python -I "<projects>/notch/hooks/handoff.py" work "Project plan call" <<'EOF'
    ...blurb...
    EOF

The blurb is always saved to %LOCALAPPDATA%\\notch\\handoffs. If the notch is
not running, it also goes on the clipboard and Sticky Notes opens (the old
step), and the script says so. Standard library only, any Python works.

One card per job (Marcus, Dec 8). Since Dec 14 it always saves. Waiting blurbs
in the same area 5+ days old are auto retired (restorable). Fresher ones are
printed after the save so the caller can retire what the new card covers.
    --replaces ID[,ID]   the new blurb covers these, they move to used
    --keep               the other waiting ones are different jobs, do not list them
Cleanup without a new blurb
    handoff.py --list [area]      waiting blurbs with their age, 5+ days flagged STALE
    handoff.py --retire ID[,ID]   move done or stale blurbs to used
    handoff.py --restore ID[,ID]  move used blurbs back to the card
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


PROMPT_ASSIST = ("Prompt assist, on. Use the best prompting help me help you techniques to steer Marcus "
                 "to the answers Claude needs. Fill gaps from his files first, state what you assume in one line, "
                 "ask pre filled questions, end with Assumed. Rule in marcus-system/rules/asking.md Prompt gate.")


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
    if args[:1] == ["--restore"]:              # put used blurbs back on the card (Dec 14)
        if len(args) < 2:
            raise SystemExit("give the ids, comma separated (see handoffs/used)")
        folder, n = DIR / "handoffs", 0
        for hid in [i.strip() for i in ",".join(args[1:]).split(",") if i.strip()]:
            try:
                os.replace(folder / "used" / f"{hid}.json", folder / f"{hid}.json")
            except FileNotFoundError:
                print(f"not in used, skipped {hid}")
                continue
            with open(folder / "used" / "used.log", "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": time.time(), "what": "restored", "id": hid}) + "\n")
            n += 1
        print(f"restored {n}, back on the Handoffs card")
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
    # Dec 20 prompt assist, every card ends with the same standing line so the
    # new chat meets Marcus in the middle. Nothing for him to fill in.
    if PROMPT_ASSIST not in text:
        text = text.rstrip() + "\n\n" + PROMPT_ASSIST + "\n"
    # Dec 14 stack review, never refuse (12 refusals in 100 chats). Save first,
    # auto retire 5+ day old blurbs in this area, then list fresh ones to fold.
    hid, full = save(area, title, text)
    if replaces:
        done = retire(replaces, f"replaced by {hid}")
        print(f"replaced {len(done)} older handoff(s), moved to handoffs/used")
    others = [d for d in waiting(area) if d["id"] != hid]
    stale = [d["id"] for d in others if time.time() - d.get("t", time.time()) >= 5 * 86400]
    if stale:
        retire(stale, f"auto retired, 5+ days old, when {hid} saved")
        print(f"auto retired {len(stale)} stale handoff(s), undo with --restore {','.join(stale)}")
    others = [d for d in others if d["id"] not in stale]
    if others and not keep:
        print(f"SAVED, and {area} still has {len(others)} other waiting handoff(s), shown below.")
        print(f"Retire the ones the new card covers with --retire ID[,ID]. Leave other jobs alone.")
        show(others)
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
