"""Areas from the config (Dec 8). Made-up configs only, never the real one."""
import json
import sys
from pathlib import Path

from notch import areas as A

CFG = {
    "areas": {
        "work":   {"name": "Work", "color": "#123456", "letter": "Wk", "words": ["Client", "deck"], "section": "## Job"},
        "school": {"words": ["exam"]},
        "side_project": {},
        "ai": {},
        "sleep": {},
    },
    "area_order": ["ai", "work", "nope"],
    "title_rules": [["notch|claude", "ai"], ["x", "missing"], "bad"],
}


def test_defaults_fill_in():
    got = {a.key: a for a in A.from_config(CFG)}
    assert got["work"].name == "Work" and got["work"].color == "#123456" and got["work"].letter == "Wk"
    assert got["work"].section == "## Job" and got["work"].words == ["client", "deck"]
    assert got["school"].name == "School" and got["school"].section == "## School"
    assert got["side_project"].name == "Side Project"
    assert got["ai"].name == "AI" and got["ai"].letter == "A"
    # school, side project and sleep share an S, so they get two letters
    assert (got["school"].letter, got["side_project"].letter, got["sleep"].letter) == ("Sc", "Si", "Sl")


def test_colours_are_unique_and_skip_taken_ones():
    cols = [a.color for a in A.from_config(CFG)]
    assert len(set(cols)) == len(cols)
    assert all(c.startswith("#") for c in cols)


def test_order_follows_area_order_then_file():
    assert [a.key for a in A.from_config(CFG)] == ["ai", "work", "school", "side_project", "sleep"]
    # keyword order stays the file order, the first match wins in the week tracker
    assert list(A.area_words(CFG)) == ["work", "school", "side_project", "ai", "sleep"]


def test_title_rules_skip_bad_entries():
    assert A.title_rules(CFG) == [("notch|claude", "ai")]


def test_missing_or_broken_config(tmp_path):
    assert A.load(tmp_path / "none.json") == []
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", "utf-8")
    assert A.load(bad) == []
    assert A.from_config({"areas": ["x"]}) == []


def test_dictation_hint():
    assert A.dictation_hint({"dictation_hint": "Mine."}) == "Mine."
    assert A.dictation_hint({"areas": {"work": {}, "ai": {}}}) == "Work, AI, Claude, VS Code."


def test_env_points_at_another_config(tmp_path, monkeypatch):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"areas": {"gym": {}}}), "utf-8")
    monkeypatch.setenv("NOTCH_CAPTURE_CONFIG", str(p))
    assert A.has_config() and [a.key for a in A.load()] == ["gym"]


def test_hooks_read_the_same_areas(tmp_path, monkeypatch):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"areas": {"club": {"name": "Book Club"}, "work": {}},
                             "area_order": ["work"]}), "utf-8")
    monkeypatch.setenv("NOTCH_CAPTURE_CONFIG", str(p))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
    import handoff
    import notch_hook
    assert notch_hook.area_names() == {"work": "Work", "club": "Book Club"}
    assert notch_hook.find_area("/start club notes") == "Book Club"
    assert notch_hook.find_area("tidy the work plan") == "Work"
    assert notch_hook.find_area("/start foo") == "Foo"
    assert handoff.area_names() == {"club": "Book Club", "work": "Work"}


def test_handoff_rejects_unknown_area(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
    import handoff
    monkeypatch.setattr(handoff, "DIR", tmp_path)
    import pytest
    with pytest.raises(SystemExit):
        handoff.save("nope", "t", "text", names={"work": "Work"})
    hid, text = handoff.save("work", "t", "hello", names={"work": "Work"})
    assert text.startswith("/start work\n") and (tmp_path / "handoffs" / f"{hid}.json").exists()
    # no config at all, any one word area is fine
    hid, _ = handoff.save("garden", "t", "hi", names={})
    assert (tmp_path / "handoffs" / f"{hid}.json").exists()
