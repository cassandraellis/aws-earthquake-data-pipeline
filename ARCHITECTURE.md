# Seismic Data Pipeline on AWS

## Architecture in US East (Ohio)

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

The source runs in a private subnet in the RDS availability zone. The relay runs outside the VPC and invokes the source synchronously. This avoids a public database, a NAT gateway and a permanent EC2 runner. An ingress rule permits only the source security group on TCP 5432. The existing parameter group stays attached. Trigger capture needs no reboot or logical replication slot.

## Consistency and recovery

Each insert and its pending key commit in a single transaction. The initial batch and later insert commit separately. Each row trigger writes a key into pending. PostgreSQL rolls back both changes together. The relay reads up to 100 committed rows and writes CSV with a SHA-256 key. It acknowledges just those keys after S3 accepts the object. A failure before acknowledgment allows retry. Delivery is at least once. Duplicate rows converge on the same DynamoDB key because the dataset is immutable. The trigger rejects updates and deletes. UTC minute is unique for these 21 events only.

Acknowledgment covers S3 persistence. A downstream failure after acknowledgment needs replay from S3 before expiration. The original replay files share the Glue prefix, so counting raw rows can double-count events. Use pg- files for source provenance and DynamoDB for unique events. Glue stores metadata and does not run ETL jobs.

The existing Lambda reads six CSV fields, checks insert operations, dates, location, coordinate bounds and magnitude, then derives decade and hemisphere. SQL groups source events by decade. The validator compares every field, confirms the queue drained and checks duplicate handling. A pre-existing downstream snapshot means initial table counts alone cannot prove the new transfer.
