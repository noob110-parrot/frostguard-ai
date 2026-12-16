import json
import urllib.parse
import urllib.request
from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
HEADERS = {"User-Agent": "FrostGuardAI/1.0 (hackathon demo)"}
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
NOMINATIM = "https://nominatim.openstreetmap.org/search"

# Offline lookup for demo pincodes; anything else goes to Nominatim (then cached in DynamoDB).
DEMO_PINCODES = {
    "141001": ("Ludhiana", 30.90, 75.85),
    "143001": ("Amritsar", 31.63, 74.87),
    "132001": ("Karnal", 29.69, 76.99),
    "110001": ("New Delhi", 28.63, 77.22),
    "250001": ("Meerut", 28.98, 77.71),
    "226001": ("Lucknow", 26.85, 80.95),
    "302001": ("Jaipur", 26.92, 75.82),
    "800001": ("Patna", 25.61, 85.14),
    "482001": ("Jabalpur", 23.18, 79.95),
    "171001": ("Shimla", 31.10, 77.17),
}


def _get_json(url, params):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def geocode(pincode):
    if pincode in DEMO_PINCODES:
        return DEMO_PINCODES[pincode]
    res = _get_json(NOMINATIM, {"postalcode": pincode, "country": "India", "format": "json", "limit": 1})
    if not res:
        raise ValueError(f"pincode {pincode} not found")
    return res[0]["display_name"].split(",")[0], float(res[0]["lat"]), float(res[0]["lon"])


def night_window(now=None):
    """Tonight 23:00 -> tomorrow 06:00 IST (or the current night if run before 07:00)."""
    now = now or datetime.now(IST)
    day = now.date() if now.hour >= 7 else now.date() - timedelta(days=1)
    start = datetime.combine(day, time(23), IST)
    return start, start + timedelta(hours=7)


HOURLY = {"hourly": "temperature_2m,dew_point_2m,wind_speed_10m,cloud_cover", "wind_speed_unit": "ms",
          "timezone": "Asia/Kolkata", "past_days": 1, "forecast_days": 2}


def _night_hours(h, start, end):
    hours = []
    for i, t in enumerate(h["time"]):
        ts = datetime.fromisoformat(t).replace(tzinfo=IST)
        if start <= ts <= end and None not in (h["temperature_2m"][i], h["dew_point_2m"][i],
                                               h["wind_speed_10m"][i], h["cloud_cover"][i]):
            hours.append({"time": t, "t2m": h["temperature_2m"][i], "td": h["dew_point_2m"][i],
                          "wind": h["wind_speed_10m"][i], "cloud": h["cloud_cover"][i]})
    return hours


def fetch_night(lat, lon, now=None):
    start, end = night_window(now)
    h = _get_json(OPEN_METEO, {"latitude": lat, "longitude": lon, **HOURLY})["hourly"]
    return start.date().isoformat(), _night_hours(h, start, end)


def fetch_many(places, now=None):
    """places: [(name, lat, lon)] -> [{name, lat, lon, hours}] in one Open-Meteo request."""
    start, end = night_window(now)
    data = _get_json(OPEN_METEO, {"latitude": ",".join(str(p[1]) for p in places),
                                  "longitude": ",".join(str(p[2]) for p in places), **HOURLY})
    if isinstance(data, dict):
        data = [data]
    return [{"name": n, "lat": la, "lon": lo, "hours": _night_hours(d["hourly"], start, end)}
            for (n, la, lo), d in zip(places, data)]


def simulated_night(now=None):
    """'Simulate Cold Wave': clear, calm, humid night with air falling 2 C -> -1 C."""
    start, _ = night_window(now)
    hours = []
    for i in range(8):
        t2m = round(2.0 - 3.0 * i / 7, 1)
        hours.append({"time": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M"),
                      "t2m": t2m, "td": round(t2m - 1.2, 1), "wind": 0.8, "cloud": 5})
    return start.date().isoformat(), hours
