"""Chime and mouse buzz when Claude needs you, Dec 11."""
from types import SimpleNamespace as T

from notch import alert


def term(i, st):
    return T(id=i, status=st)


def test_new_needs_is_fresh():
    seen, new = alert.fresh(set(), [term("a", "needs"), term("b", "working")], [])
    assert seen == {"t:a"} and new


def test_same_needs_again_is_not_fresh():
    seen, _ = alert.fresh(set(), [term("a", "needs")], [])
    _, new = alert.fresh(seen, [term("a", "needs")], [])
    assert not new


def test_new_ask_is_fresh():
    _, new = alert.fresh({"t:a"}, [term("a", "needs")], [{"id": "x1"}])
    assert new


def test_no_ring_on_start_then_ring_once(monkeypatch):
    rings = []
    a = alert.Alerts({})
    monkeypatch.setattr(a, "fire", lambda test=False: rings.append(1))
    a.on_terminals([term("a", "needs")])        # already waiting at start
    assert rings == []
    a.on_terminals([term("a", "needs"), term("b", "needs")])
    a.on_terminals([term("a", "needs"), term("b", "needs")])
    assert rings == [1]


def test_buzz_writes_signal(tmp_path, monkeypatch):
    monkeypatch.setattr(alert, "DIR", tmp_path)
    monkeypatch.setattr(alert, "SIGNAL", tmp_path / "buzz.signal")
    alert.Alerts({"alert_sound": False, "alert_buzz": True}).fire()
    assert (tmp_path / "buzz.signal").exists()


def test_both_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(alert, "DIR", tmp_path)
    monkeypatch.setattr(alert, "SIGNAL", tmp_path / "buzz.signal")
    alert.Alerts({"alert_sound": False, "alert_buzz": False}).fire()
    assert not (tmp_path / "buzz.signal").exists()
