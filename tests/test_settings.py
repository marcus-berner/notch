"""Settings card pieces that need no window (Marcus Dec 6)."""
from datetime import date

from notch.capture.controller import Capture


def cap_with(cb):
    c = Capture(log=lambda *_: None)
    c.open()
    c.setting_cb = cb
    return c


def test_countdown_typed_in_capture_card():
    got = []
    c = cap_with(lambda k, d: got.append((k, d)) or "Countdown added")
    c.prefill("countdown Flight home dec 16")
    assert "Enter adds the countdown Flight home" in c.hint()
    assert c.rows() == []
    assert c.submit() == "flash"
    kind, data = got[0]
    assert kind == "countdown" and data["label"] == "Flight home"
    assert (data["date"].month, data["date"].day) == (12, 16)


def test_countdown_needs_a_date():
    c = cap_with(lambda k, d: "x")
    c.prefill("countdown Flight home")
    assert c.hint().startswith("Add a date")
    assert c.submit() == ""


def test_city_typed_and_not_found():
    c = cap_with(lambda k, d: None)
    c.city_slot = 0
    c.prefill("city Nowhereville")
    assert "weather city 1" in c.hint()
    assert c.submit() == ""
    assert c.error == "Could not find that city"


def test_plain_capture_unchanged_without_settings():
    c = Capture(log=lambda *_: None)
    c.open()
    c.prefill("countdown Flight home dec 16")    # no settings hook, so just a search
    assert c.setting_cmd() is None


def test_theme_swap_repaints_shared_colours():
    from notch import ui
    ui.use_theme("light")
    assert ui.BLACK.name() == "#f5f5f7" and ui.WHITE.name() == "#1c1c1e"
    assert ui.HEAT[4].name() == "#216e39"          # busy days dark in light mode
    assert ui.DOT["working"] is ui.GREEN           # dicts follow, same object
    ui.use_theme("dark")
    assert ui.BLACK.name() == "#000000" and ui.HEAT[4].name() == "#39d353"
