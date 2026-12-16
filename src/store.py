"""DynamoDB single-table access."""
import json
import os
import time
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key

import weather

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
DAY = 86400


def _ddb(obj):
    return json.loads(json.dumps(obj), parse_float=Decimal)


def _query(cond, filt=None):
    kw = {"KeyConditionExpression": cond}
    if filt is not None:
        kw["FilterExpression"] = filt
    items = []
    while True:
        r = TABLE.query(**kw)
        items += r["Items"]
        if "LastEvaluatedKey" not in r:
            return items
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def location(pincode):
    key = {"PK": f"GEO#{pincode}", "SK": "GEO"}
    item = TABLE.get_item(Key=key).get("Item")
    if item:
        return item["place"], float(item["lat"]), float(item["lon"])
    place, lat, lon = weather.geocode(pincode)
    TABLE.put_item(Item=_ddb({**key, "place": place, "lat": lat, "lon": lon}))
    return place, lat, lon


def add_farmer(f):
    TABLE.put_item(Item=_ddb({"PK": f"PINCODE#{f['pincode']}", "SK": f"FARMER#{f['contact']}", **f, "active": True}))
    TABLE.put_item(Item={"PK": "REGISTRY", "SK": f"PINCODE#{f['pincode']}"})


def registered_pincodes():
    return [i["SK"].split("#", 1)[1] for i in _query(Key("PK").eq("REGISTRY"))]


def farmers(pincode):
    return _query(Key("PK").eq(f"PINCODE#{pincode}") & Key("SK").begins_with("FARMER#"), Attr("active").eq(True))


def save_forecast(pincode, night, risk):
    TABLE.put_item(Item=_ddb({"PK": f"PINCODE#{pincode}", "SK": f"FORECAST#{night}", **risk,
                              "ttl": int(time.time()) + 30 * DAY}))


def _alert_key(night, pincode, crop, lang, tag):
    return {"PK": f"ALERT#{night}", "SK": f"PINCODE#{pincode}#{crop}#{lang}#{tag}"}


def get_alert(night, pincode, crop, lang, tag):
    return TABLE.get_item(Key=_alert_key(night, pincode, crop, lang, tag)).get("Item")


def put_alert(night, pincode, crop, lang, tag, item):
    TABLE.put_item(Item=_ddb({**_alert_key(night, pincode, crop, lang, tag), **item,
                              "ttl": int(time.time()) + 7 * DAY}))


def mark_sent(night, pincode, crop, lang, tag, severity, count):
    TABLE.update_item(
        Key=_alert_key(night, pincode, crop, lang, tag),
        UpdateExpression="SET sent_severity = :s, sent_count = if_not_exists(sent_count, :z) + :c",
        ExpressionAttributeValues={":s": severity, ":c": count, ":z": 0},
    )


def get_map(night):
    item = TABLE.get_item(Key={"PK": "MAP", "SK": f"NIGHT#{night}"}).get("Item")
    return {"places": json.loads(item["data"]), "ts": int(item["ts"])} if item else None


def put_map(night, places, ts):
    TABLE.put_item(Item={"PK": "MAP", "SK": f"NIGHT#{night}", "data": json.dumps(places), "ts": ts,
                         "ttl": ts + 2 * DAY})
