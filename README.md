# Earthquake Data Pipeline Using AWS

**End-to-end cloud data engineering, PostgreSQL change data capture, automated data transformation and validation**

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) ![AWS](https://img.shields.io/badge/AWS-232F3E?style=flat-square) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white) ![SQL](https://img.shields.io/badge/SQL-4479A1?style=flat-square) ![Status](https://img.shields.io/badge/Deployment-Tested-success?style=flat-square)

[Technical architecture](ARCHITECTURE.md) · [Deployment and operations](DEPLOYMENT.md) · [AWS test results](live-results.txt) · [Local test results](local-results.txt)

## Project overview

Earthquake observations contain occurrence dates, geographical locations, magnitudes and coordinates. Moving these records between operational databases and downstream storage requires reliable ingestion, transformation and validation.

This project implements an AWS data pipeline that captures committed PostgreSQL inserts without exposing the source database publicly. It uses a transactional outbox and Python Lambda functions to deliver and process records across cloud services.

**Deployed and tested in AWS US East (Ohio).** All 21 transformed records matched DynamoDB during the recorded acceptance test.

## What the pipeline does

- Ingests historical earthquake observations from the United States Geological Survey (USGS).
- Captures committed PostgreSQL inserts using database triggers.
- Transfers records incrementally to Amazon S3 in CSV format.
- Processes incoming files using event-driven AWS Lambda functions.
- Validates magnitudes, timestamps, locations and geographical coordinates.
- Derives decade and hemisphere attributes.
- Catalogs CSV data using AWS Glue.
- Stores transformed records in Amazon DynamoDB.
- Reconciles source and destination records.
- Handles duplicate inserts, transaction rollbacks and delivery retries.

## Architecture

```mermaid
flowchart LR
  subgraph Seismic["Seismic Data Pipeline on AWS"]
  U[USGS snapshot + 2025 earthquake] -->|seed and later insert| L
  subgraph Private VPC
    L[Python source Lambda] <-->|TLS 5432| R[(database-1 / postgres)]
    R -->|AFTER INSERT| Q[(Pending event keys)]
    Q -->|committed keys| L
    L -->|acknowledge after S3 write| Q
  end
  T[On-demand test] --> P[Python relay Lambda]
  E[EventBridge disabled] -.-> P
  P <-->|fetch then acknowledge| L
  P -->|CSV| S[(S3)]
  S --> G[Glue Data Catalog]
  S -->|ObjectCreated| W[Existing transform Lambda]
  W --> D[(DynamoDB)]
  V[Python validator] --> L
  V --> S
  V --> D
  end
```

The source Lambda runs in a private subnet and connects to PostgreSQL over TLS. A separate relay Lambda outside the VPC invokes the source and transfers committed records to Amazon S3. This avoids public database access, a NAT gateway and a permanent EC2 runner.

## Technology stack

| Layer | Technology |
| --- | --- |
| Programming | Python, SQL |
| Database | Amazon RDS, PostgreSQL 18.3 |
| Change capture | PostgreSQL triggers, transactional outbox |
| Data processing | AWS Lambda |
| Object storage | Amazon S3 |
| Data catalog | AWS Glue Data Catalog |
| Destination database | Amazon DynamoDB |
| Infrastructure provisioning | AWS CloudFormation |
| Scheduling | Amazon EventBridge |
| Logging | Amazon CloudWatch |
| Security | AWS IAM, VPC, security groups, TLS |
| Database connectivity | Psycopg 3 |
| AWS integration | Boto3 |
| Testing | Python unittest, SQLite |

## Data source

| Dataset | Records | Source |
| --- | ---: | --- |
| Historical earthquake observations | 20 | [USGS historical earthquake table](https://www.usgs.gov/programs/earthquake-hazards/science/20-largest-earthquakes-world) |
| Incremental earthquake observation | 1 | [July 2025 Kamchatka earthquake](https://earthquake.usgs.gov/earthquakes/eventpage/at00t06p1k/origin/detail) |
| **Total** | **21** | |

The incremental record represents the magnitude 8.8 Kamchatka earthquake. Historical observations are replayed in two separate database transactions. No live USGS subscription is running.

## Data model

| Field | Description |
| --- | --- |
| occurred | Earthquake timestamp normalized to UTC minutes |
| region | Geographical location |
| magnitude | Recorded earthquake magnitude |
| latitude | Latitude in decimal degrees |
| longitude | Longitude in decimal degrees |
| decade | Derived decade of occurrence |
| hemisphere | Derived northern or southern hemisphere (N or S) |

Western and southern coordinates are negative. The decade and hemisphere fields are generated during transformation.

## Pipeline workflow

### 1. Source ingestion

Historical earthquake records are inserted into PostgreSQL. Database constraints validate required fields, magnitude ranges and geographical coordinates.

### 2. Change data capture

A PostgreSQL trigger writes each newly inserted event key into a pending queue within the same database transaction. Rolled-back transactions do not generate pending events.

### 3. Incremental delivery

The relay Lambda retrieves up to 100 committed pending records through the source Lambda, converts them to CSV and writes the file to Amazon S3. A SHA-256 hash determines the object key. Pending records are acknowledged only after S3 accepts the file.

### 4. Data transformation

An S3 object creation notification invokes the transformation Lambda. The function validates the insert operation, timestamp format, nonempty location, magnitude between 0 and 10, latitude between -90 and 90 and longitude between -180 and 180. It derives decade and hemisphere before writing to DynamoDB.

### 5. Data cataloging and storage

AWS Glue catalogs the CSV files stored in Amazon S3; it does not run ETL jobs. DynamoDB stores one item per earthquake event using its occurrence timestamp as the key.

### 6. Data reconciliation

The Python validator compares PostgreSQL records, newly delivered S3 files and transformed DynamoDB items. It checks whether the pending queue has drained and whether duplicate inserts generate additional deliveries.

## Deployment and testing results

| Validation metric | Recorded result |
| --- | ---: |
| Initial PostgreSQL records | 20 |
| Incremental records | 1 |
| Total reconciled records | 21 |
| Matching DynamoDB records | 21 |
| Record-level reconciliation | 100% (21/21) |
| Pending records after delivery | 0 |
| Additional deliveries from duplicate insert | 0 |
| Events generated by rolled-back transaction | 0 |
| Offline unit tests passed | 7/7 |

### Recorded AWS test output

```text
Rolled back insert produced no change
RDS, DynamoDB matched 20 pending 0
RDS, DynamoDB matched 21 pending 0
Duplicate insert suppressed
```

Selected lines from [live-results.txt](live-results.txt). The original downstream deployment already contained the initial 20 observations. The acceptance test verified newly delivered PostgreSQL CSV files separately and confirmed the additional record appeared in DynamoDB. These are recorded historical results, not a new benchmark.

## SQL analysis

The SQL report groups observations by decade and calculates event counts, maximum magnitude and the number of events with magnitude 9.0 or higher.

| Decade | Events | Maximum magnitude | Magnitude 9.0+ |
| --- | ---: | ---: | ---: |
| 1900s | 1 | 8.8 | 0 |
| 1920s | 2 | 8.5 | 0 |
| 1930s | 2 | 8.5 | 0 |
| 1940s | 1 | 8.6 | 0 |
| 1950s | 3 | 9.0 | 1 |
| 1960s | 4 | 9.5 | 2 |
| 2000s | 4 | 9.1 | 1 |
| 2010s | 3 | 9.1 | 1 |
| 2020s | 1 | 8.8 | 0 |
| **Total** | **21** | **9.5** | **5** |

Five observations had a magnitude of 9.0 or higher. The largest was magnitude 9.5. This selected historical sample cannot establish trends in global earthquake frequency.

## Engineering challenges

**AWS DMS restrictions:** An account-level service control policy denied required DMS operations. PostgreSQL triggers and a transactional outbox were used instead. The inactive DMS prototype remains a design reference.

**Private database connectivity:** The source Lambda connects to PostgreSQL over TLS inside the VPC. The separate relay Lambda handles S3 delivery without making RDS public.

**Reliable incremental delivery:** Pending event keys are acknowledged after successful S3 persistence. Deterministic object keys support consistent retry behavior.

**Duplicate handling:** PostgreSQL suppresses duplicate inserts. Repeated delivery of immutable observations converges on the same DynamoDB item.

**Data integrity:** The validator compares source and destination fields. Transaction rollback, duplicate insertion and failed delivery scenarios are included in verification.

## Security and operational controls

- Private RDS connectivity and restricted PostgreSQL port 5432 ingress.
- TLS certificate verification and scoped PostgreSQL runtime permissions.
- IAM execution roles and generated runtime database credentials.
- Seven-day CloudWatch log retention.
- Fourteen-day S3 object expiration.
- EventBridge scheduling disabled after testing.

## Repository guide

| File | Purpose |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Technical architecture and design decisions |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Deployment, cost considerations and operational controls |
| [events.json](events.json) | Initial historical earthquake dataset |
| [increment.json](increment.json) | Incremental earthquake observation |
| [schema.sql](schema.sql) | Database table definition and constraints |
| [capture.sql](capture.sql) | Transactional change capture |
| [report.sql](report.sql) | SQL aggregation and analysis |
| [source.py](source.py) | PostgreSQL source Lambda |
| [relay.py](relay.py) | Incremental S3 delivery |
| [pipeline.py](pipeline.py) | Transformation and destination loading |
| [provision.py](provision.py) | Ingestion infrastructure provisioning |
| [initialize.py](initialize.py) | Database initialization |
| [downstream.py](downstream.py) | Downstream infrastructure |
| [infrastructure.py](infrastructure.py) | Infrastructure template including inactive DMS design |
| [deploy.py](deploy.py) | Inactive DMS deployment prototype |
| [inventory.py](inventory.py) | Earlier DMS prototype inventory |
| [build.sh](build.sh) | Dependency and deployment artifact preparation |
| [requirements.txt](requirements.txt) | Python dependencies |
| [live.py](live.py) | AWS acceptance testing |
| [test_pipeline.py](test_pipeline.py) | Pipeline unit tests |
| [test_relay.py](test_relay.py) | Delivery and retry unit tests |
| [live-results.txt](live-results.txt) | Recorded AWS acceptance results |
| [local-results.txt](local-results.txt) | Recorded offline test results |
| [results.txt](results.txt) | Original replay and deployment results |

## Run the project locally

Python 3.11 or later is required.

```bash
git clone https://github.com/cassandraellis/aws-earthquake-data-pipeline.git
cd aws-earthquake-data-pipeline
python3 -B -m unittest -v
python3 pipeline.py
```

The offline tests do not require AWS credentials or active cloud infrastructure. The local replay splits the original 20 observations into 19 plus one; the AWS acceptance test uses 20 plus one.

For AWS deployment prerequisites, cost considerations and the historical deployment sequence, refer to [DEPLOYMENT.md](DEPLOYMENT.md). Do not run the inactive DMS deployment prototype against existing resources.

## Current scope

This project demonstrates a deployed and tested AWS data engineering pipeline using historical earthquake observations. Delivery is at least once, with duplicate handling for immutable records. Downstream failures after acknowledgment require replay from S3 before object expiration. UTC minute is unique for this dataset only.

Recurring ingestion is disabled. The project does not maintain a live USGS subscription or a continuously running earthquake monitoring service.
