"""Read-only by default. Reuse an existing private DMS instance and PG endpoint."""
import json
import os
import sys
import time
from infrastructure import template
from pipeline import rows, read, transform


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def wait(check, seconds=420):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(8)
    raise TimeoutError(check.__name__)


def preflight(session):
    client = session.client
    plan = client("freetier", region_name="us-east-1").get_account_plan_state()
    require(plan["accountPlanType"] == "FREE" and plan["accountPlanStatus"] == "ACTIVE",
            "An active Free Plan is required")
    credits = plan["accountPlanRemainingCredits"]
    print("Credits", credits, "Expires", plan["accountPlanExpirationDate"])
    rds = client("rds")
    db = rds.describe_db_instances(DBInstanceIdentifier="database-1")["DBInstances"][0]
    require(db["Engine"] == "postgres" and db["EngineVersion"].startswith("18.")
            and db["DBInstanceStatus"] == "available", "Check database-1")
    require(any(g["DBParameterGroupName"] == "postgres18-cdc" and
                g["ParameterApplyStatus"] == "in-sync" for g in db["DBParameterGroups"]),
            "postgres18-cdc missing or pending")
    params = rds.describe_db_parameters(DBParameterGroupName="postgres18-cdc",
        Filters=[dict(Name="parameter-name", Values=["rds.logical_replication"])])
    require(any(p.get("ParameterValue") == "1" for p in params["Parameters"]),
            "Logical replication needs review before any change or reboot")
    vpc = db["DBSubnetGroup"]["VpcId"]
    ec2 = client("ec2")
    hosts = ec2.describe_instances(Filters=[dict(Name="vpc-id", Values=[vpc]),
        dict(Name="instance-state-name", Values=["running"])])
    print("Potential existing runners", [i["InstanceId"] for r in hosts["Reservations"]
                                          for i in r["Instances"]])
    client("s3").list_buckets()
    client("glue").get_databases(MaxResults=1)
    client("lambda").list_functions(MaxItems=1)
    client("dynamodb").list_tables(Limit=1)
    client("iam").list_roles(MaxItems=1)
    client("cloudformation").validate_template(TemplateBody=json.dumps(template()))
    dms = client("dms")
    instances = [i for i in dms.describe_replication_instances()["ReplicationInstances"]
        if i["ReplicationSubnetGroup"]["VpcId"] == vpc and not i["PubliclyAccessible"]
        and i["ReplicationInstanceStatus"] == "available"
        and tuple(map(int, i["EngineVersion"].split(".")[:3])) >= (3,5,4)]
    sources = [e for e in dms.describe_endpoints()["Endpoints"]
        if e["EndpointType"] == "source" and e["EngineName"] == "postgres"
        and e.get("ServerName") == db["Endpoint"]["Address"]
        and e.get("Port") == db["Endpoint"]["Port"]
        and e.get("SslMode") == "verify-full"]
    require(len(instances) == len(sources) == 1, "Need one compatible DMS instance and verified source")
    return db, instances[0]["ReplicationInstanceArn"], sources[0], credits


def run(session, db, instance, source, credits):
    import psycopg
    from psycopg import sql
    from decimal import Decimal
    estimate = Decimal(os.environ["REVIEWED_USD"])
    require(credits["unit"] == "USD" and 0 < estimate < Decimal(str(credits["amount"])),
            "Estimate exceeds remaining credits or currency mismatch")
    require(os.environ["FREE_SERVICES_VERIFIED"] == session.client("sts").get_caller_identity()["Account"],
            "Account-specific plan review missing")
    dms = session.client("dms")
    cf = session.client("cloudformation")
    connect = dict(host=db["Endpoint"]["Address"], port=db["Endpoint"]["Port"],
                   dbname=source["DatabaseName"], sslmode="verify-full", connect_timeout=10)
    data = rows()
    with psycopg.connect(**connect) as conn:
        require(conn.execute("SHOW wal_level").fetchone()[0] == "logical", "Check WAL")
        require(conn.execute("SELECT to_regnamespace('quakeflow')").fetchone()[0] is None,
                "Existing schema requires reconciliation")
    stack = cf.create_stack(StackName="quakeflow", TemplateBody=json.dumps(template()),
                            Capabilities=["CAPABILITY_IAM"])["StackId"]
    cf.get_waiter("stack_create_complete").wait(StackName=stack)
    out = {o["OutputKey"]:o["OutputValue"] for o in
           cf.describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]}
    for endpoint in (source["EndpointArn"], out["Sink"]):
        dms.test_connection(ReplicationInstanceArn=instance, EndpointArn=endpoint)
        dms.get_waiter("test_connection_succeeds").wait(Filters=[
            dict(Name="endpoint-arn", Values=[endpoint]),
            dict(Name="replication-instance-arn", Values=[instance])])
    insert = "INSERT INTO quakeflow.events VALUES (%s,%s,%s,%s,%s)"
    with psycopg.connect(**connect) as conn:
        conn.execute("CREATE SCHEMA quakeflow")
        conn.execute("SET LOCAL search_path TO quakeflow")
        conn.execute(read("schema.sql"))
        conn.cursor().executemany(insert, data[:-1])
        for grant in ("GRANT USAGE ON SCHEMA quakeflow TO {}",
                      "GRANT SELECT ON TABLE quakeflow.events TO {}"):
            conn.execute(sql.SQL(grant).format(sql.Identifier(source["Username"])))
    rule = {"rule-type":"selection","rule-id":"1","rule-name":"events",
            "object-locator":{"schema-name":"quakeflow","table-name":"events"},
            "rule-action":"include"}
    task = dms.create_replication_task(ReplicationTaskIdentifier="quakeflow",
        ReplicationInstanceArn=instance, SourceEndpointArn=source["EndpointArn"],
        TargetEndpointArn=out["Sink"], MigrationType="full-load-and-cdc",
        TableMappings=json.dumps({"rules":[rule]}))["ReplicationTask"]["ReplicationTaskArn"]
    filters = [dict(Name="replication-task-arn", Values=[task])]
    def status():
        state = dms.describe_replication_tasks(Filters=filters)["ReplicationTasks"][0]
        require(state["Status"] not in ("failed","error"), state.get("LastFailureMessage","DMS failed"))
        return state
    wait(lambda: status()["Status"] == "ready")
    dms.start_replication_task(ReplicationTaskArn=task, StartReplicationTaskType="start-replication")
    table = session.resource("dynamodb").Table(out["Events"])
    def matches(batch):
        state = status()
        if state.get("ReplicationTaskStats",{}).get("FullLoadProgressPercent") != 100:
            return False
        result = table.scan(ConsistentRead=True)
        return "LastEvaluatedKey" not in result and sorted(result["Items"],
            key=lambda x:x["occurred"]) == [transform(["I", *map(str,r)]) for r in batch]
    wait(lambda: matches(data[:-1]))
    with psycopg.connect(**connect) as conn:
        conn.execute("SET LOCAL search_path TO quakeflow")
        conn.execute(insert, data[-1])
        print(conn.execute(read("report.sql")).fetchall())
    wait(lambda: matches(data))
    print("Full load and CDC reconciled", task)


if __name__ == "__main__":
    import boto3
    session = boto3.Session()
    config = preflight(session)
    if sys.argv[1:] == ["--apply"]:
        run(session, *config)
