# Seismic Data Pipeline on AWS
### PostgreSQL change capture for historical earthquake data

**Deployed and tested in AWS Ohio.** The live run ingested 20 USGS records from private PostgreSQL 18.3 and captured one later insert. All 21 transformed records matched DynamoDB. The change queue drained, a rolled-back insert produced no event and a duplicate produced no additional delivery. Recurring ingestion is disabled.

[Architecture diagram](ARCHITECTURE.md) · [Deployment and cost review](DEPLOYMENT.md) · [Live test output](live-results.txt) · [Local tests](local-results.txt)

## How the pipeline works

A PostgreSQL trigger writes a pending key in the transaction that inserts each earthquake. Two Python Lambda functions move committed rows to S3 without making RDS public. The existing S3 notification invokes the transform Lambda. Glue catalogs the CSV files and DynamoDB holds one item per event. An account policy denied AWS DMS, so the live implementation uses an append-only transactional outbox.

## Data and analysis

The initial 20 records in `events.json` come from a [USGS historical earthquake table](https://www.usgs.gov/programs/earthquake-hazards/science/20-largest-earthquakes-world). The incremental test uses `increment.json` to add the [July 2025 Kamchatka earthquake](https://earthquake.usgs.gov/earthquakes/eventpage/at00t06p1k/origin/detail), magnitude 8.8. Timestamps are normalized to UTC minutes and western and southern coordinates are negative. These are historical observations replayed in two transactions. No live USGS subscription is running.

The SQL report found five events of magnitude 9 or higher. The 21 observations span nine represented decades. The 1960s contained four observations, including the largest at magnitude 9.5. This selected sample cannot establish a trend in earthquake frequency.

## Verification

| Check | Recorded result |
| --- | --- |
| Initial PostgreSQL batch | 20 rows verified in S3 and reconciled with DynamoDB |
| Later transaction | One new S3 row and 21 matching DynamoDB items |
| Transaction rollback | No pending key or stored event |
| Duplicate insert | No additional delivery |
| Pending queue | Empty after each batch |
| Operating state | EventBridge disabled at the end of testing |

[Original replay and deployment checks](results.txt) cover the earlier downstream run. The [live results](live-results.txt) cover database ingestion. These are historical observations of the deployed system.

## Project map

| Component | Files |
| --- | --- |
| Private networking and deployment | provision.py, build.sh, initialize.py |
| Database transactions and reporting | source.py, schema.sql, capture.sql, report.sql |
| Delivery and transformation | relay.py, pipeline.py |
| Existing destination stack | downstream.py, infrastructure.py |
| Verification | live.py, test_pipeline.py, test_relay.py |
| Earlier DMS prototype, inactive | deploy.py, inventory.py |

Run `python3 -m unittest -v` for seven offline tests. The local simulation splits the original snapshot into 19 plus one. The separate AWS acceptance test uses 20 plus one. The deployed DynamoDB table already contained the original 20 from an earlier replay. Validation checked the new PostgreSQL CSV objects separately and verified the additional record appeared in DynamoDB.
