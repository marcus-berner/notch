"""Dictation captions (step 5). Live captions local (tiny.en), final text from Groq, medium.en as the local fallback.

Keys (same as Granola had, Marcus Dec 4, he removes them from Granola):
  hold Ctrl+Win            talk, release to finish
  Ctrl+Win, then Space     lock on, hands free
  Ctrl+Win again           finish a locked take
Any other key while holding (Ctrl+Win+Left and so on) cancels the take and
goes through to Windows as normal.

Captions only for now: words show live in the notch, the clean text goes to the
clipboard at the end. Typing into apps is step 6, behind a switch."""
import ctypes
import io
import json
import logging
import os
import urllib.request
import uuid
import wave
import threading
import time
from ctypes import wintypes
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QObject, Signal

from . import areas, words

log = logging.getLogger("notch")
ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
RATE = 16000
LIVE_MODEL, FINAL_MODEL = "tiny.en", "medium.en"   # tiny reads live twice as fast as base, Groq does the real text (Dec 10)
MIN_TAKE = 0.35            # seconds, shorter holds are treated as a slip
LIVE_EVERY = 0.35          # seconds between live caption updates (was 0.6, Dec 10)
LIVE_WINDOW = 5.0          # live captions re-read about this many seconds at most (was 12)
LOCK_AFTER = 2.0           # words older than this lock in and stop changing
CHUNK_MIN = 5.0            # seconds of speech before the accurate model reads a piece early
QUIET = 0.25               # seconds of quiet that count as a pause to cut at
BEAM = 2                   # search width for the accurate model, 2 is near 5 quality, much faster
HINT = areas.dictation_hint()   # names dictation should spell right, from capture_config.json (Dec 8)
# Dec 10 fixes, Marcus: "thank you" on silence, start and end cut off, long takes losing parts
TAIL = 0.4                 # seconds the mic keeps going after he lets go, the last word was cut
PAD = 0.3                  # seconds of silence added both ends, Whisper drops a first word that starts at once
MIN_SPEECH = 0.3           # seconds of speech needed, less is silence and never pasted
PIECE_MAX = 25.0           # long takes go to Groq in pieces of at most this, cut at pauses
SPLIT_OVER = 28.0          # takes longer than this are split
FINAL_IDLE = 600           # medium.en loads only when needed, freed after 10 min unused (Marcus Dec 10, saves ~850 MB)
GROQ_TRIES = 2             # one retry, Groq drops are mostly broken connections (Marcus Dec 10)

ENV = ROOT / ".env"         # GROQ_API_KEY=... (cloud text, Marcus picked Groq Dec 4)
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"


def groq_key():
    try:
        for line in ENV.read_text("utf-8").splitlines():
            if line.strip().startswith("GROQ_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"') or None
    except Exception:
        pass
    return os.environ.get("GROQ_API_KEY") or None


def _rms(a):
    win = int(0.03 * RATE)
    n = len(a) // win
    return np.sqrt((a[: n * win].reshape(n, win) ** 2).mean(axis=1)) if n else np.zeros(0)


def noise_floor(a):
    r = _rms(a)
    return max(0.006, float(np.percentile(r, 15)) * 2.5) if len(r) else 0.006


def speech_secs(a, floor=None):
    """Seconds of the take loud enough to be talking, against the room's own noise.
    floor comes from the whole take when checking a short part of it."""
    r = _rms(a)
    if not len(r):
        return 0.0
    floor = noise_floor(a) if floor is None else floor
    return float((r > floor).sum()) * 0.03


def split(a, most=PIECE_MAX, over=SPLIT_OVER):
    """Long takes cut at the quietest moment 15 to 25 s into each piece.
    Whisper skips whole sentences when one request runs long (Dec 10)."""
    win, out, lo = int(QUIET * RATE), [], 0
    while len(a) - lo > over * RATE:
        s, e = lo + int(15 * RATE), lo + int(most * RATE)
        k = (e - s) // win
        rms = np.sqrt((a[s: s + k * win].reshape(k, win) ** 2).mean(axis=1))
        cut = s + int((int(np.argmin(rms)) + 0.5) * win)
        out.append((lo, cut))
        lo = cut
    out.append((lo, len(a)))
    return out


def padded(a):
    z = np.zeros(int(PAD * RATE), np.float32)
    return np.concatenate([z, a.astype(np.float32), z])


def groq_retry(audio, key, prompt=None, check=None, tries=None):
    """groq_text with one retry on a dropped connection or a server error.
    A 4xx (bad key, bad request) fails at once, a retry cannot fix it."""
    import urllib.error
    tries = tries or GROQ_TRIES
    for i in range(tries):
        try:
            return groq_text(audio, key, prompt, check)
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == tries - 1:
                raise
            log.warning("groq %s, retrying", e.code)
        except Exception as e:
            if i == tries - 1:
                raise
            log.warning("groq dropped, retrying: %s", e)
        time.sleep(0.3)


def groq_text(audio, key, prompt=None, check=None):
    """One piece to Groq, about half a second. Raises on any error.
    Segments Whisper itself marks as likely silence are left out."""
    prompt = HINT if prompt is None else prompt
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    b = uuid.uuid4().hex
    body = io.BytesIO()
    for k, v in (("model", GROQ_MODEL), ("language", "en"), ("prompt", prompt),
                 ("response_format", "verbose_json"), ("temperature", "0")):
        body.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    body.write((f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="take.wav"\r\n'
                f'Content-Type: audio/wav\r\n\r\n').encode())
    body.write(buf.getvalue())
    body.write(f'\r\n--{b}--\r\n'.encode())
    req = urllib.request.Request(GROQ_URL, data=body.getvalue(), headers={
        "Authorization": "Bearer " + key, "Content-Type": f"multipart/form-data; boundary={b}",
        "User-Agent": "notch"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return heard_text(json.loads(r.read().decode("utf-8")), audio, check)


def heard_text(res, audio=None, check=None):
    """Text from a Groq answer, minus the bits that are probably silence.
    A "Thank you" or "Thanks for watching" is kept only if he was really
    talking at that moment (Marcus Dec 10, "says thank you a ton").
    check(audio_span) gives a second model's reading of a ghost moment. Groq
    swapped his real last words for "Thank you" (Dec 10), so the second
    reading wins unless it also hears a ghost."""
    segs = res.get("segments")
    if not segs:
        t = res.get("text", "").strip()
        return "" if words.ghost(t) and audio is not None and speech_secs(audio) < 0.6 else t
    keep = []
    floor = noise_floor(audio) if audio is not None else None
    for s in segs:
        p, t = float(s.get("no_speech_prob", 0) or 0), s.get("text", "").strip()
        lp = float(s.get("avg_logprob", 0) or 0)
        if (p > 0.6 and lp < -1.0) or (p > 0.5 and words.ghost(t)):   # Whisper's own silence rule
            continue
        if words.ghost(t) and audio is not None:
            lo = max(0, int(float(s.get("start", 0)) * RATE))
            hi = min(len(audio), int(float(s.get("end", 0)) * RATE) + 1)
            if speech_secs(audio[lo:hi], floor) < 0.4:       # said over silence, a ghost
                continue
            if check is not None:
                pad = int(0.3 * RATE)
                try:
                    alt = (check(audio[max(0, lo - pad):min(len(audio), hi + pad)]) or "").strip()
                except Exception:
                    log.exception("ghost check")
                    alt = None
                if alt is not None and not words.ghost(alt) and "thank" not in alt.lower():
                    log.info("ghost check, groq %r, local %r", t, alt)
                    t = alt
        keep.append(t)
    return " ".join(t for t in keep if t).strip()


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
        self.final_lock = threading.Lock()
        self.final_used, self.final_busy = 0.0, 0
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
            self.models[LIVE_MODEL] = self._make(WhisperModel, LIVE_MODEL)
            log.info("dictation models ready")
        except Exception:
            log.exception("dictation model load")
        threading.Thread(target=self._free_loop, daemon=True).start()

    @staticmethod
    def _make(WhisperModel, name):
        kw = dict(device="cpu", compute_type="int8", download_root=str(MODELS),
                  cpu_threads=4 if name == LIVE_MODEL else 12)
        try:
            return WhisperModel(name, local_files_only=True, **kw)
        except Exception:                        # first run, download it
            return WhisperModel(name, **kw)

    def _final_model(self):
        """medium.en, loaded on first use (a few seconds), kept while in use."""
        with self.final_lock:
            self.final_used = time.monotonic()
            m = self.models.get(FINAL_MODEL)
            if m is None:
                try:
                    t0 = time.monotonic()
                    from faster_whisper import WhisperModel
                    m = self.models[FINAL_MODEL] = self._make(WhisperModel, FINAL_MODEL)
                    log.info("medium.en loaded in %.1f s", time.monotonic() - t0)
                except Exception:
                    log.exception("medium.en load")
            return m

    def _free_loop(self):
        """Frees medium.en after FINAL_IDLE seconds unused."""
        while True:
            time.sleep(60)
            with self.final_lock:
                if (FINAL_MODEL in self.models and not self.final_busy
                        and time.monotonic() - self.final_used > FINAL_IDLE):
                    self.models.pop(FINAL_MODEL, None)
                    log.info("medium.en freed after %d min unused", FINAL_IDLE // 60)

    def _text(self, name, audio, beam=1, before=""):
        if len(audio) < RATE * 0.3:
            return [], ""
        final = name == FINAL_MODEL
        if final:
            with self.final_lock:
                self.final_busy += 1             # never freed while reading
        try:
            m = (self._final_model() if final else self.models.get(name)) or self.models.get(LIVE_MODEL)
            if m is None:
                return [], ""
            prompt = getattr(self, "hint", HINT) + (" " + before[-200:] if before else "")   # last words keep pieces joined well
            segs, _ = m.transcribe(audio, language="en", beam_size=beam, initial_prompt=prompt,
                                   condition_on_previous_text=False, vad_filter=final)
            segs = list(segs)
            return segs, " ".join(s.text.strip() for s in segs).strip()
        finally:
            if final:
                with self.final_lock:
                    self.final_busy -= 1
                    self.final_used = time.monotonic()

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
        buf = []                         # this take's own audio, the tail of the last take cannot leak in
        with self.lock_audio:
            self.audio = buf
        self.parts, self.part_at, self.chunker, self.busy_cut = [], 0, None, None
        self.mic_after = None
        try:
            self.hint = words.hint(HINT)     # his word list, read fresh each take (Dec 10)
        except Exception:
            log.exception("word list")
            self.hint = HINT
        self.started.emit(False)
        threading.Thread(target=self._open_mic, args=(self.take, buf), daemon=True).start()

    def _open_mic(self, take, buf):
        import sounddevice as sd
        t0 = self.t_start

        def cb(data, frames, t, status):
            with self.lock_audio:
                if not buf:
                    self.mic_after = time.monotonic() - t0
                buf.append(data[:, 0].copy())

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
        self.key = groq_key()
        if not self.key:                     # local only: read pieces early to save time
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

    def _grab(self, buf=None):
        with self.lock_audio:
            a = self.audio if buf is None else buf
            return np.concatenate(a) if a else np.zeros(0, np.float32)

    def _live(self, take):
        """Live captions (faster, Dec 10). Only the newest few seconds are re-read.
        Words older than LOCK_AFTER are locked and never change again, so the
        line stops jumping and each read stays short."""
        done_text, done_at, shown = "", 0, ""    # locked words, where they end, last caption
        m = self.models.get(LIVE_MODEL)
        while self.active and self.take == take:
            t0 = time.monotonic()
            a = self._grab()[done_at:]
            if m is None or len(a) < RATE * 0.3:
                time.sleep(LIVE_EVERY)
                m = self.models.get(LIVE_MODEL)
                continue
            try:
                prompt = self.hint + (" " + done_text[-200:] if done_text else "")
                segs, _ = m.transcribe(a, language="en", beam_size=1, initial_prompt=prompt,
                                       condition_on_previous_text=False, word_timestamps=True,
                                       vad_filter=True)     # skips silence, where "thank you" comes from
                ws = [w for s in segs if not words.ghost(s.text) and s.no_speech_prob < 0.6
                      for w in (s.words or [])]
            except Exception:
                log.exception("live caption")
                time.sleep(LIVE_EVERY)
                continue
            if not (self.active and self.take == take):
                break
            secs = len(a) / RATE
            if secs > LIVE_WINDOW:               # lock words that ended well before now
                old = [w for w in ws if w.end < secs - LOCK_AFTER]
                if old:
                    done_text = (done_text + "".join(w.word for w in old)).strip()
                    done_at += int(old[-1].end * RATE)
                    ws = ws[len(old):]
            text = (done_text + " " + "".join(w.word for w in ws).strip()).strip()
            if text and text != shown:
                shown = text
                self.caption.emit(text)
            time.sleep(max(0.05, LIVE_EVERY - (time.monotonic() - t0)))

    def _stop(self, cancel):
        self.active, self.lock, self.stop_next = False, False, False
        stream, self.stream = self.stream, None
        short = time.monotonic() - self.t_start < MIN_TAKE
        if cancel or short:
            threading.Thread(target=self._close, args=(stream,), daemon=True).start()
            self.finished.emit("")
            return
        self.caption.emit("Finishing...")
        threading.Thread(target=self._final, args=(stream, self.audio), daemon=True).start()

    def _clean(self, text, heard):
        """His fixes in, and Whisper's "Thank you" on near silence out."""
        try:
            text = words.fix(text)
        except Exception:
            log.exception("word fixes")
        if heard < 1.5 and words.ghost(text):
            log.info("dropped %r, only %.1f s of speech", text, heard)
            return ""
        return text

    def _groq(self, audio, key):
        """Short takes in one request, long ones in pieces sent together, joined in order."""
        pieces = [audio[lo:hi] for lo, hi in split(audio)]
        floor = noise_floor(audio)
        pieces = [p for p in pieces if speech_secs(p, floor) >= MIN_SPEECH] or [audio]   # silent pieces make ghosts
        hint = getattr(self, "hint", HINT)

        def check(a):                        # medium.en hears a "Thank you" moment again
            return self._text(FINAL_MODEL, a, beam=BEAM)[1]   # loads medium.en if needed
        if len(pieces) == 1:
            return groq_retry(padded(audio), key, hint, check), 1
        with ThreadPoolExecutor(max_workers=4) as ex:
            texts = list(ex.map(lambda p: groq_retry(padded(p), key, hint, check), pieces))
        return " ".join(t for t in texts if t).strip(), len(pieces)

    def _final(self, stream, buf):
        if stream is not None:
            time.sleep(TAIL)                 # keep the last word, he lets go as he says it
        self._close(stream)
        audio = self._grab(buf)
        t0 = time.monotonic()
        try:                                 # last take only, overwritten, so a bad paste can be checked
            with wave.open(str(words.FILE.parent / "last_take.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        except Exception:
            log.exception("save last take")
        heard = speech_secs(audio)
        log.info("take %.1f s, speech %.1f s, mic opened after %s s", len(audio) / RATE, heard,
                 "%.2f" % self.mic_after if self.mic_after is not None else "?")
        if heard < MIN_SPEECH:                # nothing said, never paste "Thank you"
            self.finished.emit("")
            return
        key = getattr(self, "key", None)
        if key:
            try:
                text, n = self._groq(audio, key)
                log.info("final wait %.1f s, groq, %d piece(s)", time.monotonic() - t0, n)
                self.finished.emit(self._clean(text, heard))
                return
            except Exception as e:
                log.warning("groq failed, using local: %s", e)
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
        self.finished.emit(self._clean(out, heard))
