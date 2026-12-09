"""Frosted glass behind the notch (Marcus Dec 8, picked option A).

The notch cannot see the windows behind it, so it frosts the desktop wallpaper
instead, the same trick Windows Mica uses. The wallpaper is scaled to the
screen the way Windows shows it, shrunk hard and grown back (a cheap wide
blur), and given a colour boost. Built once, rebuilt when the wallpaper
changes.

Live glass (Marcus Dec 8, "show whatever is on my screen"). The notch is
already left out of screen captures (WDA_EXCLUDEFROMCAPTURE, Dec 4), so a
plain screen grab of its own rectangle shows only what is behind it. LiveGrab
does that on its own thread, about 30 times a second, because each grab waits
about 16 ms for the screen to redraw. The wallpaper stays as the fallback.
"""
import ctypes
import logging
import os
import threading
import time
import winreg
from ctypes import wintypes as W
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap

log = logging.getLogger("notch")

SPI_GETDESKWALLPAPER = 0x0073
BLUR_DIV = 14        # wallpaper shrunk to 1/14 of the screen width, clearer Apple style blur
KEEP_DIV = 4         # kept at 1/4 screen size, painting scales it up smoothly
SATURATE = 1.8       # colour boost, like CSS saturate(180%)
BRIGHTEN = 1.08      # a touch brighter, like CSS brightness(108%)


def wallpaper_path():
    """Path of the current wallpaper file, or None for a plain colour."""
    buf = ctypes.create_unicode_buffer(520)
    try:
        ctypes.windll.user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, 520, buf, 0)
    except Exception:
        pass
    p = buf.value
    if p and os.path.isfile(p):
        return p
    t = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Themes/TranscodedWallpaper"
    return str(t) if t.is_file() else None


def wallpaper_style():
    """Windows fit mode, 2 stretch, 6 fit, 10 fill, 22 span, 0 centre or tile."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as k:
            return int(winreg.QueryValueEx(k, "WallpaperStyle")[0])
    except Exception:
        return 10


def background_colour():
    """Plain desktop colour, used when there is no wallpaper picture."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Colors") as k:
            r, g, b = (int(v) for v in winreg.QueryValueEx(k, "Background")[0].split())
            return QColor(r, g, b)
    except Exception:
        return QColor(30, 34, 44)


def key():
    """Changes whenever the wallpaper does, cheap enough for a 30 s timer."""
    p = wallpaper_path()
    try:
        m = os.path.getmtime(p) if p else 0
    except OSError:
        m = 0
    return (p, m, wallpaper_style())


def saturate(img, amount=SATURATE):
    """Colour boost on a small image, in place of CSS saturate()."""
    import numpy as np
    img = img.convertToFormat(QImage.Format_RGB32)
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w, :3]
    a = a.astype(np.float32)
    grey = (a[..., 0] * 0.114 + a[..., 1] * 0.587 + a[..., 2] * 0.299)[..., None]   # BGR order
    out = np.clip((grey + (a - grey) * amount) * BRIGHTEN, 0, 255).astype(np.uint8)
    full = np.full((h, w, 4), 255, np.uint8)
    full[..., :3] = out
    res = QImage(full.tobytes(), w, h, w * 4, QImage.Format_RGB32)
    return res.copy()


def build(size: QSize):
    """Blurred wallpaper for a screen of this logical size, as a QPixmap at
    1/KEEP_DIV size. Returns (pixmap, scale) where scale maps screen pixels
    to pixmap pixels, or (None, 1) if nothing could be made."""
    W, H = max(1, size.width()), max(1, size.height())
    path = wallpaper_path()
    img = QImage(path) if path else QImage()
    if img.isNull():
        img = QImage(W, H, QImage.Format_RGB32)
        img.fill(background_colour())
    else:
        style = wallpaper_style()
        if style == 2:            # stretch
            img = img.scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        else:                     # fill, and the rest treated as fill
            img = img.scaled(W, H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            img = img.copy((img.width() - W) // 2, (img.height() - H) // 2, W, H)
    sw, sh = max(8, W // BLUR_DIV), max(5, H // BLUR_DIV)
    small = img.scaled(sw, sh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.scaled(max(8, sw // 2), max(5, sh // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    try:
        small = saturate(small)
    except Exception:
        log.exception("glass saturate")
    kw, kh = max(16, W // KEEP_DIV), max(9, H // KEEP_DIV)
    mid = small.scaled(kw // 2, kh // 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    big = mid.scaled(kw, kh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return QPixmap.fromImage(big), kw / W


# ---- live glass, what is on screen behind the notch (Dec 8) -------------
LIVE_BLOCK = 7       # one blur pixel per 7 screen pixels, the clearer "more glossy" look
LIVE_FPS = 30


class _BIH(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG),
                ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


def grab_small(x, y, w, h, sw, sh):
    """Screen rectangle (physical pixels) shrunk to sw x sh, as a QImage.
    Windows that opted out of capture, the notch itself, are not in it."""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    sdc = u.GetDC(0)
    mdc = g.CreateCompatibleDC(sdc)
    bi = _BIH(ctypes.sizeof(_BIH), sw, -sh, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    bmp = g.CreateDIBSection(mdc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
    img = None
    if bmp and bits.value:
        old = g.SelectObject(mdc, bmp)
        g.SetStretchBltMode(mdc, 4)           # HALFTONE, averages instead of skipping
        g.SetBrushOrgEx(mdc, 0, 0, None)
        if g.StretchBlt(mdc, 0, 0, sw, sh, sdc, x, y, w, h, 0x00CC0020):
            buf = ctypes.string_at(bits.value, sw * sh * 4)
            img = QImage(buf, sw, sh, sw * 4, QImage.Format_RGB32).copy()
        g.SelectObject(mdc, old)
        g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(0, sdc)
    return img


def luminance(img):
    """Brightness of each pixel of a small image, 0 black to 1 white, as a numpy grid."""
    import numpy as np
    img = img.convertToFormat(QImage.Format_RGB32)
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w, :3]
    a = a.astype(np.float32) / 255.0
    return a[..., 0] * 0.0722 + a[..., 1] * 0.7152 + a[..., 2] * 0.2126   # BGR order


def brightness(lum, rect):
    """Average brightness under a window rect (logical x, y, w, h), or None."""
    if not lum:
        return None
    grid, (lw, lh) = lum
    gh, gw = grid.shape
    x0 = max(0, min(gw - 1, int(rect[0] / lw * gw)))
    y0 = max(0, min(gh - 1, int(rect[1] / lh * gh)))
    x1 = max(x0 + 1, min(gw, int((rect[0] + rect[2]) / lw * gw + 0.999)))
    y1 = max(y0 + 1, min(gh, int((rect[1] + rect[3]) / lh * gh + 0.999)))
    return float(grid[y0:y1, x0:x1].mean())


class LiveGrab(threading.Thread):
    """Keeps a blurred picture of what is behind the notch window. The UI
    thread sets .rect (physical x, y, w, h) and .logical (window w, h), and
    reads .frame, a (QImage, scale) pair, scale mapping window pixels to it."""

    def __init__(self):
        super().__init__(daemon=True, name="glass-live")
        self.rect = None
        self.logical = None
        self.on = threading.Event()
        self.frame = None
        self.lum = None        # (brightness grid 0 to 1, window size), for the auto flip
        self.count = 0
        self.fails = 0

    def run(self):
        while True:
            self.on.wait()
            t = time.monotonic()
            r, lg = self.rect, self.logical
            if r and lg:
                try:
                    x, y, w, h = r
                    sw, sh = max(4, w // LIVE_BLOCK), max(3, h // LIVE_BLOCK)
                    small = grab_small(x, y, w, h, sw, sh)
                    if small is None:
                        raise OSError("grab failed")
                    small = small.scaled(max(4, sw // 2), max(3, sh // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    self.lum = (luminance(small), lg)
                    small = saturate(small)
                    kw, kh = max(8, lg[0] // KEEP_DIV), max(4, lg[1] // KEEP_DIV)
                    mid = small.scaled(max(4, kw // 2), max(3, kh // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    big = mid.scaled(kw, kh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    self.frame = (big, kw / lg[0])
                    self.count += 1
                    if self.count == 1:
                        log.info("glass live, first frame %dx%d from %s", w, h, r)
                    self.fails = 0
                except Exception:
                    self.fails += 1
                    if self.fails == 1:
                        log.exception("glass live grab")
                    if self.fails > 5:
                        self.frame = None
                        time.sleep(1.0)
            time.sleep(max(0.0, 1.0 / LIVE_FPS - (time.monotonic() - t)))
