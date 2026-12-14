import csv
import io
import json
from provision import session
from pipeline import rows, transform, read
from relay import invoke
from deploy import wait, require

client = session.client("lambda")
s3 = session.client("s3")
out = {x["OutputKey"]:x["OutputValue"] for x in session.client("cloudformation").describe_stacks(
    StackName="quakeflow-downstream")["Stacks"][0]["Outputs"]}
table = session.resource("dynamodb").Table(out["Events"])
data = rows() + [json.loads(read("increment.json"))]


def source(action):
    return invoke(client,action=action)


def relay():
    result = client.invoke(FunctionName="quakeflow-relay",Payload=b"{}")
    require(not result.get("FunctionError"),"Relay failed")
    return json.load(result["Payload"])


def expected(batch):
    return [transform(["I", *map(str,r)]) for r in batch]


def verify(batch):
    audit = source("audit")
    require(expected(audit["records"]) == expected(batch) and audit["pending"] == 0,"RDS mismatch")
    def equal():
        scan = table.scan(ConsistentRead=True)
        return "LastEvaluatedKey" not in scan and sorted(scan["Items"],key=lambda x:x["occurred"]) == expected(batch)
    wait(equal,180)
    print("RDS, DynamoDB matched",len(batch),"pending",audit["pending"])
    return audit["report"]


def check_object(result,batch):
    obj = s3.get_object(Bucket=out["Lake"],Key=result["key"])
    raw = list(csv.reader(io.StringIO(obj["Body"].read().decode())))
    require([transform(r) for r in raw]==expected(batch),"S3 mismatch")
    print("S3 verified",result["key"],len(raw))


if __name__ == "__main__":
    audit = source("audit")
    if not audit["records"]:
        source("rollback")
        require(not source("fetch") and not source("audit")["records"],"Rollback failure")
        print("Rolled back insert produced no change")
        source("seed")
    if len(source("audit")["records"]) == 20:
        full = relay()
        if full["count"]:
            check_object(full,data[:-1])
        verify(data[:-1])
        source("increment")
    delta = relay()
    if delta["count"]:
        check_object(delta,data[-1:])
    print("SQL decade report",verify(data))
    source("increment")
    require(relay()["count"]==0,"Duplicate delivery")
    print("Duplicate insert suppressed")
