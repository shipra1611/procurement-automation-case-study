# System architecture

## End-to-end view

`PO Sources → Ingestion → Data Processing → Validation → Notification → Human Approval → Order Execution → Fulfilment → Analytics`

Dashed grey nodes are external services or third-party-managed components.

```mermaid
flowchart TB
    accTitle: Overall platform architecture
    accDescr: Purchase orders move from external sources through ingestion, processing, validation, notification, approval, order execution, fulfilment and analytics.

    SRC["PO sources<br/>portals, APIs, email, files"]:::external

    subgraph ING["1. Ingestion"]
        COL["Python collectors<br/>scheduled cloud jobs"]
        PIPE["Managed data pipeline<br/>and mailbox scripts"]:::external
    end

    subgraph DATA["2. Data processing in Snowflake"]
        LAND[("Landing tables")]
        RAW["Flow B: PO_RAW<br/>unified PO lines"]
        EXP["Flow A: checks on synced order data,<br/>expected vs punched lines"]
        REF[("Reference data<br/>SKU, product, zone, customer")]
    end

    subgraph VAL["3. Validation"]
        ENGINE["Validation Engine<br/>SQL views"]
        SNAP[("Validation snapshots")]
    end

    NOTIFY["4. Notification jobs"]
    OPS(["Operations team"]):::human
    APPROVE["5. Approval service<br/>Flow B and amended POs"]
    EE["6. Order execution<br/>EasyEcom API"]:::external
    FUL["7. Fulfilment<br/>warehouses"]:::external
    TRACK["8. Operational Tracking<br/>and analytics"]

    CMS["Customer Master resolver<br/>shadow mode"]
    SHADOW[("Shadow results<br/>not read by live flows")]

    SRC --> COL --> LAND
    SRC --> PIPE --> LAND
    PIPE --> REF
    LAND --> RAW --> ENGINE
    LAND --> EXP --> NOTIFY
    REF --> ENGINE
    ENGINE --> SNAP --> NOTIFY
    NOTIFY -->|email| OPS
    OPS -->|"confirm Punch or Reject"| APPROVE
    APPROVE -->|"create order"| EE
    OPS -->|"Flow A: manual punch"| EE
    EE --> FUL
    EE -->|"scheduled order sync"| TRACK
    TRACK -.->|"punch history"| CMS
    CMS -.-> SHADOW

    classDef external fill:#f4f4f4,stroke:#666,stroke-dasharray:5 3,color:#111
    classDef human fill:#fff3cd,stroke:#8a6d1d,color:#111
```

The diagram is conceptual. Flow A does not use the approval step for original PO punching, and its checks run on its own views rather than on `PO_RAW`.

## System components and external services

| Built or configured as part of the automation | External services it depends on |
|---|---|
| Channel collectors and parsers | Channel portals, channel APIs, mailboxes |
| Snowflake views, tasks and snapshot logic | Snowflake |
| Validation Engine | Spreadsheet-maintained reference data |
| Notification jobs and approval services | Mail server |
| Order creation and sync integration | EasyEcom API |
| Dashboard and tracking sync | Google Sheets, Google sign-in |
| Job definitions and schedules | Google Cloud Run, Cloud Scheduler, Secret Manager |
| Pipeline configuration | Managed data-pipeline service that loads sheets and files |

## Stage by stage

| Stage | Input | Processing | Output |
|---|---|---|---|
| Ingestion | Portal, API, email, file | Fetch and parse on a per-channel schedule | Landing rows |
| Data processing | Landing rows | Normalise price, tax, value, identifiers | Unified or expected PO lines |
| Validation | PO lines and reference data | Checks, zone, warehouse and customer lookup | Live results, then a snapshot |
| Notification | Snapshot or comparison views | Select unsent POs, group by outcome | Emails, tokens, logs |
| Human approval | Token link | Confirm Punch or Reject | Token resolution |
| Order execution | Approved PO | Authenticated API call | EasyEcom order |
| Fulfilment | EasyEcom order | Performed outside this platform | Order status |
| Analytics | Synced orders and PO data | Compare, snapshot, display | Alerts, dashboard, tracking sheet |

## Architectural decisions visible in the system

1. **Business logic in the warehouse.** Checks live in SQL views, so notification emails and approval pages read one definition.
2. **Live view plus snapshot.** The live view is expensive to query. Consumers read a snapshot, trading freshness for responsiveness. See [snapshot freshness](12-engineering-challenges.md#8-validation-snapshot-freshness).
3. **Routing is computed, not chosen.** The warehouse zone comes from validation output. Approvers do not pick it.
4. **State in tables.** Tokens and notification logs make scheduled jobs safe to run again for already-notified POs.
5. **Reference data outside code.** Mappings are maintained in sheets and synced.
6. **Shadow before switch.** The new customer resolver is scored against real decisions before anything depends on it.

Related: [Data model and workflow state](11-data-model-and-workflow-state.md), [Cloud infrastructure](10-cloud-infrastructure.md)
