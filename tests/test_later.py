"""Send later (Dec 6). Times, the typed line, the queue and the reply cut."""
import json
from datetime import datetime

import pytest

from notch import later as L

NOW = datetime(2026, 12, 6, 23, 20)      # a Sunday night


def test_quick_times():
    assert L.quick_time(0, NOW) == datetime(2026, 12, 7, 0, 20)
    assert L.quick_time(1, NOW) == datetime(2026, 12, 7, 8, 0)
    assert L.quick_time(2, NOW) == datetime(2026, 12, 7, 9, 5)
    assert L.quick_time(3, NOW) == datetime(2026, 12, 7, 19, 0)
    assert L.quick_time(4, NOW) == datetime(2026, 12, 7, 9, 0)
    assert L.quick_time(4, datetime(2026, 12, 4, 10, 0)) == datetime(2026, 12, 7, 9, 0)   # Fri to Mon
    assert L.quick_time(5, NOW) is None


@pytest.mark.parametrize("text,when,rest", [
    ("draft the the client follow up fri 3pm", datetime(2026, 12, 11, 15, 0), "draft the the client follow up"),
    ("recheck the paper in 2 hours", datetime(2026, 12, 7, 1, 20), "recheck the paper"),
    ("sort files at 7am", datetime(2026, 12, 7, 7, 0), "sort files"),
    ("dec 9 10:30 am check RSVPs", datetime(2026, 12, 9, 10, 30), "check RSVPs"),
    ("tmrw check the recap", datetime(2026, 12, 7, 8, 0), "check the recap"),
])
def test_typed_time(text, when, rest):
    t, r = L.typed_time(text, NOW)
    assert t == when
    assert r == rest


def test_no_typed_time():
    t, r = L.typed_time("draft the the client follow up on the tools", NOW)
    assert t is None and r == "draft the the client follow up on the tools"


def test_fmt_when():
    assert L.fmt_when(datetime(2026, 12, 7, 9, 5), NOW) == "Mon 9:05 am"
    assert L.fmt_when(datetime(2026, 12, 6, 23, 45), NOW) == "today 11:45 pm"
    assert L.fmt_when(datetime(2026, 12, 20, 15, 0), NOW) == "Sun Dec 20, 3 pm"


def test_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "JOBS", tmp_path / "later")
    monkeypatch.setattr(L, "TERMS", tmp_path / "terms")
    a = L.new_job("first job", datetime(2026, 12, 6, 23, 0))
    b = L.new_job("later job", datetime(2026, 12, 8, 9, 0), "abc", "AI brief")
    assert [j["id"] for j in L.due(NOW)] == [a["id"]]
    L.update(a["id"], status="done", finished="2026-12-06T23:30:00")
    out = L.lists(NOW)
    assert [j["id"] for j in out["waiting"]] == [b["id"]] and out["count"] == 1
    assert [j["id"] for j in out["done"]] == [a["id"]]
    assert b["session"] == "abc" and a["session"] == ""
    L.update(b["id"], status="cancelled")
    assert L.lists(NOW)["waiting"] == []
    assert L.load(b["id"])["status"] == "cancelled"        # kept, never deleted


def test_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "TERMS", tmp_path)
    (tmp_path / "s1.json").write_text(json.dumps({"status": "working", "t": 1000}))
    (tmp_path / "s2.json").write_text(json.dumps({"status": "done", "t": 1000}))
    assert L.busy("s1", now=1100)
    assert not L.busy("s1", now=1000 + L.BUSY_STALE + 1)     # left over file
    assert not L.busy("s2", now=1100)
    assert not L.busy("new") and not L.busy("missing")


def test_controller_later_line(tmp_path, monkeypatch):
    from notch.capture.controller import Capture
    c = Capture(log=lambda *_: None)
    c.chats_fn = lambda: [("sid1", "AI brief", "working")]
    got = {}
    c.later_cb = lambda text, when, sid, name, editing: got.update(text=text, when=when, sid=sid, name=name)
    c.open()
    c.insert("later draft the the client follow up")
    assert c.is_later()
    info = c.later_info(NOW)
    assert info["msg"] == "draft the the client follow up" and info["pick"] == 0 and not info["typed"]
    c.later_move(1)
    c.later_move(1)
    assert c.later_info(NOW)["pick"] == 2
    c.later_move(-3)
    assert c.later_info(NOW)["pick"] == 4        # wraps, Type a time is skipped
    c.later_chat_move(1)
    assert c.later_info(NOW)["chats"][c.later_info(NOW)["chat"]][0] == "sid1"
    assert c.submit() == "flash"
    assert got["sid"] == "sid1" and got["text"] == "draft the the client follow up"
    c.open()
    c.insert("later fri 3pm send it")
    info = c.later_info(NOW)
    assert info["typed"] and info["pick"] == 5 and info["when"] == datetime(2026, 12, 11, 15, 0)
    c.open()
    c.insert("later ")
    assert c.submit() == "" and c.error


def test_reply_cut():
    from email.message import EmailMessage
    from notch.mail import LATER_TAG, reply_text
    msg = EmailMessage()
    msg.set_content("Great, send it to the client\n\nOn Sun, Dec 6, 2026 Marcus wrote:\n> Done, draft ready\n")

    class FakeImap:
        def uid(self, *_):
            return "OK", [(b"1", msg.as_bytes())]

    assert reply_text(FakeImap(), b"1") == "Great, send it to the client"
    assert LATER_TAG.search("Re: Later, Draft it [L-1a2b3c4d]").group(1) == "1a2b3c4d"


def test_result_email_markdown():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "later_run", Path(__file__).resolve().parent.parent / "scripts" / "later_run.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    md = ("## Summary\nDraft saved in `01 Brain/Now.md` for **the client**.\n\n"
          "- first <item>\n- second\n\n1. one\n2. two\n\n```\nx < y\n```\nSee [doc](https://a.b/c)")
    h = R.md_to_html(md)
    assert "`" not in h and "**" not in h and "- first" not in h
    assert "<b>Summary</b>" in h and "<b>the client</b>" in h
    assert '<ul' in h and "<li>first &lt;item&gt;</li>" in h and "</ul>" in h
    assert '<ol' in h and "<li>two</li>" in h and "</ol>" in h
    assert "x &lt; y" in h and "<pre" in h
    assert '<a href="https://a.b/c">doc</a>' in h
    assert ">01 Brain/Now.md</span>" in h
    p = R.md_to_plain(md)
    assert "`" not in p and "**" not in p and "## " not in p and "- first <item>" in p
