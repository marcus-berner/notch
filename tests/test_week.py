"""Week tracker sorting tests. Run from the notch folder with  python -m pytest tests"""
from datetime import date

from notch.week import classify, week_start

WORDS = {"work": ["client", "deck"], "school": ["midterm"]}
# made-up title rules, the kind "title_rules" in capture_config.json holds (Dec 8)
RULES = [
    (r"\bstudy\b|practice exam|course home", "school"),
    (r"events assistant|(?<!night )\bshift\b(?! ?\+)", "events"),   # not Night Shift or shift+key
    (r"notch|claude|github|\bai\b", "ai"),
]


def test_title_words_pick_the_area():
    assert classify("code.exe", "ui.py - notch - Visual Studio Code", None, RULES) == "ai"
    assert classify("chrome.exe", "Stats 101 - Course home - Google Chrome", None, RULES) == "school"


def test_config_words_count_too():
    assert classify("powerpnt.exe", "Client deck v3 - PowerPoint", WORDS) == "work"
    assert classify("chrome.exe", "Midterm review - Google Chrome", WORDS) == "school"


def test_title_beats_app():
    # a study video on YouTube still counts as study, not a break
    assert classify("chrome.exe", "Practice exam walkthrough - YouTube", None, RULES) == "school"
    assert classify("chrome.exe", "Lofi beats - YouTube", None, RULES) == "break"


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
    assert classify("chrome.exe", "Events assistant shift schedule", None, RULES) == "events"
    assert classify("chrome.exe", "Sat shift swap", None, RULES) == "events"
    assert classify("code.exe", "night shift log - Visual Studio Code", None, RULES) != "events"
    assert classify("chrome.exe", "shift+enter shortcut", None, RULES) != "events"


def test_no_rules_no_personal_areas():
    # with no title rules the code alone knows only breaks, comms and other
    assert classify("code.exe", "ui.py - notch - Visual Studio Code") == "other"


def test_bad_rule_is_skipped():
    assert classify("chrome.exe", "Client deck", WORDS, [("([", "school")]) == "work"
