"""Weather from Open-Meteo, free, no key. Toronto gets icon, temp and a short
description. Vancouver gets the temp only (Marcus, Dec 4)."""
import json
import logging
import threading
import time
import urllib.request

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("notch")

CITIES = [("Toronto", 43.6532, -79.3832), ("Vancouver", 49.2827, -123.1207)]
EVERY = 15 * 60  # seconds between checks

# Open-Meteo weather codes to (short description, icon)
CODES = {
    0: ("Clear", "clear"), 1: ("Mostly clear", "clear"), 2: ("Partly cloudy", "partly"),
    3: ("Cloudy", "cloud"), 45: ("Fog", "fog"), 48: ("Fog", "fog"),
    51: ("Drizzle", "rain"), 53: ("Drizzle", "rain"), 55: ("Drizzle", "rain"),
    56: ("Freezing drizzle", "rain"), 57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"), 80: ("Showers", "rain"), 81: ("Showers", "rain"),
    82: ("Heavy showers", "rain"), 85: ("Snow showers", "snow"), 86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Thunderstorm", "storm"), 99: ("Thunderstorm", "storm"),
}


class Weather(QObject):
    changed = Signal(object)   # list of dicts, one per city

    def __init__(self):
        super().__init__()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            ok = False
            try:
                self.changed.emit(self._fetch())
                ok = True
            except Exception:
                log.exception("weather")
            time.sleep(EVERY if ok else 60)

    def _fetch(self):
        lat = ",".join(str(c[1]) for c in CITIES)
        lon = ",".join(str(c[2]) for c in CITIES)
        url = ("https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon
               + "&current=temperature_2m,weather_code,is_day&timezone=auto")
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        if isinstance(data, dict):
            data = [data]
        out = []
        for (name, _, _), d in zip(CITIES, data):
            cur = d["current"]
            desc, icon = CODES.get(int(cur["weather_code"]), ("", "cloud"))
            out.append({"name": name, "temp": f"{round(cur['temperature_2m'])}°",
                        "desc": desc, "icon": icon, "day": bool(cur.get("is_day", 1))})
        return out
