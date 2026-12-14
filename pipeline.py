import csv
import io
import json
import os
import sqlite3
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote_plus

ROOT = Path(__file__).resolve().parent


def read(name):
    return (ROOT / name).read_text(encoding="utf8")


def rows():
    return sorted(json.loads(read("events.json")))


def transform(record):
    op, stamp, place, mag, lat, lon = record
    if op != "I" or not place.strip():
        raise ValueError("Expected insert and named location")
    date = datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ")
    mag, lat, lon = map(Decimal, (mag, lat, lon))
    if not (0 <= mag <= 10 and abs(lat) <= 90 and abs(lon) <= 180):
        raise ValueError("Outside domain")
    return dict(occurred=stamp, region=place, magnitude=mag, latitude=lat,
                longitude=lon, decade=date.year // 10 * 10,
                hemisphere="N" if lat >= 0 else "S")


def process(stream, write):
    for record in csv.reader(stream, strict=True):
        write(transform(record))


def handler(event, context):
    import boto3
    table = boto3.resource("dynamodb").Table(os.environ["TABLE"])
    s3 = boto3.client("s3")
    for item in event["Records"]:
        key = unquote_plus(item["s3"]["object"]["key"])
        if not key.startswith("raw/quakeflow/events/") or not key.endswith(".csv"):
            continue
        obj = s3.get_object(Bucket=item["s3"]["bucket"]["name"], Key=key)
        with io.TextIOWrapper(io.BytesIO(obj["Body"].read()), encoding="utf8", newline="") as stream:
            process(stream, lambda row: table.put_item(Item=row))


def replay():
    db = sqlite3.connect(":memory:")
    db.execute(read("schema.sql"))
    target = {}
    for batch in (rows()[:-1], rows()[-1:]):
        with db:
            db.executemany("INSERT INTO events VALUES (?,?,?,?,?)", batch)
        buf = io.StringIO()
        csv.writer(buf).writerows([["I", *r] for r in batch])
        for _ in range(2):
            buf.seek(0)
            process(buf, lambda r: target.update({r["occurred"]: r}))
        expected = {transform(["I", *map(str, r)])["occurred"]:
                    transform(["I", *map(str, r)]) for r in db.execute("SELECT * FROM events")}
        if target != expected:
            raise ValueError("Source and target differ")
        print("Reconciled", len(target))
    return db.execute(read("report.sql")).fetchall()


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
