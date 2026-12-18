"""Week old terminal files move to terminals/old, fresh ones stay (Dec 18)."""
import os
import time

from notch.claude import sweep_old


def test_sweep_moves_only_week_old(tmp_path):
    old, new = tmp_path / "a.json", tmp_path / "b.json"
    old.write_text("{}")
    new.write_text("{}")
    week = time.time() - 8 * 86400
    os.utime(old, (week, week))
    assert sweep_old(time.time(), tmp_path) == 1
    assert not old.exists() and (tmp_path / "old" / "a.json").exists()
    assert new.exists()
    assert sweep_old(time.time(), tmp_path) == 0          # nothing left to move, old/ is not swept again
