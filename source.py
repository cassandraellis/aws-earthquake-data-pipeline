import json
import hashlib
import hmac
from base64 import b64encode


def verifier(secret):
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256",secret.encode(),salt,4096)
    stored = hashlib.sha256(hmac.digest(salted,b"Client Key","sha256")).digest()
    server = hmac.digest(salted,b"Server Key","sha256")
    enc = lambda val: b64encode(val).decode()
    return f"SCRAM-SHA-256$4096:{enc(salt)}${enc(stored)}:{enc(server)}"

import os
import ssl
from pathlib import Path
import pg8000.dbapi as pg


def read(name):
    return Path(name).read_text()


def handler(event, context):
    action = event.get("action", "fetch")
    setup = action == "setup"
    secret = os.environ["PASS"]
    db = pg.connect(host=os.environ["HOST"], database="postgres", timeout=10,
                    user="postgres" if setup else "quakeflow_cdc",
                    password=event["password"] if setup else secret,
                    ssl_context=ssl.create_default_context(cafile="ca.pem"))
    try:
        c = db.cursor()
        if setup:
            c.execute("CREATE SCHEMA quakeflow")
            c.execute("SET LOCAL search_path TO quakeflow")
            if not secret.isalnum():
                raise ValueError("Invalid generated credential")
            c.execute("CREATE ROLE quakeflow_cdc LOGIN PASSWORD '" + verifier(secret) + "'")
            c.execute(read("schema.sql"))
            c.execute(read("capture.sql"))
            db.commit()
            return "initialized"
        c.execute("SET LOCAL search_path TO quakeflow")
        if action in ("seed","increment","rollback"):
            data = json.loads(read("events.json")) if action == "seed" else [json.loads(read("increment.json"))]
            c.executemany("INSERT INTO events VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", data)
            if action == "rollback":
                db.rollback()
                return "rolled back"
        elif action == "ack":
            c.executemany("DELETE FROM pending WHERE occurred=%s", [(key,) for key in event["keys"]])
        elif action == "fetch":
            c.execute("SELECT e.* FROM events e JOIN pending USING(occurred) ORDER BY occurred LIMIT 100")
            return [list(map(str,row)) for row in c.fetchall()]
        elif action == "audit":
            c.execute(read("report.sql"))
            report = [list(map(str,row)) for row in c.fetchall()]
            c.execute("SELECT * FROM events ORDER BY occurred")
            records = [list(map(str,row)) for row in c.fetchall()]
            c.execute("SELECT count(*) FROM pending")
            return dict(report=report, records=records, pending=c.fetchone()[0])
        else:
            raise ValueError("Unknown operation")
        db.commit()
        return action
    finally:
        db.close()
