"""Where did my week go, as plain lines for the /weekly review (Dec 5).

    python -I week_report.py            this week so far (Monday to today)
    python -I week_report.py 2026-11-30 the week that holds that date

Reads only %LOCALAPPDATA%\\notch\\week\\<date>.json, the per day totals the
notch keeps. No window titles are stored there, so the output is safe to paste.
Standard library only, so it runs without the notch venv.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "notch" / "week"
NAMES = {"comms": "Email and chat", "break": "Breaks", "other": "Other"}
try:                         # area names from capture_config.json (Dec 8), stdlib only
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from notch import areas as _areas
    NAMES = {**{a.key: a.name for a in _areas.load()}, **NAMES}
except Exception:
    pass
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def load(d: date) -> dict:
    try:
        return json.loads((DIR / f"{d.isoformat()}.json").read_text("utf-8"))
    except Exception:
        return {"areas": {}, "apps": {}}


def hours(sec: float) -> str:
    h = sec / 3600
    if h >= 10:
        return f"{h:.0f}h"
    if h >= 1:
        return f"{h:.1f}h".replace(".0h", "h")
    return f"{sec / 60:.0f}m"


def week(start: date, upto: date | None = None) -> tuple[list[dict], dict, dict]:
    days, areas, apps = [], {}, {}
    for i in range(7):
        d = start + timedelta(days=i)
        if upto and d > upto:
            days.append({"date": d, "areas": {}})
            continue
        data = load(d)
        days.append({"date": d, "areas": data.get("areas", {})})
        for k, v in data.get("areas", {}).items():
            areas[k] = areas.get(k, 0) + v
        for k, v in data.get("apps", {}).items():
            apps[k] = apps.get(k, 0) + v
    return days, areas, apps


def report(any_day: date, today: date | None = None) -> str:
    today = today or date.today()
    start = any_day - timedelta(days=any_day.weekday())
    upto = today if start <= today < start + timedelta(days=7) else None
    days, areas, apps = week(start, upto)
    total = sum(areas.values())
    end = start + timedelta(days=6)
    head = f"Week of {start:%b} {start.day} to {end:%b} {end.day}"
    if not total:
        return head + "\nNo tracked time this week. The notch week tracker started Dec 5 2026."

    # same span of last week, so a half week is fair against a half week
    last_days, last_areas, _ = week(start - timedelta(days=7), (upto - timedelta(days=7)) if upto else None)
    last_total = sum(last_areas.values())

    out = [head + (" so far" if upto else ""), ""]
    line = f"Tracked {hours(total)} at the laptop"
    if last_total:
        diff = total - last_total
        line += f", {'up' if diff >= 0 else 'down'} {hours(abs(diff))} on the same days last week"
    out.append(line)

    work = sum(v for k, v in areas.items() if k not in ("comms", "break", "other"))
    parts = [f"area work {hours(work)} ({work / total:.0%})"]
    parts += [f"{label} {hours(areas[k])}" for k, label in
              (("comms", "email and chat"), ("break", "breaks"), ("other", "other")) if areas.get(k, 0) >= 60]
    out.append(", ".join(parts).capitalize())
    out += ["", "By area"]
    for k, v in sorted(areas.items(), key=lambda kv: -kv[1]):
        if v < 60:                                         # under a minute is noise
            continue
        was = last_areas.get(k, 0)
        change = ""
        if last_total and abs(v - was) >= 1800:            # only moves of 30 min or more
            change = f", {'up' if v >= was else 'down'} {hours(abs(v - was))}"
        out.append(f"- {NAMES.get(k, k.title())} {hours(v)} ({v / total:.0%}){change}")
    gone = [k for k, v in last_areas.items() if v >= 3600 and areas.get(k, 0) < 600]
    if gone:
        out.append("- Dropped off since last week, " + ", ".join(NAMES.get(k, k) for k in gone))

    out += ["", "By day"]
    busiest = max(days, key=lambda d: sum(d["areas"].values()))
    for d in days:
        s = sum(d["areas"].values())
        if not s:
            continue
        top = max(d["areas"].items(), key=lambda kv: kv[1])[0]
        mark = ", busiest" if d is busiest else ""
        out.append(f"- {DAYS[d['date'].weekday()]} {hours(s)}, mostly {NAMES.get(top, top)}{mark}")

    out += ["", "Top apps"]
    for exe, v in sorted(apps.items(), key=lambda kv: -kv[1])[:5]:
        out.append(f"- {exe.removesuffix('.exe')} {hours(v)}")
    return "\n".join(out)


if __name__ == "__main__":
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    print(report(day))
