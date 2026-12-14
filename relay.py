import csv
import hashlib
import io
import json
import os


def invoke(client, **event):
    response = client.invoke(FunctionName="quakeflow-source", Payload=json.dumps(event).encode())
    result = json.load(response["Payload"])
    if response.get("FunctionError"):
        raise RuntimeError(result.get("errorType","source failed"))
    return result


def handler(event, context):
    import boto3
    client = boto3.client("lambda")
    rows = invoke(client, action="fetch")
    if not rows:
        return {"count":0}
    buf = io.StringIO()
    csv.writer(buf).writerows([["I", *row] for row in rows])
    body = buf.getvalue().encode()
    key = "raw/quakeflow/events/pg-" + hashlib.sha256(body).hexdigest() + ".csv"
    boto3.client("s3").put_object(Bucket=os.environ["LAKE"], Key=key,
        Body=body, ContentType="text/csv")
    invoke(client, action="ack", keys=[r[0] for r in rows])
    return dict(count=len(rows), key=key)
