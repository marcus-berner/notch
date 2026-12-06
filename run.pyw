"""Starts the notch and brings it back if it crashes (Dec 6).

Some crashes happen inside Windows code (Spotify media and accessibility
calls), where Python cannot catch them, so the whole app closed. Now this
file is a small watcher. It runs the real notch as a child process
(run.pyw --child). A clean exit (Quit Notch, or a copy already running)
ends the watcher too. Any other exit is a crash, so it starts the notch
again after 2 s. More than 5 crashes in 2 minutes stops it, so a broken
build never loops forever."""
import faulthandler
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def child():
    _crash = open(ROOT / "crash.log", "a", buffering=1)   # hard crashes write a trace here
    _crash.write(f"\n===== notch started {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
    faulthandler.enable(_crash)
    sys.path.insert(0, str(ROOT))
    from notch.app import main
    return main()


def note(line):
    with open(ROOT / "crash.log", "a") as f:
        f.write(f"===== watcher {datetime.now():%Y-%m-%d %H:%M:%S} {line} =====\n")


def watch():
    crashes = []
    while True:
        code = subprocess.call([sys.executable, str(ROOT / "run.pyw"), "--child"], cwd=str(ROOT))
        if code == 0:
            return 0
        now = time.monotonic()
        crashes = [t for t in crashes if now - t < 120] + [now]
        if len(crashes) > 5:
            note(f"exit code {code}, 6 crashes in 2 min, giving up")
            return code
        note(f"exit code {code}, restarting in 2 s")
        time.sleep(2)


if __name__ == "__main__":
    sys.exit(child() if "--child" in sys.argv else watch())
