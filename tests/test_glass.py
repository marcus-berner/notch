"""Frosted glass look (Marcus Dec 8, option A)."""
import sys

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)


def test_glass_colours_turn_see_through_and_back():
    from notch import ui
    ui.use_theme("dark")
    ui.set_glass(True)
    assert ui.FILL.alpha() < 60 and ui.EDGE.alpha() == 46
    ui.use_theme("light")
    assert ui.FILL.alpha() < 60 and ui.EDGE.red() == 255
    ui.set_glass(False)
    assert ui.FILL.alpha() == 255 and ui.FILL.name() == "#e5e5ea"
    ui.use_theme("dark")
    assert ui.FILL.name() == "#1c1c1e" and ui.EDGE.alpha() == 18


def test_build_gives_a_small_blurred_picture():
    from notch import glass
    pm, s = glass.build(QSize(1920, 1080))
    assert pm is not None and not pm.isNull()
    assert pm.width() == 480 and abs(s - 0.25) < 1e-6


def test_key_is_stable():
    from notch import glass
    assert glass.key() == glass.key()


def test_brightness_under_rect():
    import numpy as np
    from notch import glass
    grid = np.zeros((10, 20), np.float32)
    grid[:, 10:] = 1.0                       # right half white
    lum = (grid, (200, 100))
    assert glass.brightness(lum, (120, 10, 60, 40)) == 1.0
    assert glass.brightness(lum, (0, 10, 60, 40)) == 0.0
    assert abs(glass.brightness(lum, (50, 0, 100, 100)) - 0.5) < 0.01
    assert glass.brightness(None, (0, 0, 10, 10)) is None
