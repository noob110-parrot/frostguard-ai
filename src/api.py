"""HTTP API: GET / (dashboard), GET /map (India heat map), GET /map-data, GET /risk, POST /register, GET /a/{key} (audio redirect)."""
import base64
import json
import os
import re
from decimal import Decimal

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

import advisory
import india_map
import pipeline
import store

_HERE = os.path.dirname(__file__)
HTML = open(os.path.join(_HERE, "dashboard.html"), encoding="utf-8").read()
MAP_HTML = open(os.path.join(_HERE, "map.html"), encoding="utf-8").read()
BUCKET = os.environ["BUCKET"]
TOPIC_ARN = os.environ["TOPIC_ARN"]
CROPS = set(advisory.CROP_ACTIONS)
PIN = re.compile(r"^[1-9]\d{5}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE = re.compile(r"^\+\d{10,15}$")
AUDIO = re.compile(r"^\d{4}-\d{2}-\d{2}/\d{6}-[a-z]+-[a-z]{2}-(LIVE|SIM)\.mp3$")
FARMERS_PER_GROUP = 50     # assumption for the cost-per-1,000-farmers figure
EMAIL_COST = 2.0 / 100000  # SNS email delivery, USD

s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
sns = boto3.client("sns")


def _json_default(o):
    return float(o) if isinstance(o, Decimal) else str(o)


def _resp(code, body, ctype="application/json", headers=None):
    if not isinstance(body, str):
        body = json.dumps(body, default=_json_default, ensure_ascii=False)
    return {"statusCode": code, "headers": {"Content-Type": ctype, **(headers or {})}, "body": body}


def _validate(pincode, crop, lang):
    if not PIN.match(pincode):
        raise ValueError("pincode must be 6 digits")
    if crop not in CROPS:
        raise ValueError(f"crop must be one of {sorted(CROPS)}")
    if lang not in advisory.LANGS:
        raise ValueError(f"language must be one of {sorted(advisory.LANGS)}")


def _presign(rel):
    return s3.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": "audio/" + rel}, ExpiresIn=3600)


def handler(event, _ctx):
    route = event.get("routeKey")
    try:
        if route == "GET /":
            return _resp(200, HTML, "text/html; charset=utf-8")
        if route == "GET /map":
            return _resp(200, MAP_HTML, "text/html; charset=utf-8")
        if route == "GET /map-data":
            q = event.get("queryStringParameters") or {}
            return _resp(200, india_map.map_points(q.get("simulate") == "true"))
        if route == "GET /risk":
            return risk(event.get("queryStringParameters") or {})
        if route == "POST /register":
            body = event.get("body") or "{}"
            if event.get("isBase64Encoded"):
                body = base64.b64decode(body).decode()
            return register(json.loads(body))
        if route == "GET /a/{key+}":
            key = event["pathParameters"]["key"]
            if not AUDIO.match(key):
                return _resp(404, {"error": "not found"})
            return _resp(302, "", headers={"Location": _presign(key)})
    except ValueError as e:
        return _resp(400, {"error": str(e)})
    except Exception as e:
        print("error:", repr(e))
        return _resp(502, {"error": "upstream failure, try again"})
    return _resp(404, {"error": "not found"})


def risk(q):
    pincode, crop, lang = q.get("pincode", "").strip(), q.get("crop", "potato"), q.get("lang", "hi")
    _validate(pincode, crop, lang)
    a = pipeline.assess(pincode, q.get("simulate") == "true")
    if a["risk"]["severity"] != "LOW":
        adv, cached = pipeline.advise(a, crop, lang)
        cost = float(adv["cost_usd"])
        a["advisory"] = {
            "text": adv["advisory_text"],
            "audio_url": _presign(adv["audio_key"]) if adv.get("audio_key") else None,
            "source": adv["source"],
            "cached": cached,
            "cost_usd": cost,
            "cost_per_1000_farmers_usd": round(1000 / FARMERS_PER_GROUP * cost + 1000 * EMAIL_COST, 4),
        }
    return _resp(200, a)


def register(b):
    pincode, crop, lang = str(b.get("pincode", "")).strip(), b.get("crop", ""), b.get("language", "")
    channel, name = b.get("channel", "email"), str(b.get("name", "")).strip()[:60]
    _validate(pincode, crop, lang)
    place, _, _ = store.location(pincode)
    farmer = {"pincode": pincode, "crop": crop, "language": lang, "channel": channel, "name": name}

    if channel == "email":
        email = str(b.get("email", "")).strip().lower()
        if not EMAIL.match(email):
            raise ValueError("valid email required")
        try:
            sns.subscribe(TopicArn=TOPIC_ARN, Protocol="email", Endpoint=email, Attributes={
                "FilterPolicy": json.dumps({"pincode": [pincode], "crop": [crop], "language": [lang]})})
        except ClientError as e:
            raise ValueError(f"subscription failed: {e.response['Error']['Message']}")
        farmer.update(contact=email, email=email)
        msg = f"Registered for {place}. Confirm the AWS Notification email to start receiving alerts."
    elif channel == "sms":
        phone = str(b.get("phone", "")).replace(" ", "")
        if not PHONE.match(phone):
            raise ValueError("phone must be E.164, e.g. +919876543210")
        farmer.update(contact=phone, phone=phone)
        msg = f"Registered {phone[-4:].rjust(len(phone), '*')} for {place}."
    else:
        raise ValueError("channel must be email or sms")

    store.add_farmer(farmer)
    return _resp(200, {"ok": True, "message": msg})
