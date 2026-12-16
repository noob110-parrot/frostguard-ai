"""EventBridge 16:00/19:00 IST scan: score every registered pincode, alert farmers once per severity level."""
import json
import os

import boto3

import pipeline
import store

sns = boto3.client("sns")
TOPIC_ARN = os.environ["TOPIC_ARN"]
API_URL = os.environ.get("API_URL", "")
RANK = {"LOW": 0, "MODERATE": 1, "HIGH": 2}


def handler(event, _ctx):
    event = event or {}
    simulate = bool(event.get("simulate"))
    report = []
    for pincode in event.get("pincodes") or store.registered_pincodes():
        members = store.farmers(pincode)
        if not members:
            continue
        try:
            a = pipeline.assess(pincode, simulate)
        except Exception as e:
            print(f"{pincode}: assessment failed:", repr(e))
            continue
        if not simulate:
            store.save_forecast(pincode, a["night"], a["risk"])
        sev = a["risk"]["severity"]
        if sev == "LOW":
            report.append({"pincode": pincode, "severity": sev})
            continue

        groups = {}
        for f in members:
            groups.setdefault((f["crop"], f["language"]), []).append(f)
        for (crop, lang), group in groups.items():
            adv, _ = pipeline.advise(a, crop, lang)
            if RANK.get(adv.get("sent_severity"), -1) >= RANK[sev]:
                continue  # cooldown: already alerted at this level tonight
            sent = deliver(a, crop, lang, adv, group)
            store.mark_sent(a["night"], pincode, crop, lang, "SIM" if simulate else "LIVE", sev, sent)
            report.append({"pincode": pincode, "crop": crop, "lang": lang, "severity": sev, "sent": sent})
    print(json.dumps(report))
    return report


def deliver(a, crop, lang, adv, group):
    risk = a["risk"]
    sev, tg = risk["severity"], risk["est_ground_temp"]
    link = f"{API_URL}/a/{adv['audio_key']}" if adv.get("audio_key") else ""
    sim = " [SIMULATION]" if a["simulated"] else ""
    sent = 0

    emails = [f for f in group if f["channel"] == "email"]
    if emails:
        subject = f"FrostGuard: {sev} frost risk tonight - {a['place']} ({crop}){sim}"
        subject = subject.encode("ascii", "ignore").decode()[:99]
        body = (f"{adv['advisory_text']}\n\nRisk score {risk['risk_score']}/100. Estimated crop-level temperature "
                f"{tg} C around {risk['worst_hour'][11:16]}.\n" + (f"Listen: {link}\n" if link else "") + sim)
        attrs = {k: {"DataType": "String", "StringValue": v}
                 for k, v in {"pincode": a["pincode"], "crop": crop, "language": lang}.items()}
        sns.publish(TopicArn=TOPIC_ARN, Subject=subject, Message=body, MessageAttributes=attrs)
        sent += len(emails)

    # SMS kept short and ASCII (1 segment + link) to keep per-SMS cost minimal
    sms = f"FrostGuard{sim} {sev}: frost tonight for {crop}, crop level ~{tg}C. Irrigate lightly before sunset, cover plants. {link}"
    for f in group:
        if f["channel"] != "sms":
            continue
        try:
            sns.publish(PhoneNumber=f["phone"], Message=sms, MessageAttributes={
                "AWS.SNS.SMS.SMSType": {"DataType": "String", "StringValue": "Transactional"}})
            sent += 1
        except Exception as e:
            print("sms failed:", f["phone"][-4:], repr(e))
    return sent
