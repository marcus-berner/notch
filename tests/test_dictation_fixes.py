"""Dictation fixes, Dec 10. Silence, long takes, word list."""
import numpy as np

from notch import words
from notch.dictation import RATE, heard_text, padded, PAD, speech_secs, split


def talk(secs, loud=0.08, seed=0):
    r = np.random.default_rng(seed)
    return (r.standard_normal(int(secs * RATE)) * loud).astype(np.float32)


def hush(secs):
    return talk(secs, loud=0.002, seed=1)


def test_silence_has_no_speech():
    assert speech_secs(hush(3)) < 0.3


def test_talking_counts():
    a = np.concatenate([hush(1), talk(2), hush(1)])
    assert 1.5 < speech_secs(a) < 2.5


def test_short_take_not_split():
    assert split(talk(20)) == [(0, 20 * RATE)]


def test_long_take_split_at_pause():
    a = np.concatenate([talk(18), hush(0.6), talk(20)])
    parts = split(a)
    assert len(parts) == 2
    cut = parts[0][1] / RATE
    assert 18 <= cut <= 18.6
    assert parts[-1][1] == len(a)


def test_very_long_take_pieces_cover_all():
    a = talk(90)
    parts = split(a)
    assert parts[0][0] == 0 and parts[-1][1] == len(a)
    assert all(parts[i][1] == parts[i + 1][0] for i in range(len(parts) - 1))
    assert all((hi - lo) / RATE <= 28 for lo, hi in parts)


def test_padded_adds_silence_both_ends():
    assert len(padded(talk(1))) == RATE + 2 * int(PAD * RATE)


def test_ghost_segment_dropped():
    res = {"text": "Send it to Sam. Thank you.", "segments": [
        {"text": " Send it to Sam.", "no_speech_prob": 0.01, "avg_logprob": -0.2},
        {"text": " Thank you.", "no_speech_prob": 0.7, "avg_logprob": -0.5}]}
    assert heard_text(res) == "Send it to Sam."


def test_real_thank_you_kept():
    res = {"segments": [{"text": " Thank you.", "no_speech_prob": 0.02, "avg_logprob": -0.3}]}
    assert heard_text(res) == "Thank you."


def test_thank_you_over_silence_dropped():
    a = np.concatenate([talk(2), hush(3)])
    res = {"segments": [
        {"text": " Book the room.", "start": 0, "end": 2, "no_speech_prob": 0.01, "avg_logprob": -0.2},
        {"text": " Thank you.", "start": 2.2, "end": 4.8, "no_speech_prob": 0.1, "avg_logprob": -0.4}]}
    assert heard_text(res, a) == "Book the room."


def test_thank_you_said_kept():
    a = np.concatenate([hush(2), talk(3)])
    res = {"segments": [{"text": " Thanks for watching.", "start": 2, "end": 5,
                         "no_speech_prob": 0.1, "avg_logprob": -0.4}]}
    assert heard_text(res, a) == "Thanks for watching."


def test_ghost_phrases():
    assert words.ghost("Thank you.")
    assert words.ghost(" thanks for watching!")
    assert not words.ghost("Thank you Sam")


def test_word_parse():
    assert words.parse("Jonas") == ("Jonas", "jonas")
    assert words.parse("jonus = Jonas") == ("Jonas", "jonus")
    assert words.parse("doc for Sam") is None
    assert words.parse("") is None


def test_word_add_fix_and_hint(tmp_path):
    f = tmp_path / "words.json"
    words.add("Living room", "living", f)
    words.add("Club", "are see i g", f)
    d = words.load(f)
    assert d["words"][0] == "Club"
    assert words.fix("ask living about are see I G", d) == "ask Living room about Club"
    assert words.fix("livingx stays", d) == "livingx stays"
    h = words.hint("Claude, VS Code.", d)
    assert h.startswith("Club, Living room") and h.endswith("VS Code.")


def test_hint_capped(tmp_path):
    d = {"words": [f"Word{i}" for i in range(300)], "fixes": {}}
    assert len(words.hint("Claude.", d)) <= words.HINT_MAX + 1


def test_ghost_over_real_words_swapped():
    a = np.concatenate([hush(2), talk(3), hush(2)])
    res = {"segments": [{"text": " Thank you.", "no_speech_prob": 0.1, "avg_logprob": -0.4,
                         "start": 2.0, "end": 5.0}]}
    assert heard_text(res, a, check=lambda s: "Discombobulated.") == "Discombobulated."


def test_real_thank_you_survives_check():
    a = np.concatenate([hush(2), talk(3), hush(2)])
    res = {"segments": [{"text": " Thank you.", "no_speech_prob": 0.1, "avg_logprob": -0.4,
                         "start": 2.0, "end": 5.0}]}
    assert heard_text(res, a, check=lambda s: "Thank you so much.") == "Thank you."
    assert heard_text(res, a, check=lambda s: "") == "Thank you."
