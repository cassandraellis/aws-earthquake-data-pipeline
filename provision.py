import boto3
import hashlib
import io
import json
from pathlib import Path
import secrets
import zipfile

session = boto3.Session(region_name="us-east-2")


def bundle(lake):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for f in Path(".bundle").rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f,f.relative_to(".bundle"))
        for f in "source.py relay.py capture.sql schema.sql report.sql events.json increment.json".split():
            z.write(f)
    body = buf.getvalue()
    key = "code/" + hashlib.sha256(body).hexdigest() + ".zip"
    session.client("s3").put_object(Bucket=lake,Key=key,Body=body)
    return key


def template():
    r = {}
    def add(name,kind,**props):
        r[name] = dict(Type="AWS::"+kind,Properties=props)
    def ref(name):
        return {"Ref":name}
    def arn(name):
        return {"Fn::GetAtt":[name,"Arn"]}
    def policy(actions,resource):
        return dict(Effect="Allow",Action=actions.split(),Resource=resource)
    add("Client","EC2::SecurityGroup",GroupDescription="Quakeflow private PostgreSQL client",
        VpcId=ref("Vpc"),SecurityGroupEgress=[dict(IpProtocol="tcp",FromPort=5432,ToPort=5432,
            DestinationSecurityGroupId=ref("DbGroup"))])
    add("Access","EC2::SecurityGroupIngress",GroupId=ref("DbGroup"),IpProtocol="tcp",
        FromPort=5432,ToPort=5432,SourceSecurityGroupId=ref("Client"))
    for name in ["Source","Relay"]:
        fn = "quakeflow-"+name.lower()
        add(name+"Logs","Logs::LogGroup",LogGroupName="/aws/lambda/"+fn,RetentionInDays=7)
        rights = [policy("logs:CreateLogStream logs:PutLogEvents",arn(name+"Logs"))]
        opts = {}
        if name == "Source":
            rights.append(policy("ec2:CreateNetworkInterface ec2:DescribeNetworkInterfaces ec2:DescribeSubnets ec2:DeleteNetworkInterface ec2:AssignPrivateIpAddresses ec2:UnassignPrivateIpAddresses","*"))
            opts["VpcConfig"] = dict(SubnetIds=[ref("Subnet")],SecurityGroupIds=[ref("Client")])
            env = dict(HOST=ref("Host"),PASS=ref("Credential"))
        else:
            rights.extend([policy("lambda:InvokeFunction",arn("Source")),
                           policy("s3:PutObject",{"Fn::Sub":"arn:aws:s3:::${Lake}/raw/quakeflow/events/pg-*"})])
            env = dict(LAKE=ref("Lake"))
        add(name+"Role","IAM::Role",AssumeRolePolicyDocument=dict(Version="2012-10-17",
            Statement=[dict(Effect="Allow",Action="sts:AssumeRole",Principal=dict(Service="lambda.amazonaws.com"))]),
            Policies=[dict(PolicyName="Execution",PolicyDocument=dict(Version="2012-10-17",Statement=rights))])
        add(name,"Lambda::Function",FunctionName=fn,Role=arn(name+"Role"),Runtime="python3.12",
            Handler=name.lower()+".handler",MemorySize=256,Timeout=45 if name=="Source" else 110,
            Environment=dict(Variables=env),Code=dict(S3Bucket=ref("Lake"),S3Key=ref("Artifact")),**opts)
    add("Poll","Events::Rule",Name="quakeflow-poll",ScheduleExpression="rate(15 minutes)",
        State="DISABLED",Targets=[dict(Id="Relay",Arn=arn("Relay"),RetryPolicy=dict(MaximumRetryAttempts=1))])
    add("AllowPoll","Lambda::Permission",FunctionName=ref("Relay"),Action="lambda:InvokeFunction",
        Principal="events.amazonaws.com",SourceArn=arn("Poll"))
    params = {k:dict(Type="String") for k in "Lake Artifact Host Vpc DbGroup Subnet Credential".split()}
    params["Credential"]["NoEcho"] = True
    return dict(Parameters=params,Resources=r)


if __name__ == "__main__":
    plan = session.client("freetier",region_name="us-east-1").get_account_plan_state()
    if (plan["accountPlanType"],plan["accountPlanStatus"]) != ("FREE","ACTIVE") or float(plan["accountPlanRemainingCredits"]["amount"]) < 1:
        raise SystemExit("Plan check failed")
    cf = session.client("cloudformation")
    lake = next(x["OutputValue"] for x in cf.describe_stacks(StackName="quakeflow-downstream")["Stacks"][0]["Outputs"] if x["OutputKey"]=="Lake")
    db = session.client("rds").describe_db_instances(DBInstanceIdentifier="database-1")["DBInstances"][0]
    group = db["DBSubnetGroup"]
    subnet = next(x["SubnetIdentifier"] for x in group["Subnets"] if x["SubnetAvailabilityZone"]["Name"]==db["AvailabilityZone"])
    body = json.dumps(template())
    cf.validate_template(TemplateBody=body)
    params = dict(Lake=lake,Artifact=bundle(lake),Host=db["Endpoint"]["Address"],Vpc=group["VpcId"],
                  DbGroup=db["VpcSecurityGroups"][0]["VpcSecurityGroupId"],Subnet=subnet)
    name = "quakeflow-ingestion"
    kwargs = dict(StackName=name,TemplateBody=body,Capabilities=["CAPABILITY_IAM"],
                  Parameters=[dict(ParameterKey=k,ParameterValue=v) for k,v in params.items()])
    if any(x["StackName"]==name for x in cf.describe_stacks()["Stacks"]):
        kwargs["Parameters"].append(dict(ParameterKey="Credential",UsePreviousValue=True))
        cf.update_stack(**kwargs)
        waiter = "stack_update_complete"
    else:
        kwargs["Parameters"].append(dict(ParameterKey="Credential",ParameterValue=secrets.token_hex(32)))
        cf.create_stack(**kwargs)
        waiter = "stack_create_complete"
    cf.get_waiter(waiter).wait(StackName=name,WaiterConfig={"Delay":10,"MaxAttempts":80})
    print("Ingestion stack ready")
