"""Mic mute key config (Dec 8). Only the key rules, the mic itself is never touched."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from notch import micmute as M  # noqa: E402


def test_default_and_custom():
    assert M.hotkey_combo({}) == "ctrl+alt+m"
    assert M.hotkey_combo({"mic_mute_hotkey": "Ctrl + Shift + K"}) == "ctrl+shift+k"
    assert M.hotkey_combo("not a dict") == "ctrl+alt+m"


def test_off_and_broken():
    for off in ("", "off", "None", None, False):
        assert M.hotkey_combo({"mic_mute_hotkey": off}) is None
    assert M.hotkey_combo({"mic_mute_hotkey": "ctrl+alt"}) is None        # no key
    assert M.hotkey_combo({"mic_mute_hotkey": "m"}) is None               # bare letter


def test_clashes_with_notch_keys():
    assert M.hotkey_combo({"mic_mute_hotkey": "alt+space"}, "alt+space") is None
    assert M.hotkey_combo({"mic_mute_hotkey": "ctrl+alt+m"}, "alt+m+ctrl") is None
    assert M.hotkey_combo({"mic_mute_hotkey": "ctrl+alt+y"}) is None      # allow a Claude ask
    assert M.hotkey_combo({"mic_mute_hotkey": "alt+ctrl+n"}) is None      # deny a Claude ask
    assert M.hotkey_combo({"mic_mute_hotkey": "ctrl+alt+m"}, "alt+space") == "ctrl+alt+m"


def test_pretty():
    assert M.pretty("ctrl+alt+m") == "Ctrl+Alt+M"
    assert M.pretty("win+shift+space") == "Win+Shift+Space"
