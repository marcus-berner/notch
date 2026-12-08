"""File shelf (Dec 8). The list of held paths, never the files themselves."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from notch import shelf as S  # noqa: E402


def test_add_keeps_order_skips_dupes_and_caps(tmp_path):
    a, b = tmp_path / "a.docx", tmp_path / "b.pdf"
    items, counts = S.add([], [str(a), str(b), str(a).upper()], now=1.0)
    assert [i["name"] for i in items] == ["a.docx", "b.pdf"] and counts == (2, 1, 0)
    many = [str(tmp_path / f"f{i}.txt") for i in range(20)]
    items, counts = S.add(items, many)
    assert len(items) == S.MAX and counts == (S.MAX - 2, 0, 20 - (S.MAX - 2))
    assert S.add_message(S.add(items, [str(tmp_path / "x")])[1]) == "Shelf is full, 12 max"


def test_messages():
    assert S.add_message((1, 0, 0)) == "On the shelf"
    assert S.add_message((3, 0, 0)) == "3 on the shelf"
    assert S.add_message((0, 2, 0)) == "Already on the shelf"
    assert S.add_message((2, 0, 1)) == "2 on the shelf, 1 did not fit"


def test_save_load_round_trip(tmp_path):
    f = tmp_path / "notch" / "shelf.json"
    items, _ = S.add([], [str(tmp_path / "a.txt"), str(tmp_path / "b.txt")], now=5.0)
    S.save(items, f)
    assert S.load(f) == items
    assert not (tmp_path / "notch" / "shelf.json.tmp").exists()


def test_load_broken_or_odd_files(tmp_path):
    f = tmp_path / "shelf.json"
    assert S.load(f) == []
    f.write_text("{not json", "utf-8")
    assert S.load(f) == []
    f.write_text(json.dumps([{"path": "C:/x/a.txt"}, {"nope": 1}, "bad", {"path": "c:/X/A.TXT"}]), "utf-8")
    got = S.load(f)
    assert len(got) == 1 and got[0]["name"] == "a.txt"


def test_remove_only_drops_the_reference(tmp_path):
    real = tmp_path / "keep.txt"
    real.write_text("hi", "utf-8")
    items, _ = S.add([], [str(real), str(tmp_path / "other.txt")])
    left = S.remove(items, str(real))
    assert [i["name"] for i in left] == ["other.txt"]
    assert real.read_text("utf-8") == "hi"


def test_missing_and_folder_flags(tmp_path):
    real = tmp_path / "here.txt"
    real.write_text("x", "utf-8")
    items, _ = S.add([], [str(real), str(tmp_path / "gone.txt"), str(tmp_path)])
    st = {i["name"]: i for i in S.with_status(items)}
    assert st["here.txt"]["missing"] is False and st["gone.txt"]["missing"] is True
    assert st[tmp_path.name]["folder"] is True
    assert "missing" not in items[0]               # the saved list stays plain


def test_shelf_object_persists(tmp_path):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    f = tmp_path / "shelf.json"
    real = tmp_path / "doc.pdf"
    real.write_text("x", "utf-8")
    sh = S.Shelf(f)
    seen = []
    sh.changed.connect(seen.append)
    assert sh.add([str(real)]) == "On the shelf"
    assert S.Shelf(f).items[0]["path"] == str(real)
    sh.remove(str(real))
    assert S.load(f) == [] and real.exists()
    assert seen and seen[-1] == []
