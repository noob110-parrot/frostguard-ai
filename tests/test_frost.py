"""Run: python3 tests/test_frost.py   (no AWS needed)"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import frost  # noqa: E402
import weather  # noqa: E402


def h(t2m, td, wind, cloud):
    return {"time": "2026-12-16T23:00", "t2m": t2m, "td": td, "wind": wind, "cloud": cloud}


# Blueprint case: air 3 C, clear and calm -> ground ~0 C -> HIGH
r = frost.frost_risk([h(3.0, 1.5, 0.5, 5)])
assert r["severity"] == "HIGH" and r["est_ground_temp"] <= 0.5, r

# Same air temp, overcast and windy -> no radiative drop -> MODERATE
r = frost.frost_risk([h(3.0, 0.0, 6.0, 100)])
assert r["severity"] == "MODERATE" and r["est_ground_temp"] == 3.0, r

# Warm night -> LOW
r = frost.frost_risk([h(9.0, 2.0, 1.0, 10)])
assert r["severity"] == "LOW" and r["risk_score"] < 40, r

# Cold but windy/cloudy, air above 0 -> capped at MODERATE
r = frost.frost_risk([h(0.8, -3.0, 4.0, 80)])
assert r["severity"] == "MODERATE" and r["risk_score"] == 69, r

# Tier bounds hold for a sweep of conditions
for t in range(-5, 12):
    for w in (0, 1, 2.4, 3, 6):
        for c in (0, 20, 50, 100):
            r = frost.frost_risk([h(t, t - 1, w, c)])
            lo, hi = {"LOW": (0, 39), "MODERATE": (40, 69), "HIGH": (70, 100)}[r["severity"]]
            assert lo <= r["risk_score"] <= hi, r

night, hours = weather.simulated_night()
r = frost.frost_risk(hours)
assert r["severity"] == "HIGH" and len(hours) == 8, r
print("simulated night:", night, r)
print("all frost tests passed")
