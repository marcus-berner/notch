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

import logging

from PySide6.QtCore import QObject, Signal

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
    changed = Signal(bool)       # True while muted

    def __init__(self):
        super().__init__()
        self.muted = None

    def _volumes(self):
        """Endpoint volume of each default mic, the apps one and the calls one."""
        import comtypes
        from ctypes import POINTER, cast
        from pycaw.constants import CLSID_MMDeviceEnumerator, EDataFlow, ERole
        from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator
        try:
            comtypes.CoInitialize()
        except OSError:
            pass                          # already set up on this thread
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
            out.append(cast(it, POINTER(IAudioEndpointVolume)))
        return out

    def read(self):
        """True when any default mic is muted, None when there is no mic."""
        try:
            vols = self._volumes()
            return any(bool(v.GetMute()) for v in vols) if vols else None
        except Exception:
            log.exception("mic read")
            return None

    def poll(self):
        """Picks up a mute from Windows settings or a keyboard mic key too."""
        m = self.read()
        if m is not None and m != self.muted:
            self.muted = m
            self.changed.emit(m)

    def toggle(self):
        """Mute both, or unmute both when either is muted. Returns the new
        state, None when there is no mic."""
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
