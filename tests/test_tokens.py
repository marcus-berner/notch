"""Token counter finds Claude Code wherever it lives (Dec 8). Temp folders only."""
import json
from pathlib import Path

from notch import tokens as T


def test_default_is_home_claude(monkeypatch):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert T.claude_dirs() == [Path.home() / ".claude"]


def test_config_dir_env_is_read_first(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", f"{tmp_path / 'a'}, {tmp_path / 'b'}")
    assert T.claude_dirs() == [tmp_path / "a", tmp_path / "b", Path.home() / ".claude"]


def test_no_claude_code_means_zero_and_no_error(monkeypatch, tmp_path):
    monkeypatch.setattr(T, "LOG_DIRS", [tmp_path / "missing" / "projects"])
    monkeypatch.setattr(T, "LEDGER", tmp_path / "ledger.json")
    t = T.totals(T.scan())
    assert t["all"] == 0 and t["since"] is None


def test_counts_each_reply_once(monkeypatch, tmp_path):
    proj = tmp_path / "projects" / "x"
    proj.mkdir(parents=True)
    row = {"type": "assistant", "requestId": "r1", "timestamp": "2026-12-08T12:00:00Z",
           "message": {"id": "m1", "model": "claude-sonnet", "usage": {"input_tokens": 10, "output_tokens": 5}}}
    (proj / "a.jsonl").write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", "utf-8")
    monkeypatch.setattr(T, "LOG_DIRS", [tmp_path / "projects"])
    monkeypatch.setattr(T, "LEDGER", tmp_path / "ledger.json")
    monkeypatch.setattr(T, "DIR", tmp_path)
    assert T.totals(T.scan())["all"] == 15
