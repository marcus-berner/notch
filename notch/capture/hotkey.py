"""System wide shortcut through the Windows RegisterHotKey call.
Runs its own message loop on a thread and tells Qt through a signal."""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MODS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09}


def parse_combo(combo: str) -> tuple[int, int]:
    mods, key = 0, None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in MODS:
            mods |= MODS[part]
        elif part in KEYS:
            key = KEYS[part]
        elif len(part) == 1:
            key = ord(part.upper())
    if key is None:
        raise ValueError(f"no key in {combo!r}")
    return mods | MOD_NOREPEAT, key


class Hotkey(QObject):
    pressed = Signal()
    failed = Signal(str)

    def __init__(self, combo: str):
        super().__init__()
        self.combo = combo
        self._tid = None
        self._t = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._t.start()

    def stop(self):
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        mods, vk = parse_combo(self.combo)
        if not user32.RegisterHotKey(None, 1, mods, vk):
            self.failed.emit(f"{self.combo} is taken by another app")
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    self.pressed.emit()
        finally:
            user32.UnregisterHotKey(None, 1)
