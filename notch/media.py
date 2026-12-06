"""Spotify through Windows media controls. No Spotify key needed.
Checks once a second on its own thread, sends changes to the notch."""
import asyncio
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("notch")
PLAYING = 4  # Windows playback status number for playing


class Media(QObject):
    changed = Signal(object)   # dict or None when Spotify is not open

    def __init__(self):
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.session = None
        self.out = None
        threading.Thread(target=self._thread, daemon=True).start()

    # ---- buttons, called from the notch ----------------------------------
    def control(self, name):
        asyncio.run_coroutine_threadsafe(self._control(name), self.loop)

    async def _control(self, name):
        s = self.session
        if s is None:
            return
        try:
            if name == "playpause":
                await s.try_toggle_play_pause_async()
            elif name == "next":
                await s.try_skip_next_async()
            elif name == "prev":
                await s.try_skip_previous_async()
            elif name == "shuffle":
                await self.shuf.toggle()
            elif name == "repeat":
                from winrt.windows.media import MediaPlaybackAutoRepeatMode as R
                cur = s.get_playback_info().auto_repeat_mode
                cur = 0 if cur is None else int(cur)
                nxt = {0: R.LIST, 2: R.TRACK, 1: R.NONE}[cur]   # off, all, one, off
                await s.try_change_auto_repeat_mode_async(nxt)
            for wait in (0.1, 0.25, 0.4):      # catch the change as soon as Spotify reports it
                await asyncio.sleep(wait)
                await self._read(force=False)
            await asyncio.sleep(0.5)
            await self._read(force=True)       # truth check in case the press did nothing
        except Exception:
            log.exception("media control %s", name)

    # ---- reading ----------------------------------------------------------
    def _thread(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._run())

    async def _run(self):
        from winrt.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Manager
        self.mgr = await Manager.request_async()
        self.shuf = Shuffle()
        self.last = None
        self.key = None
        self.art = None
        while True:
            try:
                # a read can hang while Spotify is still starting, give up and retry (Dec 4)
                await asyncio.wait_for(self._read(), timeout=3)
            except asyncio.TimeoutError:
                log.warning("media read timed out, retrying")
                self.key = None
            except Exception:
                log.exception("media read")
            await asyncio.sleep(0.4)   # was 1 s, songs changed in Spotify show faster

    def _pick(self):
        for s in self.mgr.get_sessions():
            if "spotify" in (s.source_app_user_model_id or "").lower():
                return s
        return None

    async def _read(self, force=False):
        s = self._pick()
        self.session = s
        if s is None:
            out = None
        else:
            p = await s.try_get_media_properties_async()
            info = s.get_playback_info()
            playing = int(info.playback_status) == PLAYING
            c = info.controls
            key = (p.title, p.artist)
            if key != self.key:
                self.key = key
                self.art = await self._thumb(p.thumbnail)
            rep = info.auto_repeat_mode
            out = {"title": p.title or "", "artist": p.artist or "",
                   "playing": playing, "art": self.art,
                   "shuffle": self.shuf.state(bool(info.is_shuffle_active)),   # 0, 1 or 2
                   "repeat": 0 if rep is None else int(rep),
                   "can_shuffle": bool(c.is_shuffle_enabled),
                   "can_repeat": bool(c.is_repeat_enabled)}
        sig = None if out is None else (out["title"], out["artist"], out["playing"], id(out["art"]),
                                         out["shuffle"], out["repeat"], out["can_shuffle"],
                                         out["can_repeat"])
        self.out = out
        if sig != self.last or force:
            self.last = sig
            self.changed.emit(out)

    async def _thumb(self, ref):
        if ref is None:
            return None
        try:
            from winrt.windows.storage.streams import Buffer, InputStreamOptions
            st = await ref.open_read_async()
            buf = Buffer(st.size)
            await st.read_async(buf, st.size, InputStreamOptions.READ_AHEAD)
            return bytes(buf)
        except Exception:
            log.exception("cover art")
            return None


class _Uia:
    """One helper thread's UI Automation objects. A fresh one is made when the
    old thread freezes, so a stuck thread never shares objects with a new one."""

    def __init__(self):
        self.uia = None
        self.btn = None
        self.miss_at = 0.0     # last failed search, retry after 5 s

    def _setup(self):
        if self.uia is None:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as UIA
            self.UIA = UIA
            self.uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)

    def _window(self):
        import ctypes
        from ctypes import wintypes
        import psutil
        u = ctypes.windll.user32
        pids = {p.pid for p in psutil.process_iter(["name"])
                if (p.info["name"] or "").lower() == "spotify.exe"}
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0:
                found.append(h)
            return True

        u.EnumWindows(each, 0)
        return found[0] if found else None

    def _find(self):
        """The player bar shuffle button, cached until it stops answering."""
        if self.btn is not None:
            try:
                if "huffle" in (self.btn.CurrentName or ""):
                    return self.btn
            except Exception:
                pass
            self.btn = None
        if time.monotonic() - self.miss_at < 5:
            return None
        self.miss_at = time.monotonic()
        self._setup()
        h = self._window()
        if h is None:
            return None
        UIA = self.UIA
        cond = self.uia.CreatePropertyCondition(UIA.UIA_ControlTypePropertyId,
                                                UIA.UIA_ButtonControlTypeId)
        els = self.uia.ElementFromHandle(h).FindAll(UIA.TreeScope_Descendants, cond)
        for i in range(els.Length):
            e = els.GetElement(i)
            n = (e.CurrentName or "")
            if n.startswith(("Enable Shuffle", "Enable Smart Shuffle", "Disable Smart Shuffle",
                             "Disable Shuffle")):
                self.btn = e
                self.miss_at = 0.0
                return e
        return None

    def name(self):
        try:
            b = self._find()
            return (b.CurrentName or "") if b is not None else None
        except Exception:
            self.btn = None
            return None

    def toggle(self):
        """Click once, return the new button name, or None with no Spotify window."""
        if self.name() is None:
            return None
        b = self._find()
        b.GetCurrentPattern(self.UIA.UIA_InvokePatternId).QueryInterface(
            self.UIA.IUIAutomationInvokePattern).Invoke()
        return self.name()


class Shuffle:
    """Spotify's shuffle through Windows accessibility (UI Automation).
    Spotify ignores "shuffle on" from Windows media controls and reports plain
    shuffle as off (only Smart Shuffle reads as on), found Dec 4. So the notch
    reads and clicks Spotify's own shuffle button in the background, no window
    flash. Button names cycle "Enable Shuffle" (off), "Enable Smart Shuffle"
    (shuffle on), "Disable Smart Shuffle" (smart on).

    Fix Dec 6. The accessibility calls run on their own helper thread, never on
    the media thread. A call can freeze while Spotify starts or restarts, and
    that froze the song reader too, so the notch showed "Nothing playing".
    Now a frozen helper is dropped after STUCK seconds and a new one starts."""

    STUCK = 5.0

    def __init__(self):
        self._fresh()

    def _fresh(self):
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="shuffle")
        self.w = _Uia()
        self.fut = None
        self.fut_at = 0.0
        self.cached = None

    def _reset(self):
        log.warning("shuffle helper froze, starting a new one")
        self.pool.shutdown(wait=False, cancel_futures=True)
        self._fresh()

    def state(self, fallback):
        """0 off, 1 shuffle, 2 Smart Shuffle. Never waits, uses the last answer."""
        now = time.monotonic()
        if self.fut is not None and self.fut.done():
            try:
                self.cached = self.fut.result()
            except Exception:
                self.cached = None
            self.fut = None
        if self.fut is None and now - self.fut_at > 0.4:
            self.fut, self.fut_at = self.pool.submit(self.w.name), now
        elif self.fut is not None and now - self.fut_at > self.STUCK:
            self._reset()
        n = self.cached
        if n is None:
            return 1 if fallback else 0
        if n.startswith("Disable Smart Shuffle"):
            return 2
        # "Enable Smart Shuffle", and since Dec 6 "Disable Shuffle for <playlist>", mean shuffle on
        return 0 if n.startswith("Enable Shuffle") else 1

    async def toggle(self):
        """One press, one step of Spotify's own cycle, off, shuffle, Smart
        Shuffle, off (Marcus Dec 4). Spotify ignores clicks under about 1 s apart."""
        try:
            fut = self.pool.submit(self.w.toggle)
            n = await asyncio.wait_for(asyncio.wrap_future(fut), timeout=self.STUCK)
            if n is None:
                log.info("shuffle, no Spotify window found")
                return
            self.cached = n
            log.info("shuffle, now %s", n)
        except asyncio.TimeoutError:
            self._reset()
        except Exception:
            log.exception("shuffle toggle")


class Volume:
    """Spotify's own volume in the Windows mixer (not the whole PC)."""

    def _vol(self):
        from pycaw.pycaw import AudioUtilities
        for ses in AudioUtilities.GetAllSessions():
            if ses.Process and ses.Process.name().lower() == "spotify.exe":
                return ses.SimpleAudioVolume
        return None

    def get(self):
        try:
            v = self._vol()
            return None if v is None else float(v.GetMasterVolume())
        except Exception:
            log.exception("volume get")
            return None

    def set(self, level):
        try:
            v = self._vol()
            if v is not None:
                v.SetMasterVolume(max(0.0, min(1.0, float(level))), None)
        except Exception:
            log.exception("volume set")
