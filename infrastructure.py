import json
from pipeline import read


def ref(name):
    return {"Ref": name}


def arn(name):
    return {"Fn::GetAtt": [name, "Arn"]}


def sub(value):
    return {"Fn::Sub": value}


def template():
    resources = {}

    def add(name, kind, **props):
        resources[name] = dict(Type="AWS::" + kind, Properties=props)

    def role(name, service, permissions):
        def policy(actions, resource):
            return dict(Effect="Allow", Action=actions.split(), Resource=resource)
        trust = policy("sts:AssumeRole", "*")
        del trust["Resource"]
        trust["Principal"] = dict(Service=service + ".amazonaws.com")
        add(name, "IAM::Role", AssumeRolePolicyDocument=dict(
            Version="2012-10-17", Statement=[trust]), Policies=[dict(
                PolicyName="Quakeflow", PolicyDocument=dict(Version="2012-10-17",
                Statement=[policy(*p) for p in permissions]))])

    bucket = sub("quakeflow-${AWS::AccountId}-${AWS::Region}")
    base = sub("arn:${AWS::Partition}:s3:::quakeflow-${AWS::AccountId}-${AWS::Region}")
    raw = sub(base["Fn::Sub"] + "/raw/*")
    add("Events", "DynamoDB::Table",
        AttributeDefinitions=[dict(AttributeName="occurred", AttributeType="S")],
        KeySchema=[dict(AttributeName="occurred", KeyType="HASH")],
        ProvisionedThroughput=dict(ReadCapacityUnits=2, WriteCapacityUnits=2))
    role("Writer", "lambda", [("s3:GetObject", raw), ("dynamodb:PutItem", arn("Events")),
        ("logs:CreateLogStream logs:PutLogEvents", arn("Logs"))])
    role("Export", "dms", [("s3:ListBucket s3:GetBucketLocation", base),
        ("s3:PutObject s3:DeleteObject s3:PutObjectTagging", raw)])
    add("Logs", "Logs::LogGroup", LogGroupName="/aws/lambda/quakeflow", RetentionInDays=7)
    add("Worker", "Lambda::Function", FunctionName="quakeflow", Role=arn("Writer"),
        Runtime="python3.12", Handler="index.handler", Timeout=120,
        Environment=dict(Variables=dict(TABLE=ref("Events"))),
        Code=dict(ZipFile=read("pipeline.py")))
    add("Invoke", "Lambda::Permission", FunctionName=ref("Worker"),
        Action="lambda:InvokeFunction", Principal="s3.amazonaws.com",
        SourceAccount=ref("AWS::AccountId"), SourceArn=base)
    add("Lake", "S3::Bucket", BucketName=bucket,
        PublicAccessBlockConfiguration=dict(BlockPublicAcls=True, IgnorePublicAcls=True,
            BlockPublicPolicy=True, RestrictPublicBuckets=True),
        LifecycleConfiguration=dict(Rules=[dict(Status="Enabled", ExpirationInDays=14)]),
        NotificationConfiguration=dict(LambdaConfigurations=[dict(
            Event="s3:ObjectCreated:*", Function=arn("Worker"))]))
    resources["Lake"]["DependsOn"] = "Invoke"
    add("Sink", "DMS::Endpoint", EngineName="s3", EndpointType="target",
        S3Settings=dict(BucketName=ref("Lake"), BucketFolder="raw",
            ServiceAccessRoleArn=arn("Export"), DataFormat="csv", Rfc4180=True,
            IncludeOpForFullLoad=True, CdcMaxBatchInterval=10))
    add("Catalog", "Glue::Database", CatalogId=ref("AWS::AccountId"),
        DatabaseInput=dict(Name="quakeflow"))
    cols = "operation occurred region magnitude latitude longitude".split()
    add("History", "Glue::Table", CatalogId=ref("AWS::AccountId"),
        DatabaseName=ref("Catalog"), TableInput=dict(Name="events", TableType="EXTERNAL_TABLE",
        Parameters=dict(classification="csv"), StorageDescriptor=dict(
            Location=sub("s3://${Lake}/raw/quakeflow/events/"),
            Columns=[dict(Name=c, Type="string") for c in cols],
            InputFormat="org.apache.hadoop.mapred.TextInputFormat",
            OutputFormat="org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
            SerdeInfo=dict(SerializationLibrary="org.apache.hadoop.hive.serde2.OpenCSVSerde"))))
    return dict(Resources=resources, Outputs={k:dict(Value=ref(k)) for k in ("Events","Sink","Lake")})


if __name__ == "__main__":
    print(json.dumps(template(), indent=2))
