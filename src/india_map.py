"""Nationwide frost risk for the India heat map: ~110 places, one Open-Meteo call, cached 3 h in DynamoDB."""
import time

import frost
import store
import weather

REFRESH_SECONDS = 3 * 3600

CITIES = [
    # J&K, Ladakh, Himachal, Uttarakhand
    ("Srinagar", 34.08, 74.80), ("Jammu", 32.73, 74.86), ("Leh", 34.16, 77.58), ("Shimla", 31.10, 77.17),
    ("Manali", 32.24, 77.19), ("Dharamshala", 32.22, 76.32), ("Dehradun", 30.32, 78.03), ("Haridwar", 29.95, 78.16),
    ("Nainital", 29.38, 79.46), ("Almora", 29.60, 79.66),
    # Punjab, Haryana, Delhi
    ("Amritsar", 31.63, 74.87), ("Ludhiana", 30.90, 75.85), ("Jalandhar", 31.33, 75.58), ("Patiala", 30.34, 76.39),
    ("Bathinda", 30.21, 74.95), ("Chandigarh", 30.73, 76.78), ("Ambala", 30.38, 76.78), ("Hisar", 29.15, 75.72),
    ("Karnal", 29.69, 76.99), ("Rohtak", 28.90, 76.61), ("Sirsa", 29.53, 75.03), ("Delhi", 28.61, 77.21),
    ("Gurugram", 28.46, 77.03),
    # Uttar Pradesh
    ("Meerut", 28.98, 77.71), ("Agra", 27.18, 78.01), ("Aligarh", 27.88, 78.08), ("Bareilly", 28.37, 79.43),
    ("Moradabad", 28.84, 78.77), ("Lucknow", 26.85, 80.95), ("Kanpur", 26.45, 80.33), ("Jhansi", 25.45, 78.57),
    ("Prayagraj", 25.44, 81.85), ("Varanasi", 25.32, 82.97), ("Gorakhpur", 26.76, 83.37), ("Ayodhya", 26.80, 82.20),
    # Bihar, Jharkhand, Bengal, Odisha, Chhattisgarh
    ("Patna", 25.61, 85.14), ("Gaya", 24.79, 85.00), ("Muzaffarpur", 26.12, 85.39), ("Bhagalpur", 25.24, 86.98),
    ("Purnia", 25.78, 87.47), ("Ranchi", 23.34, 85.31), ("Kolkata", 22.57, 88.36), ("Siliguri", 26.73, 88.40),
    ("Darjeeling", 27.04, 88.26), ("Bhubaneswar", 20.30, 85.82), ("Raipur", 21.25, 81.63), ("Ambikapur", 23.12, 83.20),
    # Rajasthan
    ("Jaipur", 26.92, 75.82), ("Sri Ganganagar", 29.90, 73.88), ("Bikaner", 28.02, 73.31), ("Churu", 28.30, 74.95),
    ("Jodhpur", 26.24, 73.02), ("Ajmer", 26.45, 74.64), ("Udaipur", 24.59, 73.71), ("Kota", 25.21, 75.86),
    ("Jaisalmer", 26.92, 70.91), ("Mount Abu", 24.59, 72.71),
    # Madhya Pradesh
    ("Gwalior", 26.22, 78.18), ("Bhopal", 23.26, 77.41), ("Indore", 22.72, 75.86), ("Jabalpur", 23.18, 79.95),
    ("Sagar", 23.84, 78.74), ("Rewa", 24.53, 81.30), ("Ujjain", 23.18, 75.78),
    # Gujarat, Maharashtra, Goa
    ("Ahmedabad", 23.02, 72.57), ("Bhuj", 23.25, 69.67), ("Rajkot", 22.30, 70.80), ("Vadodara", 22.31, 73.18),
    ("Surat", 21.17, 72.83), ("Mumbai", 19.08, 72.88), ("Pune", 18.52, 73.86), ("Nashik", 20.00, 73.79),
    ("Nagpur", 21.15, 79.09), ("Aurangabad", 19.88, 75.34), ("Jalgaon", 21.00, 75.56), ("Panaji", 15.49, 73.83),
    # North-east
    ("Guwahati", 26.14, 91.74), ("Shillong", 25.58, 91.89), ("Gangtok", 27.33, 88.61), ("Itanagar", 27.08, 93.61),
    ("Imphal", 24.82, 93.94), ("Agartala", 23.83, 91.29), ("Aizawl", 23.73, 92.72), ("Kohima", 25.67, 94.11),
    # South
    ("Hyderabad", 17.39, 78.49), ("Adilabad", 19.67, 78.53), ("Visakhapatnam", 17.69, 83.22), ("Vijayawada", 16.51, 80.65),
    ("Bengaluru", 12.97, 77.59), ("Mysuru", 12.30, 76.64), ("Hubballi", 15.36, 75.12), ("Chennai", 13.08, 80.27),
    ("Madurai", 9.93, 78.12), ("Ooty", 11.41, 76.70), ("Kodaikanal", 10.24, 77.49), ("Kochi", 9.93, 76.27),
    ("Thiruvananthapuram", 8.52, 76.94),
]


def _cold_wave(h):
    """Simulated cold wave: 7 C colder, clear and calm, same humidity."""
    return {**h, "t2m": h["t2m"] - 7, "td": h["td"] - 7, "cloud": 5, "wind": min(h["wind"], 1.0)}


def map_points(simulate=False):
    start, _ = weather.night_window()
    night = start.date().isoformat()
    cached = store.get_map(night)
    if cached and time.time() - cached["ts"] < REFRESH_SECONDS:
        places, ts = cached["places"], cached["ts"]
    else:
        places, ts = weather.fetch_many(CITIES), int(time.time())
        store.put_map(night, places, ts)

    points = []
    for p in places:
        hours = [_cold_wave(h) for h in p["hours"]] if simulate else p["hours"]
        if not hours:
            continue
        r = frost.frost_risk(hours)
        points.append({"name": p["name"], "lat": p["lat"], "lon": p["lon"], **{k: r[k] for k in (
            "risk_score", "severity", "est_ground_temp", "min_temp_2m", "wind_ms", "cloud_pct", "worst_hour")}})
    points.sort(key=lambda x: -x["risk_score"])
    return {"night": night, "simulated": simulate, "updated": ts, "points": points}
