"""scripts/setup.py pieces that need no typing (Dec 8). Temp folders only."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "notch_setup", Path(__file__).resolve().parents[1] / "scripts" / "setup.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

CLAUDE_REPLY = """Sure! Here are some areas based on what I know:

```json
{"areas": [
  {"name": "Work", "key": "work", "words": ["Client", "deck", "deck", "report"]},
  {"name": "Side project", "key": "Side Project!", "words": ["app", "github"]},
  {"name": "Work again", "key": "work", "words": ["dupe"]},
  {"name": "", "key": "", "words": []}
]}
```

Let me know if you want changes."""


def test_reads_claude_reply_with_fences_and_chatter():
    got = S.clean_areas(S.find_json(CLAUDE_REPLY))
    assert [a["key"] for a in got] == ["work", "sideproject"]
    assert got[0]["words"] == ["client", "deck", "report"]
    assert got[1]["name"] == "Side project"


def test_other_shapes_and_smart_quotes():
    assert S.clean_areas(S.find_json('[{"name": "Health"}]'))[0]["key"] == "health"
    got = S.clean_areas(S.find_json('{\u201cgym\u201d: [\u201crun\u201d, \u201clift\u201d]}'))
    assert got == [{"key": "gym", "name": "gym", "words": ["run", "lift"]}]
    assert S.find_json("no json here") is None


def test_build_config_keeps_what_stays():
    old = {"brain_dir": "x", "hotkey": "ctrl+space", "title_rules": [["a", "work"], ["b", "gone"]],
           "area_order": ["gone", "work"], "default_area": "gone",
           "areas": {"work": {"name": "Work", "color": "#111111", "letter": "W", "section": "## Job", "words": []},
                     "gone": {"color": "#222222"}}}
    cfg = S.build_config(old, Path("C:/Notes"), [{"key": "work", "name": "Work", "words": ["deck"]},
                                                  {"key": "life", "name": "Life", "words": []}])
    assert cfg["hotkey"] == "ctrl+space" and cfg["brain_dir"] == "C:/Notes"
    assert cfg["areas"]["work"] == {"name": "Work", "color": "#111111", "letter": "W", "section": "## Job",
                                    "words": ["deck"]}
    assert cfg["areas"]["life"]["section"] == "## Life" and cfg["areas"]["life"]["color"] != "#111111"
    assert cfg["area_order"] == ["work", "life"] and cfg["title_rules"] == [["a", "work"]]
    assert cfg["default_area"] == "life"


def test_starter_and_headings(tmp_path):
    notes = tmp_path / "Notes"
    S.make_starter(notes, {"files": {}})
    assert (notes / "Tasks.md").exists() and (notes / "Reminders.md").exists() and (notes / "Daily").is_dir()
    before = (notes / "Tasks.md").read_text("utf-8")
    added = S.ensure_headings(notes / "Tasks.md", ["## Work", "## Life", "## Work"])
    assert added == ["## Work", "## Life"]
    after = (notes / "Tasks.md").read_text("utf-8")
    assert after.startswith(before) and after.count("## Work") == 1
    assert S.ensure_headings(notes / "Tasks.md", ["## Work"]) == []
    # a second run made no backup, the first one did
    assert len(list(notes.glob("Tasks.md.bak-*"))) == 1


def test_merge_hooks_never_clobbers():
    mine = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-thing.exe"}]}],
                      "PostToolUse": [{"hooks": [{"type": "command", "command": "python notch_hook.py tool"}]}]},
            "statusLine": {"type": "command", "command": "mine"}, "model": "opus"}
    new, added = S.merge_hooks(json.loads(json.dumps(mine)), python="C:/py/python.exe")
    assert new["model"] == "opus" and new["statusLine"]["command"] == "mine"
    assert new["hooks"]["Stop"][0]["hooks"][0]["command"] == "my-thing.exe"
    assert "notch_hook.py" in new["hooks"]["Stop"][1]["hooks"][0]["command"]
    assert len(new["hooks"]["PostToolUse"]) == 1 and "PostToolUse" not in added
    assert new["hooks"]["Notification"][0]["matcher"] == "permission_prompt"
    again, added2 = S.merge_hooks(new, python="C:/py/python.exe")
    assert added2 == [] and again == new
