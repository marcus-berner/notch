"""Editing the Alt+Space line (Marcus Dec 8). Select words with Shift, Ctrl A,
a drag or a double click, then type over them or put a word in the middle."""
from notch.capture.controller import Capture


def cap(text, cursor=None):
    c = Capture.__new__(Capture)          # no config file, only the editing parts
    c.text, c.cursor, c.anchor = text, len(text) if cursor is None else cursor, None
    c._changed = lambda keep_area=False: None
    return c


def test_insert_a_word_in_the_middle():
    c = cap("email Tom about the deck")
    c.place(len("email Tom "))
    c.insert("today ")
    assert c.text == "email Tom today about the deck"


def test_shift_arrows_select_and_typing_replaces():
    c = cap("call the bank", cursor=len("call "))
    for _ in range(3):
        c.move(1, select=True)
    assert c.selected_text() == "the"
    c.insert("my")
    assert c.text == "call my bank" and c.selection() is None


def test_backspace_and_delete_remove_the_selection():
    c = cap("one two three")
    c.select_word(5)
    assert c.selected_text() == "two"
    c.backspace()
    assert c.text == "one  three"
    c = cap("one two three")
    c.select_all()
    c.delete()
    assert c.text == "" and c.cursor == 0


def test_arrow_without_shift_lands_on_the_edge():
    c = cap("abc def")
    c.place(0)
    c.place(3, select=True)
    c.move(1)
    assert c.cursor == 3 and c.selection() is None
    c.place(3)
    c.place(0, select=True)
    c.move(-1)
    assert c.cursor == 0


def test_ctrl_arrows_jump_words():
    c = cap("send the report", cursor=0)
    c.move(1, word=True)
    assert c.cursor == 4
    c.move(1, word=True, select=True)
    assert c.selected_text() == " the"
    c.move(0, end=True)
    c.move(-1, word=True)
    assert c.cursor == len("send the ")


def test_drag_select_and_cut():
    c = cap("later fix the notch tmrw 9am")
    c.place(6)
    c.place(9, select=True)
    assert c.selected_text() == "fix"
    assert c.cut() == "fix" and c.text == "later  the notch tmrw 9am"


def test_ctrl_delete_removes_next_word():
    c = cap("buy milk now", cursor=4)
    c.delete(word=True)
    assert c.text == "buy  now"
