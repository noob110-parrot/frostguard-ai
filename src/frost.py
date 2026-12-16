"""Deterministic radiative frost model. No LLM touches these numbers."""

TIER_CAP = {"LOW": 39, "MODERATE": 69, "HIGH": 100}


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def delta_t_rad(cloud_pct, wind_ms):
    """Ground-below-air cooling in C: 3.5 on a clear (C=0) calm (v=0) night, 0 when overcast or v>=5 m/s."""
    clear = 1 - _clamp(cloud_pct / 100)
    calm = 1 - _clamp(wind_ms / 5.0)
    return 3.5 * clear * calm


def ground_temp(h):
    return h["t2m"] - delta_t_rad(h["cloud"], h["wind"])


def frost_risk(hours):
    """hours: [{time, t2m, td, wind, cloud}] for the 23:00-06:00 window. Scores the coldest hour."""
    if not hours:
        raise ValueError("no forecast hours in the overnight window")
    worst = min(hours, key=ground_temp)
    t2m, td, v, c = worst["t2m"], worst["td"], worst["wind"], worst["cloud"]
    tg = ground_temp(worst)
    d = t2m - td
    calm_clear = v < 2.5 and c < 30

    if tg > 3:
        sev, r = "LOW", 39 * _clamp((8 - tg) / 5)
    elif tg > 1:
        sev, r = "MODERATE", 40 + 29 * (3 - tg) / 2
    elif calm_clear or t2m <= 0:  # radiative frost, or air itself freezing
        sev, r = "HIGH", 70 + 30 * _clamp((1 - tg) / 3)
    else:  # cold but windy/cloudy: frost at canopy level less likely
        sev, r = "MODERATE", 69
    if sev != "LOW" and d < 2:  # near-saturated air -> frost deposits on leaves
        r += 5
    r = min(r, TIER_CAP[sev])

    return {
        "risk_score": round(r),
        "severity": sev,
        "est_ground_temp": round(tg, 1),
        "min_temp_2m": round(min(h["t2m"] for h in hours), 1),
        "dew_depression": round(d, 1),
        "wind_ms": round(v, 1),
        "cloud_pct": round(c),
        "delta_t_rad": round(t2m - tg, 2),
        "worst_hour": worst["time"],
    }
