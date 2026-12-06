"""Week tracker sorting tests. Run from the notch folder with  python -m pytest tests"""
from datetime import date

from notch.week import classify, week_start

WORDS = {"work": ["client", "deck"], "school": ["midterm"]}


def test_title_words_pick_the_area():
    assert classify("code.exe", "ui.py - notch - Visual Studio Code") == "ai"
    assert classify("chrome.exe", "Quercus - Course home - Google Chrome") == "courses"


def test_config_words_count_too():
    assert classify("powerpnt.exe", "Client deck v3 - PowerPoint", WORDS) == "work"
    assert classify("chrome.exe", "Midterm review - Google Chrome", WORDS) == "school"


def test_title_beats_app():
    # a study video on YouTube still counts as study, not a break
    assert classify("chrome.exe", "CFA practical skills module 2 - YouTube") == "cfa"
    assert classify("chrome.exe", "Lofi beats - YouTube") == "break"


def test_app_fallbacks():
    assert classify("outlook.exe", "Calendar") == "comms"
    assert classify("spotify.exe", "Spotify Premium") == "break"
    assert classify("notepad.exe", "Untitled - Notepad") == "other"


def test_lock_screen_and_empty_do_not_count():
    assert classify("lockapp.exe", "Windows Default Lock Screen") is None
    assert classify("", "") is None


def test_week_starts_monday():
    assert week_start(date(2026, 12, 5)) == date(2026, 11, 30)
    assert week_start(date(2026, 11, 30)) == date(2026, 11, 30)


def test_shift_words():
    assert classify("chrome.exe", "Events assistant shift schedule") == "events"
    assert classify("chrome.exe", "Sat shift swap") == "events"
    assert classify("code.exe", "night shift log - Visual Studio Code") != "events"
    assert classify("chrome.exe", "shift+enter shortcut") != "events"
