"""Dictation captions (step 5). Local faster-whisper, nothing leaves the laptop.

Keys (same as Granola had, Marcus Dec 4, he removes them from Granola):
  hold Ctrl+Win            talk, release to finish
  Ctrl+Win, then Space     lock on, hands free
  Ctrl+Win again           finish a locked take
Any other key while holding (Ctrl+Win+Left and so on) cancels the take and
goes through to Windows as normal.

Captions only for now: words show live in the notch, the clean text goes to the
clipboard at the end. Typing into apps is step 6, behind a switch."""
import ctypes
import logging
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal

from . import areas

log = logging.getLogger("notch")
ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
RATE = 16000
LIVE_MODEL, FINAL_MODEL = "base.en", "medium.en"   # medium more accurate, about 5 s per 20 s (Dec 4)
MIN_TAKE = 0.35            # seconds, shorter holds are treated as a slip
LIVE_EVERY = 0.6           # seconds between live caption updates
WINDOW = 12.0              # live captions re-read at most this many seconds
CHUNK_MIN = 5.0            # seconds of speech before the accurate model reads a piece early
QUIET = 0.25               # seconds of quiet that count as a pause to cut at
BEAM = 2                   # search width for the accurate model, 2 is near 5 quality, much faster
HINT = areas.dictation_hint()   # names dictation should spell right, from capture_config.json (Dec 8)


VK_CTRL = {0x11, 0xA2, 0xA3}
VK_WIN = {0x5B, 0x5C}
VK_SPACE = 0x20
VK_DUMMY = 0xE8            # unassigned key, stops the Start menu opening on Win release
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
LLKHF_INJECTED = 0x10

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class KBD(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]


def foreground_app():
    """File name of the app in front, like code.exe."""
    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if not h:
            return ""
        buf = ctypes.create_unicode_buffer(520)
        n = wintypes.DWORD(520)
        kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        kernel32.CloseHandle(h)
        return Path(buf.value).name.lower()
    except Exception:
        return ""


def tap_dummy():
    user32.keybd_event(VK_DUMMY, 0, 0, 0)
    user32.keybd_event(VK_DUMMY, 0, 2, 0)


def send_key(vk, up=False, extended=False):
    user32.keybd_event(vk, 0, (2 if up else 0) | (1 if extended else 0), 0)


class Dictation(QObject):
    hotkey = Signal(str)       # allow or deny, Ctrl+Alt+Y or Ctrl+Alt+N while Claude asks
    started = Signal(bool)     # locked or not
    caption = Signal(str)
    locked = Signal()
    finished = Signal(str)     # final text, "" when cancelled or empty
    refused = Signal()         # Ctrl+Win while the mic is muted, the take did not start (Dec 8)

    def __init__(self, apps=("code.exe",)):
        super().__init__()
        self.apps = set(apps)            # empty set means any app
        self.ctrl = self.win = False
        self.active = self.lock = self.stop_next = False
        self.swallow_space_up = False
        self.win_hidden = False          # Win is held but Windows was told it is up
        self.win_vk = 0x5B
        self.audio, self.lock_audio = [], threading.Lock()
        self.stream = None
        self.t_start = 0.0
        self.take = 0                    # id of the current take, old workers stop
        self.models = {}
        self.has_ask = lambda: False         # the app sets this
        self.blocked = lambda: False         # True while the mic mute key has the mic off (Dec 8)
        self.parts, self.part_at, self.chunker = [], 0, None   # accurate text read so far
        self.part_lock = threading.Lock()
        self.busy_cut = None
        threading.Thread(target=self._load, daemon=True).start()
        threading.Thread(target=self._hook_thread, daemon=True).start()

    # ---- models -----------------------------------------------------------
    def _load(self):
        try:
            from faster_whisper import WhisperModel
            for name in (LIVE_MODEL, FINAL_MODEL):
                kw = dict(device="cpu", compute_type="int8", download_root=str(MODELS),
                          cpu_threads=4 if name == LIVE_MODEL else 12)
                try:
                    self.models[name] = WhisperModel(name, local_files_only=True, **kw)
                except Exception:                # first run, download it
                    self.models[name] = WhisperModel(name, **kw)
            log.info("dictation models ready")
        except Exception:
            log.exception("dictation model load")

    def _text(self, name, audio, beam=1, before=""):
        m = self.models.get(name) or self.models.get(LIVE_MODEL)
        if m is None or len(audio) < RATE * 0.3:
            return [], ""
        prompt = HINT + (" " + before[-200:] if before else "")   # last words keep pieces joined well
        segs, _ = m.transcribe(audio, language="en", beam_size=beam, initial_prompt=prompt,
                               condition_on_previous_text=False, vad_filter=(name == FINAL_MODEL))
        segs = list(segs)
        return segs, " ".join(s.text.strip() for s in segs).strip()

    # ---- keyboard ---------------------------------------------------------
    def _hook_thread(self):
        self._proc = HOOKPROC(self._on_key)      # keep a reference, or it is freed
        self.hook = user32.SetWindowsHookExW(13, self._proc, None, 0)   # 13 = WH_KEYBOARD_LL
        if not self.hook:
            log.error("dictation hook failed %s", ctypes.get_last_error())
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _on_key(self, code, wp, lp):
        try:
            if code == 0:
                k = ctypes.cast(lp, ctypes.POINTER(KBD)).contents
                if not (k.flags & LLKHF_INJECTED) and self._handle(k.vkCode, wp in (WM_KEYDOWN, WM_SYSKEYDOWN),
                                                                  bool(k.flags & 1)):
                    return 1                     # swallow this key
        except Exception:
            log.exception("dictation key")
        return user32.CallNextHookEx(None, code, wp, lp)

    def _hide_win(self, win_is_this_key):
        """Hide a held Win key from Windows while dictating, so it never shows
        the taskbar numbers or the Start menu (Marcus Dec 4). When Win is the key
        being pressed now it is simply swallowed. When Win was already down,
        Windows is told it went up (after the dummy tap so Start stays shut)."""
        if self.win_hidden:
            return
        if not win_is_this_key:
            tap_dummy()
            send_key(self.win_vk, up=True, extended=True)
        self.win_hidden = True

    def _show_win(self):
        """A real Win shortcut after all, give Windows its Win key back."""
        if self.win_hidden:
            send_key(self.win_vk, extended=True)
            self.win_hidden = False

    def _handle(self, vk, down, ext=False):
        """Returns True to swallow the key. Must stay fast."""
        if down and vk in (0x59, 0x4E) and self.has_ask():      # Y or N
            ga = user32.GetAsyncKeyState
            if ga(0x11) & 0x8000 and ga(0x12) & 0x8000:         # Ctrl and Alt held
                self.hotkey.emit("allow" if vk == 0x59 else "deny")
                return True
        if vk in VK_CTRL or vk in VK_WIN:
            if vk in VK_WIN and down and self.win_hidden:
                return True                      # held Win repeats, Windows must not see them
            was_both = self.ctrl and self.win
            if vk in VK_CTRL:
                self.ctrl = down
            else:
                self.win = down
                if down:
                    self.win_vk = vk
            both = self.ctrl and self.win
            swallow = False
            if down and both and not was_both:
                take = False
                if self.lock:
                    self.stop_next = True        # Ctrl+Win again ends a locked take
                    take = True
                elif not self.active and (not self.apps or foreground_app() in self.apps):
                    if self.blocked():           # muted mic, say so, never unmute behind his back
                        self.refused.emit()
                    else:
                        self._start()
                        take = True
                if take:
                    self._hide_win(vk in VK_WIN)
                    swallow = vk in VK_WIN
                else:
                    tap_dummy()                  # Win was used in a combo, no Start menu
            elif not down and was_both:
                if self.active and (not self.lock or self.stop_next):
                    self._stop(cancel=False)
            if vk in VK_WIN and not down and self.win_hidden:
                self.win_hidden = False
                return True                      # Windows already thinks Win is up
            return swallow
        if vk == VK_SPACE:
            if down and self.active and self.ctrl and self.win and not self.lock:
                self.lock = True
                self.swallow_space_up = True
                self.locked.emit()
                return True
            if not down and self.swallow_space_up:
                self.swallow_space_up = False
                return True
            return False
        # any other key while holding Ctrl+Win is a Windows shortcut, let it through
        if down and self.active and not self.lock and self.ctrl and self.win:
            self._stop(cancel=True)
        if down and self.win_hidden and self.win:
            # give Windows the Win key back first, then this key, in that order
            self._show_win()
            send_key(vk, extended=ext)
            return True
        return False

    # ---- recording --------------------------------------------------------
    def _start(self):
        """Called from the key hook, so the slow mic work runs on its own thread."""
        self.active, self.lock, self.stop_next = True, False, False
        self.take += 1
        self.t_start = time.monotonic()
        with self.lock_audio:
            self.audio = []
        self.parts, self.part_at, self.chunker, self.busy_cut = [], 0, None, None
        self.started.emit(False)
        threading.Thread(target=self._open_mic, args=(self.take,), daemon=True).start()

    def _open_mic(self, take):
        import sounddevice as sd

        def cb(data, frames, t, status):
            with self.lock_audio:
                self.audio.append(data[:, 0].copy())

        try:
            stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=cb)
            stream.start()
        except Exception:
            log.exception("microphone")
            self.active = False
            self.finished.emit("")
            return
        if not (self.active and self.take == take):   # let go before the mic opened
            self._close(stream)
            return
        self.stream = stream
        # read pieces early to save time
        self.chunker = threading.Thread(target=self._chunks, args=(take,), daemon=True)
        self.chunker.start()
        self._live(take)

    def _cut_point(self, a, start):
        """Last pause after CHUNK_MIN seconds of new audio, or None."""
        win = int(QUIET * RATE)
        lo, hi = start + int(CHUNK_MIN * RATE), len(a) - int(0.4 * RATE)
        if hi - lo < win:
            return None
        seg = a[lo:hi]
        n = len(seg) // win
        if n == 0:
            return None
        rms = np.sqrt((seg[: n * win].reshape(n, win) ** 2).mean(axis=1))
        floor = max(0.004, float(np.percentile(np.sqrt((a[start:hi] ** 2)), 20)) * 3)
        quiet = np.where(rms < floor)[0]
        if len(quiet) == 0:
            return None
        return lo + int((quiet[-1] + 0.5) * win)

    def _chunks(self, take):
        """While he talks, the accurate model reads finished pieces at each pause,
        so on release only the last few seconds are left."""
        while self.active and self.take == take:
            time.sleep(0.5)
            a = self._grab()
            cut = self._cut_point(a, self.part_at)
            if cut is None:
                continue
            self.busy_cut = cut                  # release reads from here on, in parallel
            try:
                _, text = self._text(FINAL_MODEL, a[self.part_at:cut], beam=BEAM,
                                     before=" ".join(self.parts))
            except Exception:
                log.exception("chunk text")
                self.busy_cut = None
                continue
            if self.take != take:
                return
            with self.part_lock:
                if text:
                    self.parts.append(text)
                self.part_at = cut
                self.busy_cut = None

    def _close(self, stream):
        try:
            if stream:
                stream.stop()
                stream.close()
        except Exception:
            log.exception("mic stop")

    def _grab(self):
        with self.lock_audio:
            return np.concatenate(self.audio) if self.audio else np.zeros(0, np.float32)

    def _live(self, take):
        done_text, done_at = "", 0           # words already fixed, and where they end
        while self.active and self.take == take:
            time.sleep(LIVE_EVERY)
            a = self._grab()[done_at:]
            try:
                segs, text = self._text(LIVE_MODEL, a)
            except Exception:
                log.exception("live caption")
                continue
            if not (self.active and self.take == take):
                break
            if len(a) > WINDOW * RATE and len(segs) > 1:
                done_text = (done_text + " " + " ".join(s.text.strip() for s in segs[:-1])).strip()
                done_at += int(segs[-2].end * RATE)
                text = segs[-1].text.strip()
            self.caption.emit((done_text + " " + text).strip())

    def _stop(self, cancel):
        self.active, self.lock, self.stop_next = False, False, False
        stream, self.stream = self.stream, None
        short = time.monotonic() - self.t_start < MIN_TAKE
        if cancel or short:
            threading.Thread(target=self._close, args=(stream,), daemon=True).start()
            self.finished.emit("")
            return
        self.caption.emit("Finishing...")
        threading.Thread(target=self._final, args=(stream,), daemon=True).start()

    def _final(self, stream):
        self._close(stream)
        audio = self._grab()
        t0 = time.monotonic()
        with self.part_lock:
            start = self.busy_cut or self.part_at   # skip a piece still being read
            before = " ".join(self.parts)
        try:
            _, text = self._text(FINAL_MODEL, audio[start:], beam=BEAM, before=before)
        except Exception:
            log.exception("final text")
            text = ""
        if self.chunker is not None:
            self.chunker.join()              # that piece finishes alongside the tail
        parts = list(self.parts)
        out = " ".join(p for p in parts + [text] if p).strip()
        log.info("final wait %.1f s, %d pieces", time.monotonic() - t0, len(parts) + 1)
        self.finished.emit(out)
