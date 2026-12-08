"""Mic mute key (Dec 8). One key, Ctrl+Alt+M by default, mutes the default
microphone for the whole PC, so Teams, Zoom and Discord all go quiet. Uses the
Windows Core Audio volume control through pycaw, nothing extra to install.

Mutes both default mics Windows keeps, the one for apps and the one for calls,
since Teams and Zoom often use the calls one.

Config, in capture_config.json:
    "mic_mute_hotkey": "ctrl+alt+m"     any combo like the capture hotkey, "" or "off" turns it off

Dictation while muted: the take does not start, the notch says the mic is
muted. Unmuting by itself could put his voice into a call he muted on purpose.
"""
from __future__ import annotations

import gc
import logging
import queue
import threading

from PySide6.QtCore import QObject, Qt, Signal

from .capture.hotkey import parse_combo

log = logging.getLogger("notch")
DEFAULT_HOTKEY = "ctrl+alt+m"
# taken by the notch already: allow and deny a Claude ask (dictation.py)
RESERVED = ("ctrl+alt+y", "ctrl+alt+n")


def hotkey_combo(cfg: dict, capture_hotkey: str = "alt+space") -> str | None:
    """The combo to register, or None when it is off, broken or clashes with
    another notch key."""
    raw = cfg.get("mic_mute_hotkey", DEFAULT_HOTKEY) if isinstance(cfg, dict) else DEFAULT_HOTKEY
    if raw is None or str(raw).strip().lower() in ("", "off", "none", "false"):
        return None
    combo = str(raw).strip().lower().replace(" ", "")
    try:
        mine = parse_combo(combo)
    except ValueError:
        log.warning("mic mute hotkey %r is not a key combo", raw)
        return None
    if mine[0] & 0xF == 0:              # a bare letter would type nothing anywhere else
        log.warning("mic mute hotkey %r needs Ctrl, Alt, Shift or Win", raw)
        return None
    taken = [capture_hotkey or ""] + list(RESERVED)
    for other in taken:
        try:
            if other and parse_combo(other) == mine:
                log.warning("mic mute hotkey %r clashes with %s", raw, other)
                return None
        except ValueError:
            continue
    return combo


def pretty(combo: str) -> str:
    """ctrl+alt+m to Ctrl+Alt+M."""
    return "+".join(p.upper() if len(p) == 1 else p.capitalize() for p in combo.split("+"))


class MicMute(QObject):
    """All Windows audio (COM) work runs on one thread of its own. Python used
    to clean up leftover audio objects on whatever thread was busy (Alt+Space
    search, dictation), and releasing them there crashed the notch (Dec 8).
    Now they are made, used and freed on this thread only."""
    changed = Signal(bool)       # True while muted
    toggled = Signal(object)     # new state after the key, None when there is no mic
    _done = Signal(str, object)  # mic thread to the Qt thread, so the UI is only touched there

    def __init__(self, every: float = 3.0):
        super().__init__()
        self._done.connect(self._deliver, Qt.QueuedConnection)
        self.muted = None
        self.every = every
        self._q = queue.Queue()
        self._t = threading.Thread(target=self._run, daemon=True, name="micmute")

    def start(self):
        self._q.put("poll")               # first read right away
        self._t.start()

    def stop(self):
        self._q.put("stop")

    def poll(self):
        self._q.put("poll")

    def toggle(self):
        """Asks the mic thread to flip it, the answer comes on toggled."""
        self._q.put("toggle")

    def _run(self):
        import comtypes
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass
        while True:
            try:
                cmd = self._q.get(timeout=self.every)
            except queue.Empty:
                cmd = "poll"
            if cmd == "stop":
                break
            if cmd == "toggle":
                self._done.emit("toggled", self._toggle())
            else:
                m = self.read()
                if m is not None and m != self.muted:
                    self.muted = m
                    self._done.emit("changed", m)
            gc.collect()                  # free leftover audio objects here, on this thread

    def _deliver(self, kind, value):
        (self.toggled if kind == "toggled" else self.changed).emit(value)

    def _volumes(self):
        """Endpoint volume of each default mic, the apps one and the calls one."""
        import comtypes
        from pycaw.constants import CLSID_MMDeviceEnumerator, EDataFlow, ERole
        from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator
        en = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                                       comtypes.CLSCTX_INPROC_SERVER)
        out, ids = [], set()
        for role in (ERole.eMultimedia, ERole.eCommunications):
            try:
                dev = en.GetDefaultAudioEndpoint(EDataFlow.eCapture.value, role.value)
            except Exception:
                continue                  # no mic at all
            did = dev.GetId()
            if did in ids:
                continue
            ids.add(did)
            it = dev.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
            # QueryInterface, not ctypes cast. cast skips AddRef, so the pointer was
            # released twice when Python cleaned up and the notch crashed (Dec 8)
            out.append(it.QueryInterface(IAudioEndpointVolume))
        return out

    def read(self):
        """True when any default mic is muted, None when there is no mic."""
        try:
            vols = self._volumes()
            return any(bool(v.GetMute()) for v in vols) if vols else None
        except Exception:
            log.exception("mic read")
            return None

    def _toggle(self):
        """Mute both, or unmute both when either is muted. Returns the new
        state, None when there is no mic. Mic thread only."""
        try:
            vols = self._volumes()
            if not vols:
                return None
            new = not any(bool(v.GetMute()) for v in vols)
            for v in vols:
                v.SetMute(1 if new else 0, None)
        except Exception:
            log.exception("mic toggle")
            return None
        log.info("mic %s", "muted" if new else "on")
        self.muted = new
        self.changed.emit(new)
        return new
