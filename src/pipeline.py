import advisory
import frost
import store
import weather


def assess(pincode, simulate=False):
    place, lat, lon = store.location(pincode)
    night, hours = weather.simulated_night() if simulate else weather.fetch_night(lat, lon)
    risk = frost.frost_risk(hours)
    for h in hours:
        h["tg"] = round(frost.ground_temp(h), 1)
    return {"pincode": pincode, "place": place, "night": night, "simulated": simulate, "risk": risk, "hours": hours}


def advise(a, crop, lang):
    """One Bedrock + Polly call per (night, pincode, crop, language); cached in DynamoDB. Returns (item, cached)."""
    tag = "SIM" if a["simulated"] else "LIVE"
    args = (a["night"], a["pincode"], crop, lang, tag)
    risk = a["risk"]
    old = store.get_alert(*args)
    if old and old["severity"] == risk["severity"]:
        return old, True

    text, ai_cost, source = advisory.write(crop, lang, a["place"], risk)
    rel = f"{a['night']}/{a['pincode']}-{crop}-{lang}-{tag}.mp3"
    tts_cost = advisory.speak(text, lang, "audio/" + rel)
    item = {
        "severity": risk["severity"], "risk_score": risk["risk_score"], "advisory_text": text, "source": source,
        "audio_key": rel if tts_cost is not None else None, "cost_usd": ai_cost + (tts_cost or 0),
    }
    if old:  # keep delivery state so a re-generated advisory isn't re-sent at the same level
        item.update({k: old[k] for k in ("sent_severity", "sent_count") if k in old})
    store.put_alert(*args, item)
    return item, False
