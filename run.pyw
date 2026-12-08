"""Starts the notch and brings it back if it crashes (Dec 6).

Some crashes happen inside Windows code (Spotify media and accessibility
calls), where Python cannot catch them, so the whole app closed. Now this
file is a small watcher. It runs the real notch as a child process
(run.pyw --child). A clean exit (Quit Notch, or a copy already running)
ends the watcher too. Any other exit is a crash, so it starts the notch
again after 2 s. More than 5 crashes in 2 minutes stops it, so a broken
build never loops forever.

Freeze guard (Dec 8). The notch also froze with the app still running
(Dec 7, and Dec 8 right after a long dictation), which the watcher could
not see. The notch now touches .notch.beat every 2 s from its main thread.
If that file goes 30 s without a beat, the watcher kills the frozen notch
and starts it again. The thread stacks from the freeze are in crash.log."""
import faulthandler
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BEAT = ROOT / ".notch.beat"
FROZEN_AFTER = 30          # seconds with no heartbeat
_CRASH = None              # crash.log in the child, app.py re-arms the freeze dump on it


def child():
    global _CRASH
    _CRASH = open(ROOT / "crash.log", "a", buffering=1)   # hard crashes write a trace here
    _CRASH.write(f"\n===== notch started {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
    faulthandler.enable(_CRASH)
    sys.path.insert(0, str(ROOT))
    from notch.app import main
    return main()


def note(line):
    with open(ROOT / "crash.log", "a") as f:
        f.write(f"===== watcher {datetime.now():%Y-%m-%d %H:%M:%S} {line} =====\n")


def beat_age(started):
    """Seconds since the last heartbeat, or None while the notch is still
    starting (no beat written since this child began)."""
    try:
        t = float(BEAT.read_text())
    except (OSError, ValueError):
        return None
    return None if t < started else time.time() - t


def kill_tree(pid):
    subprocess.call(["taskkill", "/T", "/F", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=0x08000000)              # CREATE_NO_WINDOW


def run_once():
    """Run the notch until it exits. Returns its exit code, or 'frozen'."""
    started = time.time()
    p = subprocess.Popen([sys.executable, str(ROOT / "run.pyw"), "--child"], cwd=str(ROOT))
    last = time.time()
    while True:
        try:
            return p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        now, gap, last = time.time(), time.time() - last, time.time()
        if gap > 15:                 # the laptop just woke up, give the notch a fresh 30 s
            started = max(started, now - FROZEN_AFTER)
            BEAT.write_text(str(now))
            continue
        age = beat_age(started)
        if age is not None and age > FROZEN_AFTER:
            kill_tree(p.pid)
            p.wait()
            return "frozen"


def watch():
    crashes = []
    while True:
        code = run_once()
        if code == 0:
            return 0
        now = time.monotonic()
        crashes = [t for t in crashes if now - t < 120] + [now]
        what = "froze (no heartbeat 30 s)" if code == "frozen" else f"exit code {code}"
        if len(crashes) > 5:
            note(f"{what}, 6 crashes in 2 min, giving up")
            return 1
        note(f"{what}, restarting in 2 s")
        time.sleep(2)


if __name__ == "__main__":
    sys.exit(child() if "--child" in sys.argv else watch())
