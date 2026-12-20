"""DynamoDB single-table access with automatic in-memory fallback for local runs."""
import json
import os
import time
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import BotoCoreError, ClientError

import weather

TABLE_NAME = os.environ.get("TABLE_NAME")
TABLE = boto3.resource("dynamodb").Table(TABLE_NAME) if TABLE_NAME else None
DAY = 86400

_MEM = {}
_AWS_ERR = (ClientError, BotoCoreError)


def _ddb(obj):
    return json.loads(json.dumps(obj), parse_float=Decimal)


def _k(key):
    return (key["PK"], key["SK"])


def _get(key):
    if TABLE is not None:
        try:
            return TABLE.get_item(Key=key).get("Item")
        except _AWS_ERR as e:
            print("dynamodb get_item fallback:", repr(e))
    return _MEM.get(_k(key))


def _put(item):
    if TABLE is not None:
        try:
            TABLE.put_item(Item=item)
            return
        except _AWS_ERR as e:
            print("dynamodb put_item fallback:", repr(e))
    _MEM[_k(item)] = item


def _query(cond, filt=None, mem_pred=None):
    if TABLE is not None:
        try:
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
        except _AWS_ERR as e:
            print("dynamodb query fallback:", repr(e))
    return [v for v in _MEM.values() if mem_pred(v)] if mem_pred else []


def location(pincode):
    key = {"PK": f"GEO#{pincode}", "SK": "GEO"}
    item = _get(key)
    if item:
        return item["place"], float(item["lat"]), float(item["lon"])
    place, lat, lon = weather.geocode(pincode)
    _put(_ddb({**key, "place": place, "lat": lat, "lon": lon}))
    return place, lat, lon


def add_farmer(f):
    _put(_ddb({"PK": f"PINCODE#{f['pincode']}", "SK": f"FARMER#{f['contact']}", **f, "active": True}))
    _put({"PK": "REGISTRY", "SK": f"PINCODE#{f['pincode']}"})


def registered_pincodes():
    items = _query(Key("PK").eq("REGISTRY"), mem_pred=lambda i: i.get("PK") == "REGISTRY")
    return [i["SK"].split("#", 1)[1] for i in items]


def farmers(pincode):
    pk = f"PINCODE#{pincode}"
    return _query(
        Key("PK").eq(pk) & Key("SK").begins_with("FARMER#"),
        Attr("active").eq(True),
        mem_pred=lambda i: i.get("PK") == pk and i.get("SK", "").startswith("FARMER#") and i.get("active") is True,
    )


def save_forecast(pincode, night, risk):
    _put(_ddb({"PK": f"PINCODE#{pincode}", "SK": f"FORECAST#{night}", **risk, "ttl": int(time.time()) + 30 * DAY}))


def _alert_key(night, pincode, crop, lang, tag):
    return {"PK": f"ALERT#{night}", "SK": f"PINCODE#{pincode}#{crop}#{lang}#{tag}"}


def get_alert(night, pincode, crop, lang, tag):
    return _get(_alert_key(night, pincode, crop, lang, tag))


def put_alert(night, pincode, crop, lang, tag, item):
    _put(_ddb({**_alert_key(night, pincode, crop, lang, tag), **item, "ttl": int(time.time()) + 7 * DAY}))


def mark_sent(night, pincode, crop, lang, tag, severity, count):
    key = _alert_key(night, pincode, crop, lang, tag)
    if TABLE is not None:
        try:
            TABLE.update_item(
                Key=key,
                UpdateExpression="SET sent_severity = :s, sent_count = if_not_exists(sent_count, :z) + :c",
                ExpressionAttributeValues={":s": severity, ":c": count, ":z": 0},
            )
            return
        except _AWS_ERR as e:
            print("dynamodb update_item fallback:", repr(e))
    item = _MEM.get(_k(key))
    if item is not None:
        item["sent_severity"] = severity
        item["sent_count"] = item.get("sent_count", 0) + count


def get_map(night):
    item = _get({"PK": "MAP", "SK": f"NIGHT#{night}"})
    return {"places": json.loads(item["data"]), "ts": int(item["ts"])} if item else None


def put_map(night, places, ts):
    _put({"PK": "MAP", "SK": f"NIGHT#{night}", "data": json.dumps(places), "ts": ts, "ttl": ts + 2 * DAY})
