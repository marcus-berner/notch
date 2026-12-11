"""Efficiency pass, Dec 10. Groq retry and medium.en on demand."""
import io
import threading
import urllib.error

import pytest

from notch import dictation as d


def test_retry_after_dropped_connection(monkeypatch):
    calls = []

    def fake(audio, key, prompt=None, check=None):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionResetError("dropped")
        return "hello"
    monkeypatch.setattr(d, "groq_text", fake)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    assert d.groq_retry(None, "k") == "hello"
    assert len(calls) == 2


def test_no_retry_on_bad_request(monkeypatch):
    calls = []

    def fake(audio, key, prompt=None, check=None):
        calls.append(1)
        raise urllib.error.HTTPError("u", 401, "bad key", {}, io.BytesIO())
    monkeypatch.setattr(d, "groq_text", fake)
    with pytest.raises(urllib.error.HTTPError):
        d.groq_retry(None, "k")
    assert len(calls) == 1


def test_gives_up_after_two_tries(monkeypatch):
    calls = []

    def fake(audio, key, prompt=None, check=None):
        calls.append(1)
        raise OSError("still down")
    monkeypatch.setattr(d, "groq_text", fake)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    with pytest.raises(OSError):
        d.groq_retry(None, "k")
    assert len(calls) == 2


class Stub:
    """Just enough of Dictation to run the medium.en loader."""
    _final_model = d.Dictation._final_model
    _make = d.Dictation._make

    def __init__(self):
        self.models = {}
        self.final_lock = threading.Lock()
        self.final_used, self.final_busy = 0.0, 0


def test_medium_loads_once_on_first_use(monkeypatch):
    made = []
    monkeypatch.setattr(d.Dictation, "_make", staticmethod(lambda W, name: made.append(name) or object()))
    Stub._make = staticmethod(d.Dictation._make)
    s = Stub()
    a = s._final_model()
    b = s._final_model()
    assert a is b and made == [d.FINAL_MODEL]
    assert s.final_used > 0
