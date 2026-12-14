import csv
import io
import json
from deploy import wait, require
from pipeline import rows, transform
from infrastructure import template


def downstream():
    stack = template()
    for key in ("Export", "Sink"):
        del stack["Resources"][key]
    del stack["Outputs"]["Sink"]
    return stack


def verify(session):
    cf = session.client("cloudformation")
    stack = cf.describe_stacks(StackName="quakeflow-downstream")["Stacks"][0]
    outputs = {x["OutputKey"]:x["OutputValue"] for x in stack["Outputs"]}
    table = session.resource("dynamodb").Table(outputs["Events"])
    data = rows()
    def check(n):
        result = table.scan(ConsistentRead=True)
        return "LastEvaluatedKey" not in result and sorted(result["Items"],
            key=lambda r:r["occurred"]) == [transform(["I", *map(str,r)]) for r in data[:n]]
    def upload(name, batch):
        buf = io.StringIO()
        csv.writer(buf).writerows([["I", *r] for r in batch])
        session.client("s3").put_object(Bucket=outputs["Lake"],
            Key="raw/quakeflow/events/replay-" + name + ".csv",
            Body=buf.getvalue().encode(), ContentType="text/csv")
    require(session.client("glue").get_table(DatabaseName="quakeflow",
        Name="events")["Table"]["StorageDescriptor"]["Location"] ==
        "s3://" + outputs["Lake"] + "/raw/quakeflow/events/", "Catalog mismatch")
    if not check(20):
        upload("initial",data[:-1])
        wait(lambda: check(19), 180)
        print("19 records verified", flush=True)
        upload("increment",data[-1:])
        wait(lambda: check(20), 180)
    print("20 records verified and Glue location confirmed")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--verify"]:
        import boto3
        verify(boto3.Session(region_name="us-east-2"))
    else:
        print(json.dumps(downstream(), indent=2))
