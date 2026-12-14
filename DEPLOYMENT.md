# Seismic Data Pipeline on AWS

## Deployment and operations

The CloudFormation stacks `quakeflow-downstream` and `quakeflow-ingestion` reached `CREATE_COMPLETE` in `us-east-2`. The original identifiers in the scripts, IAM policies, security group description, database schema, S3 paths and test outputs match the deployed resources. The portfolio title is independent of these identifiers. The downstream stack was retained. The ingestion stack adds two 256 MB Lambdas, execution roles, seven-day log groups, a client security group, a corresponding RDS ingress rule and a disabled EventBridge rule. Existing AWS infrastructure is preserved.

## Eligibility and cost

The AWS Free Tier API returned FREE and ACTIVE before deployment. [AWS DMS pricing](https://aws.amazon.com/dms/pricing/) mentions Free Plan access, but the account's service control policy explicitly denied discovery of replication instances, endpoints and orderable instances. Policy inspection was also denied. No account upgrade or policy change was attempted. The legacy DMS files are design references only. Running deploy.py would conflict with deployed destinations.

For the new pair of functions, 100 invocations at 256 MB and two seconds each equal 50 GB-seconds. At illustrative [Lambda rates](https://aws.amazon.com/lambda/pricing/) of $0.0000166667 per GB-second and $0.20 per million requests this is about $0.00085 before free allowances. The small test was forecast under a cent with unused allowances, excluding existing RDS operation. Billing was not measured. S3 requests, logs, DynamoDB provisioned capacity and existing database usage can still consume credits.

## Local verification

Use Python 3.11 or later. The offline suite uses the standard library and does not need AWS credentials. The distribution contains source files and recorded test results. Generated templates are reproducible locally.

```sh
python3 -B -m unittest -v
python3 -B downstream.py > downstream.json
python3 -B infrastructure.py > stack.json
```

The second template includes the inactive DMS design. Neither generation command applies a stack. The build script creates local dependency directories with their upstream licenses and downloads the Ohio RDS trust bundle.

## Historical deployment sequence

These commands describe the deployment sequence for the existing Ohio environment. The downstream stack must exist. The source loader uses database-1 and its postgres database. It leaves the application database alone. Use the authenticated AWS profile with Ohio as the target. No credentials belong in source control.

```sh
sh build.sh
.venv/bin/python provision.py
.venv/bin/python initialize.py
.venv/bin/python live.py
aws events describe-rule --name quakeflow-poll --region us-east-2 --query State
```

Initialization runs once on macOS. The hidden prompt supplies the administrator password to a synchronous private source function over TLS. RDS certificate verification uses the regional AWS CA. The runtime login uses a generated password supplied through a NoEcho stack parameter and encrypted Lambda environment storage. Restrict access to function configuration, code updates and invocation. Its PostgreSQL privileges cover the isolated schema, event reads and inserts, and pending key reads and acknowledgments. No administrator password is persisted by the scripts.

Subsequent checks use live.py directly. This is a fixed snapshot acceptance test, expecting exactly 21 rows. Never rerun the original downstream replay verifier against a populated 21-row table. Rebuild the deployment artifact with provision.py before updating the ingestion stack if the artifact has expired.

## Idle state and cleanup

The final check recorded `quakeflow-poll` as `DISABLED`. The relay runs on demand. No database polling or replication slot remains active. Existing S3 lifecycle expiration covers raw objects and code archives after 14 days. All three Lambda log groups expire entries after seven days. Glue metadata and DynamoDB records persist after raw object expiration. Retention was verified through the AWS APIs.

No destructive teardown is automated. Preserve the existing RDS instance, parameter group and downstream resources. The ingestion stack isolates its network rules and functions for future retirement. Database objects and the scoped role have a separate lifecycle. Back up project data and obtain authorization before removing anything.
