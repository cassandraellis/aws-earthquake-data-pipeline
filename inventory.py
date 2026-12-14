"""Read-only discovery. Never print secrets or complete service responses."""
import json
import subprocess


def aws(region, service, operation, *options):
    result = subprocess.run(["aws", service, operation, "--region", region,
                             "--no-cli-pager", "--output", "json", *options],
                            stdout=subprocess.PIPE, text=True, check=True)
    return json.loads(result.stdout)


def discover():
    home = "us-east-1"
    account = aws(home, "sts", "get-caller-identity")["Account"]
    plan = aws(home, "freetier", "get-account-plan-state")
    if (plan["accountId"], plan["accountPlanType"], plan["accountPlanStatus"]) != (
            account, "FREE", "ACTIVE"):
        raise SystemExit("Active Free Plan not verified")
    print("Free Plan expires", plan["accountPlanExpirationDate"],
          "remaining", plan["accountPlanRemainingCredits"])
    matches = []
    for entry in aws(home, "ec2", "describe-regions")["Regions"]:
        region = entry["RegionName"]
        for db in aws(region, "rds", "describe-db-instances")["DBInstances"]:
            if db["DBInstanceIdentifier"] == "database-1":
                matches.append((region, db))
    if len(matches) != 1:
        raise SystemExit("Expected exactly one database-1 across enabled regions")
    region, db = matches[0]
    print(region, db["Engine"], db["EngineVersion"], db["DBParameterGroups"])
    for service, operation, field in [
        ("dms","describe-replication-instances","ReplicationInstances"),
        ("dms","describe-endpoints","Endpoints"),
        ("dms","describe-replication-tasks","ReplicationTasks"),
        ("glue","get-databases","DatabaseList"),
        ("lambda","list-functions","Functions"),
        ("dynamodb","list-tables","TableNames"),
        ("s3","list-buckets","Buckets"),
        ("iam","list-roles","Roles")]:
        print(service, field, len(aws(region, service, operation)[field]))
    vpc = db["DBSubnetGroup"]["VpcId"]
    reservations = aws(region, "ec2", "describe-instances", "--filters",
                       "Name=vpc-id,Values=" + vpc,
                       "Name=instance-state-name,Values=running")["Reservations"]
    print("Running EC2 in RDS VPC", sum(len(r["Instances"]) for r in reservations))


if __name__ == "__main__":
    try:
        discover()
    except subprocess.CalledProcessError as error:
        raise SystemExit("Discovery stopped at " + " ".join(error.cmd[1:3]))
