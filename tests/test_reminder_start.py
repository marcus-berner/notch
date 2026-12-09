"""Start on an opened reminder, and the script a chat runs to close it (Dec 8).
Made-up configs and files in a temp folder only."""
import importlib.util
import json
from datetime import date
from pathlib import Path

from notch import areas as A
from notch.reminders import item_area, starter_prompt

CFG = {"areas": {"work": {"words": ["client"]}, "ai": {"words": ["claude", "notch"]}, "gym": {}},
       "area_order": ["work", "ai", "gym"]}


def test_guess_area_words_and_names():
    assert A.guess_area("Ask Claude support to move the reset", CFG) == "ai"
    assert A.guess_area("Book the gym", CFG) == "gym"
    assert A.guess_area("Call the client back", CFG) == "work"
    assert A.guess_area("Water the plants", CFG) == ""
    assert A.guess_area("claudette", CFG) == ""           # whole words only


def test_item_area_task_keeps_its_own():
    assert item_area({"area": "gym", "what": "claude"}, CFG) == "gym"
    assert item_area({"area": "nope", "what": "claude"}, CFG) == "ai"


def test_prompt_has_what_it_needs():
    item = {"kind": "rem", "file": "reminders", "what": 'Ask "Claude" support', "ctx": "Pro plan",
            "date": "2026-12-08", "line": '- [ ] 2026-12-08 | Ask "Claude" support | Pro plan'}
    p = starter_prompt(item, "ai")
    assert p.startswith("AI area. Load it like /start ai")
    assert "Context, Pro plan" in p and item["line"] in p
    assert "Leave the reminder open" in p
    assert p.rstrip().endswith('"Ask Claude support"')         # quotes stripped for the shell
    assert "No area matched" in starter_prompt(item, "")


def load_script():
    path = Path(__file__).resolve().parent.parent / "hooks" / "reminder_done.py"
    spec = importlib.util.spec_from_file_location("reminder_done", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_done_script_ticks_one_line(tmp_path, monkeypatch):
    mod = load_script()
    today = date.today().isoformat()
    rem = tmp_path / "Reminders.md"
    tasks = tmp_path / "Tasks.md"
    rem.write_bytes(f"# R\r\n- [ ] {today} | Email support about the reset | ctx\r\n- [ ] 2099-01-01 | Other | x\r\n"
                    .encode())
    tasks.write_text("# T\n- [ ] Email support twice (ai, due Dec 9)\n", "utf-8")
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"brain_dir": str(tmp_path)}), "utf-8")
    monkeypatch.setenv("NOTCH_CAPTURE_CONFIG", str(cfg))
    monkeypatch.setattr(mod, "HIDDEN", tmp_path / "hidden.json")
    assert mod.main(["x", "Email support"]) == 1                # two matches, nothing written
    assert "- [ ] " + today in rem.read_text("utf-8")
    assert mod.main(["x", "Email support about the reset"]) == 0
    raw = rem.read_bytes().decode()
    assert f"- [x] {today} | Email support about the reset | ctx\r\n" in raw and "- [ ] 2099" in raw
    assert f"- [x] {today} | Email support about the reset | ctx" in json.loads(
        (tmp_path / "hidden.json").read_text("utf-8"))
    assert mod.main(["x", "Nothing like this"]) == 1
